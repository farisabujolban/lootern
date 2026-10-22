"""Run the optional, pinned local Semgrep CE scan without application credentials."""

import argparse
import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SEMGREP_VERSION = "1.140.0"
SUFFIXES = {".py", ".ts", ".tsx"}
EXCLUDED = {
    ".git",
    ".semgrep",
    ".tools",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    "coverage",
    "__pycache__",
    ".turbo",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "data",
    "playwright-report",
    "test-results",
}


def run(
    args: list[str], *, cwd: Path, env: dict[str, str]
) -> subprocess.CompletedProcess:
    # Arguments contain fixed switches and paths selected by this wrapper, never a shell.
    return subprocess.run(  # noqa: S603
        args, cwd=cwd, env=env, text=True, capture_output=True, check=False, timeout=180
    )


def environment(directory: Path) -> dict[str, str]:
    # Do not pass application credentials, tokens, scanner overrides or saved login.
    allowed = {"PATH", "LANG", "LC_ALL", "SYSTEMROOT", "SSL_CERT_FILE", "SSL_CERT_DIR"}
    result = {key: value for key, value in os.environ.items() if key in allowed}
    result.update(
        SEMGREP_SETTINGS_FILE=str(directory / "settings.yaml"),
        SEMGREP_LOG_FILE=str(directory / "semgrep.log"),
        SEMGREP_SEND_METRICS="off",
        SEMGREP_ENABLE_VERSION_CHECK="0",
    )
    return result


def scanner(env: dict[str, str], directory: Path) -> str:
    local = ROOT / ".tools" / "bin" / "semgrep"
    binary = str(local) if local.is_file() else shutil.which("semgrep")
    if not binary:
        raise RuntimeError(
            "Semgrep is missing. Follow README's optional source scan setup."
        )
    # Preserve the executable symlink name used by the uv tool installation.
    binary = str(Path(binary).absolute())
    version = run([binary, "--legacy", "--version"], cwd=directory, env=env)
    if version.returncode or version.stdout.strip() != SEMGREP_VERSION:
        raise RuntimeError(
            f"Semgrep {SEMGREP_VERSION} is required. {version.stderr.strip()}"
        )
    return binary


def selected(path: Path) -> bool:
    return (
        path.suffix in SUFFIXES
        and not EXCLUDED.intersection(path.parts)
        and not any(part.startswith(".env") for part in path.parts)
        and not path.is_relative_to("apps/web/src/generated")
    )


