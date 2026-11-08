"""Verify documents against disposable Chroma and ClamAV containers."""

import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]

CHROMA_IMAGE = "chromadb/chroma:1.5.9@sha256:1e0b73a187a28757c572acba508c46f48c9e8b0acaf5c20e6d95cdedce1acdf6"
CLAMAV_IMAGE = "clamav/clamav:stable-debian@sha256:c21aa18cc0a358678255a3dfb343a4555b58f71b97d7b869df8fdf7ea0a5b4b1"


def docker(*args: str, timeout: int = 45) -> str:
    return subprocess.check_output(  # noqa: S603
        ["docker", *args],  # noqa: S607
        text=True,
        stderr=subprocess.PIPE,
        timeout=timeout,
    ).strip()


def wait_for_chroma(port: int, timeout: float = 60) -> None:
    expires = time.monotonic() + timeout
    while time.monotonic() < expires:
        try:
            response = httpx.get(f"http://127.0.0.1:{port}/api/v2/heartbeat", timeout=2)
            if response.is_success:
                return
        except httpx.RequestError:
            pass
        time.sleep(1)
    raise RuntimeError("Disposable Chroma did not become ready.")


def main() -> int:
    chroma = f"lootern-doc-chroma-{uuid4().hex}"
    scanner = f"lootern-doc-scan-{uuid4().hex}"
    tools = tempfile.TemporaryDirectory(prefix="lootern-doc-tools-")
    environment = {
        **os.environ,
        "HF_HOME": str(ROOT / ".tools/document-model"),
    }
    try:
        # Docker can reassign a random published port when a container restarts.
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            chroma_port = probe.getsockname()[1]
        docker(
            "run",
            "-d",
            "--name",
            chroma,
            "--mount",
            "type=volume,destination=/data",
            "-p",
            f"127.0.0.1:{chroma_port}:8000",
            CHROMA_IMAGE,
        )
        docker(
            "run",
            "-d",
            "--name",
            scanner,
            "-p",
            "127.0.0.1::3310",
            "-e",
            "CLAMD_CONF_AlertExceedsMax=yes",
            CLAMAV_IMAGE,
        )
        scan_port = int(docker("port", scanner, "3310/tcp").rsplit(":", 1)[1])
        environment.update(
            {
                "CHROMA_HOST": "127.0.0.1",
                "CHROMA_PORT": str(chroma_port),
                "DOCUMENT_MODEL_CACHE": str(ROOT / ".tools/document-model/hub"),
                "DOCUMENT_TEST_CHROMA_CONTAINER": chroma,
                "CLAMAV_HOST": "127.0.0.1",
                "CLAMAV_PORT": str(scan_port),
                "DOCUMENT_TEST_ISOLATED": "true",
            }
        )
        wait_for_chroma(chroma_port)
        expires = time.monotonic() + 300
        while True:
            try:
                with socket.create_connection(
                    ("127.0.0.1", scan_port), timeout=2
                ) as connection:
                    connection.sendall(b"zPING\0")
                    if connection.recv(32) != b"PONG\0":
                        raise OSError("ClamAV is not ready.")
                break
            except Exception:
                if time.monotonic() >= expires:
                    raise RuntimeError(
                        "Disposable document services did not become ready."
                    ) from None
                time.sleep(1)
        if shutil.which("tesseract") is None:
            docker_path = shutil.which("docker")
            if docker_path is None:
                raise RuntimeError("Docker is required for container-based OCR.")
            # Install only inside this disposable scanner. The host is unchanged.
            docker("exec", scanner, "apt-get", "-qq", "update", timeout=180)
            docker(
                "exec",
                scanner,
                "apt-get",
                "-y",
                "-qq",
                "install",
                "--no-install-recommends",
                "tesseract-ocr",
                timeout=180,
            )
            wrapper = Path(tools.name) / "tesseract"
            wrapper.write_text(
                f"#!/bin/sh\n"
                f"exec {shlex.quote(str(Path(docker_path).resolve()))} exec -i "
                f'{scanner} tesseract stdin stdout -l eng < "$1"\n',
                encoding="utf-8",
            )
            wrapper.chmod(0o700)
            environment["PATH"] = (
                f"{tools.name}{os.pathsep}{environment.get('PATH', '')}"
            )
        return subprocess.run(  # noqa: S603
            [sys.executable, "-m", "pytest", "tests/documents_integration.py", "-q"],
            cwd=ROOT,
            env=environment,
            check=False,
        ).returncode
    except (OSError, RuntimeError, subprocess.SubprocessError):
        print(
            "Disposable document verification failed. Check Docker and image availability.",
            file=sys.stderr,
        )
        return 1
    finally:
        tools.cleanup()
        for name in (scanner, chroma):
            try:
                docker("rm", "-f", "-v", name)
            except subprocess.SubprocessError:
                print(f"Could not remove disposable container {name}.", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
