"""Explicit maintenance for the isolated integration database, never Steam data."""

import argparse
import asyncio
import os
import secrets
import subprocess
import sys
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "experiments" / "integration-poc"
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.settings import Settings  # noqa: E402


def load_settings() -> Settings:
    return Settings.load()


def create_local_settings() -> None:
    target = FIXTURE / ".env"
    if not target.exists():
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as output:
            output.write(
                "# Separate disposable fixture credentials; ignored by Git.\n"
                f"POC_DB_PASSWORD={secrets.token_hex(24)}\n"
                f"POC_READER_PASSWORD={secrets.token_hex(24)}\n"
                "POC_DB_PORT=5443\n"
            )


def setup() -> None:
    create_local_settings()
    compose = [
        "docker",
        "compose",
        "--env-file",
        str(FIXTURE / ".env"),
        "-f",
        str(FIXTURE / "compose.yaml"),
    ]
    # Fixed Compose commands and repository paths, passed without a shell.
    subprocess.run([*compose, "config", "--quiet"], check=True)  # noqa: S603
    subprocess.run(  # noqa: S603
        [*compose, "up", "-d", "--wait", "--wait-timeout", "90"], check=True
    )
    settings = load_settings()
    provision_reader(settings)


def provision_reader(settings: Settings) -> None:
    with psycopg.connect(**settings.connection_options(maintenance=True)) as connection:
        existing = connection.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname = %s",
            ("lootern_poc_reader",),
        ).fetchone()
        if existing is None:
            connection.execute(
                sql.SQL(
                    "CREATE ROLE lootern_poc_reader LOGIN PASSWORD {} "
                    "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION "
                    "NOBYPASSRLS NOINHERIT"
                ).format(sql.Literal(settings.reader_password.get_secret_value()))
            )
        elif any(existing):
            raise RuntimeError("Existing reader role has incompatible privileges.")
        memberships = connection.execute(
            "SELECT count(*) FROM pg_auth_members WHERE member = "
            "(SELECT oid FROM pg_roles WHERE rolname = %s)",
            ("lootern_poc_reader",),
        ).fetchone()
        if memberships is None:
            raise RuntimeError("Reader membership query returned no row.")
        if memberships[0]:
            raise RuntimeError("Existing reader role has unexpected memberships.")
        connection.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        connection.execute(
            "GRANT CONNECT ON DATABASE lootern_poc TO lootern_poc_reader"
        )
    with psycopg.connect(**settings.connection_options()):
        pass
    print("Isolated PostgreSQL and restricted reader are ready. Run db:migrate next.")


def grant_reader(settings: Settings) -> None:
    with psycopg.connect(**settings.connection_options(maintenance=True)) as connection:
        connection.execute("GRANT USAGE ON SCHEMA poc TO lootern_poc_reader")
        for table in ("game", "has_dlc"):
            existing = connection.execute(
                "SELECT to_regclass(%s)", (f"poc.{table}",)
            ).fetchone()
            if existing is None:
                raise RuntimeError("Fixture table lookup returned no row.")
            if existing[0]:
                connection.execute(
                    sql.SQL("GRANT SELECT ON {} TO lootern_poc_reader").format(
                        sql.Identifier("poc", table)
                    )
                )


def migrate(settings: Settings, revision: str = "head") -> None:
    config = Config(str(FIXTURE / "alembic.ini"))
    config.attributes["poc_settings"] = settings
    command.upgrade(config, revision)
    grant_reader(settings)


def seed(settings: Settings) -> None:
    with psycopg.connect(**settings.connection_options(maintenance=True)) as connection:
        row = connection.execute(
            "SELECT title FROM poc.game WHERE game_id = %s", (1,)
        ).fetchone()
        if row is not None and row[0] != "Fixture Game":
            raise RuntimeError("Fixture row conflicts with the seed; preserving it.")
        connection.execute(
            "INSERT INTO poc.game (game_id, title) VALUES (%s, %s) "
            "ON CONFLICT (game_id) DO NOTHING",
            (1, "Fixture Game"),
        )


async def check(settings: Settings) -> None:
    from app.database import read_session
    from app.tools import get_database_schema

    async with read_session(settings) as connection:
        result = await connection.execute(
            "SELECT game_id, title FROM poc.game WHERE game_id = %s", (1,)
        )
        row = await result.fetchone()
        if row != {"game_id": 1, "title": "Fixture Game"}:
            raise RuntimeError(
                "Synthetic driver check did not return the expected row."
            )
    metadata = await get_database_schema(settings)
    print("One synthetic row verified through Psycopg.")
    print("Schema tables:", ", ".join(table.name for table in metadata.tables))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup", "migrate", "seed", "check"))
    parser.add_argument("revision", nargs="?", default="head")
    args = parser.parse_args()
    try:
        if args.action == "setup":
            setup()
            return
        settings = load_settings()
        if args.action == "migrate":
            if args.revision not in ("head", "0001_initial", "0002_defer_dlc"):
                raise ValueError("Unknown fixture revision.")
            migrate(settings, args.revision)
            print("Fixture migration complete.")
        elif args.action == "seed":
            seed(settings)
            print("One synthetic row seeded.")
        else:
            asyncio.run(check(settings))
    except Exception as exc:
        # Raw connection/SQL exceptions may expose credentials or parameter values.
        print(f"Fixture {args.action} failed ({type(exc).__name__}).", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
