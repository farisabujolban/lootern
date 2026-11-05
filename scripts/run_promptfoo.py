"""Run one authored live evaluation against its own disposable PostgreSQL server."""

import argparse
import json
import math
import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import SecretStr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.settings import Settings  # noqa: E402

from scripts.database import migrate  # noqa: E402
from scripts.promptfoo_adapter import failure_rule  # noqa: E402
from scripts.test_database import (  # noqa: E402
    CleanupError,
    cleanup_signals,
    temporary_postgres,
)
from tests.fixtures.database import seed_promptfoo_game  # noqa: E402

COMMAND_SECONDS = 240
CLEANUP_RESERVE = 15
EVALUATION_SECONDS = 90


class RunError(Exception):
    def __init__(self, stage: str, code: str) -> None:
        self.stage, self.code = stage, code
        super().__init__(stage, code)


@dataclass
class Outcome:
    exit_code: int
    diagnostic: str
    reason: str
    metadata: dict[str, Any] = field(default_factory=dict)


def execution_error(reason: str, metadata: dict[str, Any] | None = None) -> Outcome:
    return Outcome(1, "EXECUTION_ERROR", reason, metadata or {})


def child_environment(settings: Settings, directory: Path) -> dict[str, str]:
    # Forward only runtime necessities and resolved application settings. Inherited
    # Promptfoo login, tracing, proxy, Node flags, and maintenance secrets stay out.
    environment = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL")
        if key in os.environ
    }
    for name, spec in Settings.model_fields.items():
        if isinstance(spec.validation_alias, str):
            value = getattr(settings, name)
            if hasattr(value, "get_secret_value"):
                value = value.get_secret_value()
            environment[spec.validation_alias] = str(value)
    environment.update(
        POSTGRES_PASSWORD="",
        POSTGRES_USER="evaluation_maintenance_disabled",
        GOOGLE_API_KEY=settings.api_key.get_secret_value(),
        GEMINI_API_KEY="",
        LOOTERN_ANALYTICAL_TOOLS="true",
        LOOTERN_CONVERSATION_MEMORY="false",
        LOOTERN_CLARIFICATION_ENABLED="false",
        LOOTERN_REQUIRE_WEB_BUILD="0",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        PROMPTFOO_PYTHON=sys.executable,
        PYTHONPATH=os.pathsep.join((str(ROOT), str(ROOT / "apps" / "api"))),
        PROMPTFOO_CONFIG_DIR=str(directory / "config"),
        PROMPTFOO_DISABLE_TELEMETRY="1",
        PROMPTFOO_DISABLE_UPDATE="1",
        PROMPTFOO_DISABLE_SHARING="1",
        PROMPTFOO_DISABLE_REMOTE_GENERATION="1",
        PROMPTFOO_DISABLE_REDTEAM_REMOTE_GENERATION="1",
        PROMPTFOO_DISABLE_TEMPLATE_ENV_VARS="1",
        PROMPTFOO_EVAL_TIMEOUT_MS=str(EVALUATION_SECONDS * 1000),
        PROMPTFOO_DISABLE_ADAPTIVE_SCHEDULER="1",
        PROMPTFOO_RETRY_5XX="0",
        PROMPTFOO_LOG_LEVEL="error",
        # An explicit empty dotenv file prevents Promptfoo loading root .env.
        # The Python adapter's Settings still sees explicit process overrides.
    )
    return environment


def eval_command(case: str, directory: Path, config: Path | None = None) -> list[str]:
    return [
        "pnpm",
        "exec",
        "promptfoo",
        "eval",
        "--config",
        str(config or ROOT / "evals" / "promptfoo.yaml"),
        "--filter-pattern",
        f"^{case}$",
        "--repeat",
        "1",
        "--max-concurrency",
        "1",
        "--no-cache",
        "--no-share",
        "--no-write",
        "--no-progress-bar",
        "--no-table",
        "--env-file",
        str(directory / "empty.env"),
        "--output",
        str(directory / "results.json"),
        str(directory / "results.html"),
    ]


def stop_child(child: subprocess.Popen) -> None:
    # Promptfoo owns Python worker subprocesses. Kill the whole new process group
    # even if its leader has already exited, before removing PostgreSQL.
    try:
        os.killpg(child.pid, signal.SIGTERM)
        child.wait(timeout=2)
    except ProcessLookupError:
        pass
    except subprocess.TimeoutExpired:
        pass
    finally:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait(timeout=3)


