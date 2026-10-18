"""Run push checks and clean up only this invocation's disposable image."""

import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def run(*arguments: str, quiet: bool = False) -> int:
    # Resolve Windows .cmd launchers as well as native executables on PATH.
    executable = shutil.which(arguments[0])
    if executable is None:
        raise FileNotFoundError(f"Required tool is not installed: {arguments[0]}")
    return subprocess.run(  # noqa: S603
        [executable, *arguments[1:]],
        cwd=ROOT,
        check=False,
        stdout=subprocess.DEVNULL if quiet else None,
        stderr=subprocess.DEVNULL if quiet else None,
    ).returncode


def interrupted(signum: int, _frame: object) -> None:
    raise SystemExit(128 + signum)


def main() -> int:
    if run("docker", "info", quiet=True):
        print(
            "Pre-push requires running Docker. Start Docker, then retry pnpm verify:push.",
            file=sys.stderr,
        )
        return 1
    os.environ.update(
        UV_NO_SYNC="1", LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false"
    )
    commands = [
        ("uv", "run", "--locked", "--no-sync", "pre-commit", "validate-config"),
        ("pnpm", "check"),
        ("pnpm", "api:types:verify"),
        ("pnpm", "knip"),
        ("pnpm", "knip:verify"),
        ("pnpm", "--filter", "@lootern/api", "check:verify"),
        ("pnpm", "--filter", "@lootern/web", "lint:verify"),
        ("pnpm", "secrets:staged"),
        ("pnpm", "secrets:verify"),
        ("pnpm", "secrets:history"),
        ("pnpm", "audit:python"),
        ("pnpm", "test:coverage"),
        ("pnpm", "build"),
    ]
    for command in commands:
        status = run(*command)
        if status:
            return status

    image = f"lootern-pre-push:run-{uuid4().hex}"
    signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGHUP"):
        signals.append(signal.SIGHUP)
    previous = {number: signal.signal(number, interrupted) for number in signals}
    try:
        status = run("docker", "build", "--tag", image, ".")
        if status:
            return status
        return run(
            "uv",
            "run",
            "--locked",
            "--no-sync",
            "python",
            "scripts/check_image.py",
            image,
        )
    finally:
        try:
            run("docker", "image", "rm", image, quiet=True)
        finally:
            for number, handler in previous.items():
                signal.signal(number, handler)


if __name__ == "__main__":
    raise SystemExit(main())
