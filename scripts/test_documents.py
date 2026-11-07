"""Verify documents against disposable Neo4j and ClamAV containers."""

import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.document_store import DocumentStore  # noqa: E402
from app.documents import DocumentSettings  # noqa: E402
from pydantic import SecretStr  # noqa: E402

NEO4J_IMAGE = "neo4j:5.26-community@sha256:42ef3ebfd671ebd01fdebb6dcbe80cf7b45eef2aa3d346ef4132f7ef31e67d2f"
CLAMAV_IMAGE = "clamav/clamav:stable-debian@sha256:c21aa18cc0a358678255a3dfb343a4555b58f71b97d7b869df8fdf7ea0a5b4b1"


def docker(*args: str, env: dict[str, str] | None = None, timeout: int = 45) -> str:
    return subprocess.check_output(  # noqa: S603
        ["docker", *args],  # noqa: S607
        text=True,
        stderr=subprocess.PIPE,
        env=env,
        timeout=timeout,
    ).strip()


def main() -> int:
    graph = f"lootern-doc-graph-{uuid4().hex}"
    scanner = f"lootern-doc-scan-{uuid4().hex}"
    password = secrets.token_hex(24)
    tools = tempfile.TemporaryDirectory(prefix="lootern-doc-tools-")
    environment = {
        **os.environ,
        "NEO4J_AUTH": f"neo4j/{password}",
        "NEO4J_PASSWORD": password,
        "NEO4J_USER": "neo4j",
        "NEO4J_DATABASE": "neo4j",
        "HF_HOME": str(ROOT / ".tools/document-model"),
    }
    try:
        docker(
            "run",
            "-d",
            "--name",
            graph,
            "--tmpfs",
            "/data",
            "-p",
            "127.0.0.1::7687",
            "-e",
            "NEO4J_AUTH",
            NEO4J_IMAGE,
            env=environment,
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
        graph_port = int(docker("port", graph, "7687/tcp").rsplit(":", 1)[1])
        scan_port = int(docker("port", scanner, "3310/tcp").rsplit(":", 1)[1])
        environment.update(
            {
                "NEO4J_URI": f"bolt://127.0.0.1:{graph_port}",
                "CLAMAV_HOST": "127.0.0.1",
                "CLAMAV_PORT": str(scan_port),
                "DOCUMENT_TEST_ISOLATED": "true",
            }
        )
        settings = DocumentSettings(
            uri=environment["NEO4J_URI"],
            password=SecretStr(password),
            database="neo4j",
            user="neo4j",
        )
        expires = time.monotonic() + 300
        while True:
            try:
                with DocumentStore(settings) as store:
                    store.read("RETURN 1 AS ready")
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
                f'#!/bin/sh\nexec docker exec -i {scanner} tesseract stdin stdout -l eng < "$1"\n',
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
        for name in (scanner, graph):
            try:
                docker("rm", "-f", "-v", name)
            except subprocess.SubprocessError:
                print(f"Could not remove disposable container {name}.", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
