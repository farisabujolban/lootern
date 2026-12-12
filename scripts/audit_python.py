"""Audit locked runtime, development, and optional Python dependencies."""

import platform
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def run(arguments: list[str]) -> int:
    # Fixed uv/pip-audit commands and temporary paths, without a shell.
    return subprocess.run(arguments, cwd=ROOT, check=False).returncode  # noqa: S603


def audit_lockfile(lockfile: Path) -> int:
    print(
        f"Audit scope: {lockfile} runtime dependencies, all dependency groups, and all "
        f"extras; markers evaluated for Python {platform.python_version()} on "
        f"{platform.system()} {platform.machine()}. Advisory service: PyPI.",
        flush=True,
    )
    with TemporaryDirectory(prefix="lootern-audit-") as temp:
        requirements = Path(temp) / "requirements.txt"
        status = run(
            [
                "uv",
                "export",
                "--project",
                str(ROOT / lockfile.parent),
                "--locked",
                "--all-extras",
                "--all-groups",
                "--no-emit-project",
                "--format=requirements.txt",
                "--quiet",
                "--output-file",
                str(requirements),
            ]
        )
        if status:
            print(f"{lockfile} export failed; no audit was completed.", file=sys.stderr)
            return status
        status = run(
            [
                sys.executable,
                "-m",
                "pip_audit",
                "--requirement",
                str(requirements),
                "--require-hashes",
                "--disable-pip",
                "--strict",
                "--vulnerability-service=pypi",
                "--progress-spinner=off",
                "--timeout=30",
                # A fresh advisory cache for every run, never a saved clean result.
                "--cache-dir",
                str(Path(temp) / "http-cache"),
            ]
        )
        if status:
            print(
                f"Python audit failed for {lockfile}. Review the findings or collection/network "
                "error above; this is not a clean result.",
                file=sys.stderr,
            )
        return status


def main() -> int:
    root_status = audit_lockfile(Path("uv.lock"))
    voice_status = audit_lockfile(Path("apps/voice/uv.lock"))
    return root_status or voice_status


if __name__ == "__main__":
    raise SystemExit(main())