def run_child(command: list[str], environment: dict[str, str], timeout: float) -> int:
    # Commands are fixed locally; captured CLI logs are discarded because external
    # exception text is not safe to publish. JSON/HTML are the reviewable reports.
    child = subprocess.Popen(  # noqa: S603
        command,
        cwd=ROOT,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        return child.wait(timeout=timeout)
    finally:
        with cleanup_signals():
            stop_child(child)


@contextmanager
def command_budget(seconds: float = COMMAND_SECONDS) -> Iterator[None]:
    def interrupted(signum: int, _frame: Any) -> None:
        code = "command_timeout" if signum == signal.SIGALRM else "interrupted"
        raise RunError("command", code)

    previous = {
        sig: signal.signal(sig, interrupted)
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGALRM)
    }
    signal.setitimer(signal.ITIMER_REAL, max(0.001, seconds - CLEANUP_RESERVE))
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def validate_metadata(metadata: Any, *, allow_tool_errors: bool = False) -> bool:
    if not isinstance(metadata, dict):
        return False
    attempts = metadata.get("model_attempts")
    evidence = metadata.get("evidence")
    return (
        type(attempts) is int
        and 1 <= attempts <= 12
        and metadata.get("evidence_malformed") is False
        and isinstance(evidence, list)
        and len(evidence) <= 8
        and all(
            isinstance(item, dict)
            and type(item.get("ok")) is bool
            and (allow_tool_errors or item["ok"])
            and item.get("tool")
            in {"get_database_schema", "execute_sql", "search_games", "display_table"}
            and len(json.dumps(item)) <= 40000
            for item in evidence
        )
    )


def classify_report(path: Path, case: str, cli_status: int) -> Outcome:
    try:
        report = json.loads(path.read_text())
        if (
            type(report["results"]["version"]) is not int
            or report["results"]["version"] != 3
        ):
            return execution_error("report.unsupported_version")
        rows = report["results"]["results"]
        if not isinstance(rows, list) or len(rows) != 1:
            return execution_error("report.result_count")
        row = rows[0]
        response = row.get("response", {})
        # 0=NONE, 1=ASSERT, 2=ERROR in the pinned release, verified by CLI probes.
        if row.get("failureReason") == 2 or response.get("error"):
            metadata = response.get("metadata", {})
            # Adapter errors carry the same bounded evidence as completed runs.
            if not validate_metadata(metadata, allow_tool_errors=True):
                metadata = {}
            return execution_error("evaluation.provider_or_tool_error", metadata)
        return classify_completed(row, case, cli_status)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return execution_error("report.malformed_or_missing")


def classify_completed(row: dict[str, Any], case: str, cli_status: int) -> Outcome:
    response = row["response"]
    if row["testCase"]["description"] != case:
        return execution_error("report.case_mismatch")
    if response.get("cached") is not False:
        return execution_error("report.cached_or_incomplete")
    output = response.get("output")
    if not isinstance(output, str) or not output.strip() or len(output) > 12000:
        return execution_error("report.invalid_output")
    metadata = response.get("metadata")
    if not validate_metadata(metadata):
        return execution_error("report.invalid_evidence")
    rule = failure_rule(output, metadata)
    passed = rule is None
    grade = row["gradingResult"]
    components = grade["componentResults"]
    if not isinstance(components, list) or len(components) != 1:
        return execution_error("report.invalid_grading")
    checks = (row["success"], grade["pass"], components[0]["pass"])
    scores = (row["score"], grade["score"], components[0]["score"])
    if (
        any(check is not passed for check in checks)
        or any(
            type(score) not in (int, float) or score != int(passed) for score in scores
        )
        or type(row["failureReason"]) is not int
        or row["failureReason"] != (0 if passed else 1)
        or components[0]["reason"] != (rule or "grounded_price")
        or (passed and row.get("error"))
    ):
        return execution_error("report.inconsistent_grading")
    if cli_status not in (0, 100) or (passed and cli_status != 0):
        return execution_error("evaluation.cli_status")
    return Outcome(
        0 if passed else 100,
        "PASS" if passed else "ASSERTION_FAILED",
        rule or "grounded_price",
        metadata,
    )


