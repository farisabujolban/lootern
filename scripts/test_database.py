"""Run tests with a new PostgreSQL server in tmpfs, then remove that server."""

import argparse
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
POSTGRES_IMAGE = (
    "postgres:17.11-bookworm@sha256:"
    "3645570cccdfa447589da9f57dd740faa29b30938e861289a5574b6ca6b03826"
)


def docker(*args: str, env: dict[str, str] | None = None) -> str:
    # Fixed executable; arguments and environment come from this local test runner.
    return subprocess.check_output(  # noqa: S603
        ["docker", *args],  # noqa: S607
        text=True,
        env=env,
    ).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command[:1] == ["--"]:
        command = command[1:]
    command = command or [sys.executable, "-m", "pytest", "-m", "integration", "tests"]
    name = f"lootern-ci-db-{uuid4().hex}"
    bootstrap = secrets.token_hex(24)
    owner = secrets.token_hex(24)
    reader = secrets.token_hex(24)
    try:
        # No Compose project, host env files, or persistent volumes are used.
        docker(
            "run",
            "-d",
            "--name",
            name,
            "--tmpfs",
            "/var/lib/postgresql/data",
            "-p",
            "127.0.0.1::5432",
            "-e",
            "POSTGRES_PASSWORD",
            POSTGRES_IMAGE,
            env={**os.environ, "POSTGRES_PASSWORD": bootstrap},
        )
        port = int(docker("port", name, "5432/tcp").rsplit(":", 1)[1])
        deadline = time.monotonic() + 90
        while True:
            try:
                with psycopg.connect(
                    host="127.0.0.1",
                    port=port,
                    dbname="postgres",
                    user="postgres",
                    password=bootstrap,
                    connect_timeout=2,
                    autocommit=True,
                ) as connection:
                    connection.execute(
                        sql.SQL(
                            "CREATE ROLE lootern_owner LOGIN PASSWORD {} "
                            "NOSUPERUSER CREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                        ).format(sql.Literal(owner))
                    )
                    connection.execute(
                        sql.SQL(
                            "CREATE ROLE lootern_reader LOGIN PASSWORD {} "
                            "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION "
                            "NOBYPASSRLS NOINHERIT"
                        ).format(sql.Literal(reader))
                    )
                    connection.execute("CREATE DATABASE steam OWNER lootern_owner")
                break
            except psycopg.OperationalError:
                if time.monotonic() >= deadline:
                    raise RuntimeError(
                        "Temporary PostgreSQL did not become ready."
                    ) from None
                time.sleep(0.5)
        # Only bootstrap may create access methods. Test databases inherit this
        # harmless heap alias so tests can change storage without elevating owner.
        with psycopg.connect(
            host="127.0.0.1",
            port=port,
            dbname="template1",
            user="postgres",
            password=bootstrap,
            autocommit=True,
        ) as template:
            template.execute(
                "CREATE ACCESS METHOD lootern_test_heap TYPE TABLE "
                "HANDLER pg_catalog.heap_tableam_handler"
            )
        # Process values override any local dotenv files read by Settings.load().
        environment = {
            **os.environ,
            "POSTGRES_HOST": "127.0.0.1",
            "POSTGRES_PORT": str(port),
            "POSTGRES_PASSWORD": owner,
            "POSTGRES_DB": "steam",
            "POSTGRES_USER": "lootern_owner",
            "LOOTERN_READER_USER": "lootern_reader",
            "LOOTERN_READER_PASSWORD": reader,
            "GOOGLE_API_KEY": "",
            "GEMINI_API_KEY": "",
            "LOOTERN_REQUIRE_WEB_BUILD": "0",
            "LOOTERN_ANALYTICAL_TOOLS": "false",
            "LOOTERN_CONVERSATION_MEMORY": "false",
            "LANGSMITH_TRACING": "false",
            "LANGCHAIN_TRACING_V2": "false",
        }
        print(
            "Running tests against temporary PostgreSQL with separate owner/reader roles.",
            flush=True,
        )
        # The optional command is explicitly supplied by the developer, never HTTP input.
        result = subprocess.run(command, cwd=ROOT, env=environment)  # noqa: S603
        return result.returncode
    finally:
        # Remove only this invocation's generated temporary container.
        subprocess.run(  # noqa: S603
            ["docker", "rm", "-f", "-v", name],  # noqa: S607
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        # Connection exception text can contain credentials.
        print(
            f"Temporary database tests failed ({type(exc).__name__}).", file=sys.stderr
        )
        raise SystemExit(1) from None
