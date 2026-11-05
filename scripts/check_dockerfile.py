"""Validate the root Dockerfile without building an application image."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HADOLINT_VERSION = "2.14.0"
MIN_BUILDX_VERSION = (0, 15, 0)


def run(*args: str, capture_output: bool = False) -> subprocess.CompletedProcess[str]:
    # Personal Hadolint environment settings must not override repository policy.
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("HADOLINT_")
    }
    # Fixed tool names and argument lists; no shell or user-supplied commands.
    return subprocess.run(  # noqa: S603
        args,
        cwd=ROOT,
        env=environment,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture_output else None,
    )


def hadolint() -> str:
    local = ROOT / ".tools" / "hadolint" / "hadolint"
    binary = str(local) if local.is_file() else shutil.which("hadolint")
    if not binary:
        raise RuntimeError(
            "Hadolint is missing. Follow README's Dockerfile validation setup."
        )
    binary = str(Path(binary).resolve())
    version = run(binary, "--version", capture_output=True).stdout.strip()
    if version != f"Haskell Dockerfile Linter {HADOLINT_VERSION}":
        raise RuntimeError(f"Hadolint {HADOLINT_VERSION} is required.")
    print(version, flush=True)
    return binary


def validate() -> None:
    binary = hadolint()
    version = run("docker", "buildx", "version", capture_output=True).stdout.strip()
    match = re.search(
        r"\bv(\d+)\.(\d+)\.(\d+)(?:-desktop\.\d+)?(?:\+\S+)?(?:\s|$)", version
    )
    if not match or tuple(map(int, match.groups())) < MIN_BUILDX_VERSION:
        raise RuntimeError("Docker Buildx 0.15.0 or later is required.")
    print(version, flush=True)
    run("docker", "info", capture_output=True)
    run(
        binary,
        "--config",
        str(ROOT / ".hadolint.yaml"),
        "--failure-threshold",
        "warning",
        "--format",
        "tty",
        "Dockerfile",
    )
    # Keep the Dockerfile/context and any future build options aligned with
    # check_push.sh's production build. Stable checks run by default.
    run("docker", "build", "--check", ".")


def main() -> int:
    try:
        validate()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(
            f"Dockerfile validation failed: {error}. Not a clean result.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