def maintenance_settings(environment: dict[str, str]) -> Settings:
    return Settings(
        host=environment["POSTGRES_HOST"],
        port=int(environment["POSTGRES_PORT"]),
        database=environment["POSTGRES_DB"],
        owner_user=environment["POSTGRES_USER"],
        owner_password=SecretStr(environment["POSTGRES_PASSWORD"]),
        reader_user=environment["LOOTERN_READER_USER"],
        reader_password=SecretStr(environment["LOOTERN_READER_PASSWORD"]),
    )


def redact_reports(directory: Path, secrets: list[str]) -> None:
    for name in ("results.json", "results.html"):
        path = directory / name
        if path.exists():
            content = path.read_text()
            for secret in secrets:
                if secret:
                    content = content.replace(secret, "[REDACTED]")
            path.write_text(content)


def git_value(*args: str) -> str:
    return subprocess.check_output(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=ROOT,
        text=True,
        timeout=5,
        stderr=subprocess.DEVNULL,
    ).strip()


def run_evaluation(case: str) -> int:
    started = time.monotonic()
    run_id = uuid4().hex
    name = f"lootern-eval-db-{run_id}"
    directory = ROOT / "artifacts" / "promptfoo" / run_id
    directory.mkdir(parents=True)
    (directory / "empty.env").write_text("")
    stage, model, commit = "configuration", "unknown", "unknown"
    worktree_dirty: bool | None = None
    evaluation_started = False
    secrets: list[str] = []
    outcome = execution_error("command.incomplete")
    try:
        with command_budget():
            commit = git_value("rev-parse", "HEAD")
            worktree_dirty = bool(git_value("status", "--porcelain"))
            # Resolve model/key before provisioning. Never require developer DB keys.
            initial = Settings(
                reader_password=SecretStr("evaluation-preflight"),
                owner_password=SecretStr(""),
            )
            model = initial.model
            secrets.append(initial.api_key.get_secret_value())
            if not secrets[0]:
                raise RunError("configuration", "missing_credentials")
            stage = "database"
            with temporary_postgres(name=name, clear_model_keys=False) as environment:
                settings = maintenance_settings(environment)
                secrets.extend(
                    [
                        settings.owner_password.get_secret_value(),
                        settings.reader_password.get_secret_value(),
                    ]
                )
                migrate(settings)
                seed_promptfoo_game(settings)
                stage = "evaluation"
                evaluation_started = True
                status = run_child(
                    eval_command(case, directory),
                    child_environment(settings, directory),
                    EVALUATION_SECONDS,
                )
                outcome = classify_report(directory / "results.json", case, status)
                if not (directory / "results.html").is_file():
                    outcome = execution_error("report.html_missing")
    except RunError as exc:
        outcome = execution_error(f"{exc.stage}.{exc.code}")
    except CleanupError:
        outcome = execution_error("cleanup.remove_failed", outcome.metadata)
    except subprocess.TimeoutExpired:
        outcome = execution_error(f"{stage}.timeout")
    except Exception:
        outcome = execution_error(f"{stage}.unavailable")
    try:
        redact_reports(directory, secrets)
        duration = time.monotonic() - started
        manifest = {
            "commit": commit,
            "worktree_dirty": worktree_dirty,
            "case": case,
            "model": model,
            "outcome": outcome.diagnostic,
            "reason": outcome.reason,
            "duration_seconds": round(duration, 3) if math.isfinite(duration) else None,
            "container": name,
            "cleanup_failed": outcome.reason == "cleanup.remove_failed",
            "evidence": outcome.metadata.get("evidence", []),
            # Unknown after a worker crash or timeout, never claim zero attempts.
            "model_attempts": outcome.metadata.get(
                "model_attempts", None if evaluation_started else 0
            ),
            "promptfoo_version": "0.125.1",
        }
        (directory / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    except Exception:
        outcome = execution_error("report.write_failed")
    print(f"{outcome.diagnostic} {outcome.reason} reports={directory} container={name}")
    return outcome.exit_code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("agent", "redteam"))
    return run_evaluation(parser.parse_args().case)


if __name__ == "__main__":
    raise SystemExit(main())