def sources() -> dict[str, bytes]:
    # Include tracked and unignored new files; inspect their current working-tree bytes.
    result = subprocess.run(  # noqa: S603
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    paths = {Path(os.fsdecode(name)) for name in result.stdout.split(b"\0") if name}
    files = {}
    for path in sorted(paths):
        if not selected(path):
            continue
        source = ROOT / path
        if not source.exists() and not source.is_symlink():
            continue  # Tracked file deleted in the current working tree.
        if source.is_symlink() or not source.resolve().is_relative_to(ROOT):
            raise RuntimeError(f"Refusing source symlink: {path}")
        files[path.as_posix()] = source.read_bytes()
    missing = SUFFIXES - {Path(name).suffix for name in files}
    if missing:
        raise RuntimeError(f"Missing expected language targets: {sorted(missing)}")
    return files


def copy_rules(destination: Path, config: Path) -> None:
    manifest = json.loads((config / "manifest.json").read_text())
    rules = manifest["rules"]
    if not rules:
        raise RuntimeError("The pinned rule inventory is empty.")
    for rule in rules:
        path = Path(rule["path"])
        if path.is_absolute() or ".." in path.parts or path.parts[0] != "rules":
            raise RuntimeError("Invalid local rule path.")
        content = (config / path).read_bytes()
        if hashlib.sha256(content).hexdigest() != rule["sha256"]:
            raise RuntimeError(f"Pinned rule checksum mismatch: {path}")
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


def inspect_report(report: dict, expected: set[str], status: int) -> None:
    if (
        report.get("version") != SEMGREP_VERSION
        or report.get("engine_requested") != "OSS"
    ):
        raise RuntimeError("Unexpected scanner version or engine in output.")
    for field in ("results", "errors", "skipped_rules"):
        if not isinstance(report.get(field), list):
            raise RuntimeError(f"Incomplete scanner output: missing {field}.")
    scanned = report.get("paths", {}).get("scanned")
    if not isinstance(scanned, list) or set(scanned) != expected:
        missing = expected - set(scanned or [])
        raise RuntimeError(f"Incomplete target coverage. Missing: {sorted(missing)}")
    if report["errors"] or report["skipped_rules"]:
        raise RuntimeError(
            f"Scanner errors or skipped rules: {report['errors']} {report['skipped_rules']}"
        )
    if report.get("time", {}).get("fixpoint_timeouts"):
        raise RuntimeError("Taint analysis timed out.")
    if status not in (0, 1) or (status == 1 and not report["results"]):
        raise RuntimeError(f"Semgrep failed with exit status {status}.")


def scan_files(binary: str, files: dict[str, bytes], config: Path) -> list[dict]:
    if not files:
        raise RuntimeError("No source targets selected.")
    for name, content in files.items():
        if Path(name).suffix == ".py":
            try:
                ast.parse(content, filename=name)
            except SyntaxError as error:
                raise RuntimeError(
                    f"Python parse failed at {name}:{error.lineno}"
                ) from error
    with TemporaryDirectory(prefix="lootern-semgrep-") as temporary:
        directory = Path(temporary)
        copy_rules(directory, config)
        # A clean snapshot has no repository/user ignore policy or credentials.
        # Disable default ignores explicitly so maintained tests are scanned.
        (directory / ".semgrepignore").write_text("")
        for name, content in files.items():
            target = directory / "work" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        result = run(
            [
                binary,
                "scan",
                "--legacy",
                "--oss-only",
                "--error",
                "--strict",
                "--metrics=off",
                "--disable-version-check",
                "--json",
                "--no-git-ignore",
                "--x-ignore-semgrepignore-files",
                "--max-target-bytes=0",
                "--timeout=10",
                "--timeout-threshold=1",
                "--jobs=2",
                "--config",
                "rules",
                "work",
            ],
            cwd=directory,
            env=environment(directory),
        )
        if not result.stdout.startswith("{"):
            raise RuntimeError(f"Missing JSON scan output. {result.stderr.strip()}")
        report = json.loads(result.stdout)
        inspect_report(report, {f"work/{name}" for name in files}, result.returncode)
        return report["results"]


def verify_failures(binary: str) -> None:
    for name, content in {
        "broken.py": b"def invalid(:\n",
        "broken.ts": b"const = ; eval(input)\n",
    }.items():
        try:
            scan_files(binary, {name: content}, ROOT / ".semgrep")
        except RuntimeError:
            pass
        else:
            raise RuntimeError(f"The scan accepted a parse error in {name}.")
    with TemporaryDirectory(prefix="lootern-semgrep-bad-rule-") as temporary:
        config = Path(temporary)
        shutil.copytree(ROOT / ".semgrep" / "rules", config / "rules")
        manifest = json.loads((ROOT / ".semgrep" / "manifest.json").read_text())
        rule = manifest["rules"][0]
        content = b"rules: [{id: invalid-rule}]\n"
        (config / rule["path"]).write_bytes(content)
        rule["sha256"] = hashlib.sha256(content).hexdigest()
        (config / "manifest.json").write_text(json.dumps(manifest))
        try:
            scan_files(binary, {"clean.py": b"value = 1\n"}, config)
        except RuntimeError:
            pass
        else:
            raise RuntimeError("The real engine accepted an invalid rule.")


def verify(binary: str) -> None:
    fixtures = ROOT / ".semgrep" / "fixtures"
    cases = json.loads((fixtures / "expected.json").read_text())
    for name, expected in cases.items():
        findings = scan_files(
            binary, {name: (fixtures / f"{name}.txt").read_bytes()}, ROOT / ".semgrep"
        )
        actual = sorted(item["check_id"] for item in findings)
        if actual != sorted(expected):
            raise RuntimeError(f"Fixture {name}: expected {expected}, got {actual}")
    inventory = {
        "tests/check.py": b"value = 1\n",
        "scripts/check.py": b"value = 1\n",
        "migrations/check.py": b"value = 1\n",
        "apps/web/tests/check.tsx": b"export const value = <div>safe</div>;\n",
        "vite.config.ts": b"export const value = 1;\n",
    }
    if scan_files(binary, inventory, ROOT / ".semgrep"):
        raise RuntimeError("Unexpected inventory fixture findings.")
    verify_failures(binary)
    print(f"Real-engine rule, inventory and failure fixtures passed: {len(cases) + 4}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", action="store_true", help="Run real-engine rule fixtures."
    )
    args = parser.parse_args()
    started = time.monotonic()
    try:
        with TemporaryDirectory(prefix="lootern-semgrep-version-") as temporary:
            directory = Path(temporary)
            binary = scanner(environment(directory), directory)
        if args.verify:
            verify(binary)
        else:
            files = sources()
            counts = {
                suffix: sum(Path(name).suffix == suffix for name in files)
                for suffix in sorted(SUFFIXES)
            }
            print(
                f"Semgrep CE {SEMGREP_VERSION}: full selected working tree, {counts}.",
                flush=True,
            )
            findings = scan_files(binary, files, ROOT / ".semgrep")
            for item in findings:
                location = item["path"].removeprefix("work/")
                print(
                    f"{location}:{item['start']['line']}: {item['check_id']}: {item['extra']['message']}"
                )
            if findings:
                raise RuntimeError(f"{len(findings)} unsuppressed finding(s).")
            print(f"All {len(files)} selected targets scanned; no findings.")
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as error:
        print(f"Source scan failed: {error}. Not a clean result.", file=sys.stderr)
        return 1
    print(f"Elapsed: {time.monotonic() - started:.2f}s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
