"""Own a fresh build, isolated loopback server, and uncached browser/audit command."""

import argparse
import hashlib
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO
from urllib.error import URLError
from urllib.request import urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "apps/web/dist"
STARTUP_TIMEOUT = 30


def server_environment() -> dict[str, str]:
    # No inherited provider, database, tracing credentials, or dotenv settings.
    return {
        "PATH": os.defpath,
        "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "apps/api")]),
        "PYTHONUNBUFFERED": "1",
        "LANGSMITH_TRACING": "false",
        "LANGCHAIN_TRACING_V2": "false",
        # Scripted chat fixtures return plain text even when local RAG is enabled.
        "LOOTERN_DOCUMENT_RAG": "false",
    }


@contextmanager
def child(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
    pass_fds: tuple[int, ...] = (),
    stdout: IO[bytes] | None = None,
    stderr: IO[bytes] | None = None,
) -> Iterator[subprocess.Popen[bytes]]:
    # Fixed local tools or a developer-selected test command; no shell or HTTP input.
    process = subprocess.Popen(  # noqa: S603
        command,
        cwd=ROOT,
        start_new_session=True,
        env=env,
        pass_fds=pass_fds,
        stdout=stdout,
        stderr=stderr,
    )
    try:
        yield process
    finally:
        # SIGINT lets Playwright and Lighthouse close their detached browser processes.
        # The group contains only this command and its descendants.
        try:
            os.killpg(process.pid, signal.SIGINT)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)


def run(command: list[str], *, timeout: int, env: dict[str, str] | None = None) -> None:
    with child(command, env=env) as process:
        result = process.wait(timeout=timeout)
        if result:
            raise RuntimeError(f"{command[0]} exited with status {result}.")


def wait_ready(process: subprocess.Popen[bytes], base_url: str) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                "Synthetic server exited before readiness. See server.log."
            )
        try:
            # URL is built from the socket this runner bound, never external input.
            with urlopen(f"{base_url}/health", timeout=1) as response:  # noqa: S310
                if response.status == 200 and json.load(response) == {
                    "status": "ready"
                }:
                    return
        except (URLError, TimeoutError):
            pass
        time.sleep(0.1)
    raise RuntimeError("Synthetic server readiness timed out. See server.log.")


@contextmanager
def built_server(dist: Path, port: int, output: Path) -> Iterator[str]:
    if not (dist / "index.html").is_file():
        raise RuntimeError("Built frontend assets missing. Run pnpm build first.")
    output.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener, (output / "server.log").open("wb") as log:
        # Pass an already-bound descriptor, avoiding port discovery/rebinding races.
        # A collision fails here, before contacting any server.
        listener.bind(("127.0.0.1", port))
        listener.listen(128)
        base_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        with child(
            [
                sys.executable,
                "-m",
                "tests.browser_server",
                "--fd",
                str(listener.fileno()),
                "--dist",
                str(dist),
            ],
            env=server_environment(),
            pass_fds=(listener.fileno(),),
            stdout=log,
            stderr=log,
        ) as process:
            (output / "server.json").write_text(
                json.dumps({"pid": process.pid, "url": base_url}) + "\n"
            )
            wait_ready(process, base_url)
            yield base_url


def interrupted(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


def build_metadata(dist: Path) -> dict[str, object]:
    digest = hashlib.sha256()
    for path in sorted(dist.rglob("*")):
        if path.is_file():
            digest.update(str(path.relative_to(dist)).encode())
            digest.update(path.read_bytes())
    # Read only repository identity/status, never configuration or credentials.
    commit = subprocess.check_output(  # noqa: S603
        ["git", "rev-parse", "HEAD"],  # noqa: S607
        cwd=ROOT,
        text=True,
    ).strip()
    dirty = subprocess.check_output(  # noqa: S603
        ["git", "status", "--porcelain"],  # noqa: S607
        cwd=ROOT,
        text=True,
    )
    return {
        "commit": commit,
        "dirty": bool(dirty),
        "buildSha256": digest.hexdigest(),
        "machine": platform.node(),
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "cpuCount": os.cpu_count(),
        "python": platform.python_version(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["browser", "performance"])
    parser.add_argument(
        "--built", action="store_true", help="Use this suite's fresh build"
    )
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--dist", type=Path, default=DIST)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    if not args.built:
        run(["pnpm", "--filter", "@lootern/web", "build"], timeout=180)
    if args.mode == "browser":
        run(
            [
                "pnpm",
                "--filter",
                "@lootern/web",
                "exec",
                "vite",
                "build",
                "--config",
                "tests/browser/editor-harness.vite.config.ts",
            ],
            timeout=180,
        )
    output = ROOT / "artifacts/browser" / f"{args.mode}-{uuid4().hex}"
    print(f"Server diagnostics: {output.relative_to(ROOT)}", flush=True)
    with built_server(args.dist.resolve(), args.port, output) as base_url:
        metadata = output / "build.json"
        metadata.write_text(json.dumps(build_metadata(args.dist), indent=2) + "\n")
        environment = {
            **os.environ,
            "LOOTERN_TEST_URL": base_url,
            "LOOTERN_TEST_METADATA": str(metadata),
        }
        command = (
            ["pnpm", "--filter", "@lootern/web", "exec", "playwright", "test"]
            if args.mode == "browser"
            else ["node", "scripts/lighthouse.mjs"]
        )
        run(command, timeout=600 if args.mode == "browser" else 900, env=environment)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Browser checks interrupted; owned processes stopped.", file=sys.stderr)
        raise SystemExit(130) from None
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Browser checks failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
