"""Build and scan a disposable runtime image, or scan an existing local image."""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
TRIVY_VERSION = "0.75.0"


def run(
    *args: str,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    capture_output: bool = False,
    stdout: int | None = None,
) -> subprocess.CompletedProcess[str]:
    # Only fixed tool names, explicit CLI arguments, and locally generated paths.
    return subprocess.run(  # noqa: S603
        args,
        check=True,
        text=True,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE if capture_output else stdout,
    )


def scanner() -> str:
    local = ROOT / ".tools" / "trivy" / "trivy"
    binary = str(local) if local.is_file() else shutil.which("trivy")
    if not binary:
        raise RuntimeError(
            "Trivy is missing. Follow README's optional image scan setup."
        )
    binary = str(Path(binary).resolve())
    result = run(binary, "version", "--format", "json", capture_output=True)
    if json.loads(result.stdout).get("Version") != TRIVY_VERSION:
        raise RuntimeError(
            f"Trivy {TRIVY_VERSION} is required. Update your installation."
        )
    return binary


def scan(binary: str, image: str) -> None:
    identity = run(
        "docker", "image", "inspect", "--format", "{{.Id}}", image, capture_output=True
    ).stdout.strip()
    if not identity.startswith("sha256:") or len(identity) != 71:
        raise RuntimeError("Docker returned an invalid image ID.")
    print(
        f"Scanning local image {image} ({identity}) with Trivy {TRIVY_VERSION}.",
        flush=True,
    )
    # Ignore user policy overrides, but retain Docker selection, proxies, and HOME
    # for the ordinary persistent vulnerability DB and analysis caches.
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("TRIVY_")
    }
    # Trivy does not resolve Docker CLI contexts. Select the same daemon that
    # built/inspected the image, including Docker Desktop and nondefault sockets.
    host = environment.get("DOCKER_HOST")
    if not host or environment.get("DOCKER_CONTEXT"):
        host = run(
            "docker",
            "context",
            "inspect",
            "--format",
            "{{.Endpoints.docker.Host}}",
            capture_output=True,
        ).stdout.strip()
    if not host:
        raise RuntimeError("Docker returned an empty daemon endpoint.")
    with TemporaryDirectory(prefix="lootern-trivy-") as directory:
        config = Path(directory) / "trivy.yaml"
        config.write_text("{}\n")
        ignore = Path(directory) / ".trivyignore"
        ignore.touch()
        run(
            binary,
            "image",
            "--config",
            str(config),
            "--ignorefile",
            str(ignore),
            "--image-src",
            "docker",
            "--docker-host",
            host,
            "--scanners",
            "vuln",
            "--pkg-types",
            "os,library",
            "--severity",
            "HIGH,CRITICAL",
            "--exit-code",
            "1",
            "--ignore-unfixed=false",
            "--format",
            "table",
            "--disable-telemetry",
            identity,
            cwd=directory,
            env=environment,
        )


def interrupted(signum: int, _frame: object) -> None:
    # Unwind the owned-image cleanup on signals as well as ordinary failures.
    raise SystemExit(128 + signum)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--image", help="Scan this local image without building or removing it."
    )
    args = parser.parse_args()
    for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, interrupted)
    try:
        run("docker", "info", stdout=subprocess.DEVNULL)
        binary = scanner()
        if args.image:
            scan(binary, args.image)
        else:
            image = f"lootern-scan:run-{uuid4().hex}"
            try:
                run("docker", "build", "--tag", image, ".", cwd=ROOT)
                scan(binary, image)
            finally:
                # Never prune images or touch containers or database volumes.
                result = subprocess.run(  # noqa: S603
                    ["docker", "image", "rm", image],  # noqa: S607
                    check=False,
                )
                if result.returncode:
                    raise RuntimeError(f"Could not remove scan tag {image}.")
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Image scan failed: {error}. Not a clean result.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
