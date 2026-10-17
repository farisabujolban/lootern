"""Explicit database setup, schema upgrades, seed loading, and readiness checks."""

import argparse
import asyncio
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.schema import APPLICATION_TABLES  # noqa: E402
from app.settings import Settings  # noqa: E402

from scripts import schema_snapshot  # noqa: E402


def create_local_settings() -> None:
    target = ROOT / ".env"
    if not target.exists():
        content = (ROOT / ".env.example").read_text()
        content = content.replace(
            "replace-with-a-local-password", secrets.token_hex(24)
        )
        content += f"\nLOOTERN_READER_PASSWORD={secrets.token_hex(24)}\n"
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as output:
            output.write(content)
    elif not os.environ.get("LOOTERN_READER_PASSWORD") and not re.search(
        r"^\s*(?:export\s+)?LOOTERN_READER_PASSWORD\s*=",
        target.read_text(),
        re.MULTILINE,
    ):
        # Preserve every existing setting; add only the previously absent reader key.
        with target.open("a") as output:
            output.write(f"\nLOOTERN_READER_PASSWORD={secrets.token_hex(24)}\n")


def validate_reader(connection: psycopg.Connection, settings: Settings) -> None:
    role = connection.execute(
        "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
        "FROM pg_roles WHERE rolname = %s",
        (settings.reader_user,),
    ).fetchone()
    if role is None or any(role):
        raise RuntimeError("Application reader is missing or has elevated privileges.")
    memberships = connection.execute(
        "SELECT count(*) FROM pg_auth_members WHERE member = "
        "(SELECT oid FROM pg_roles WHERE rolname = %s)",
        (settings.reader_user,),
    ).fetchone()
    if memberships is None or memberships[0]:
        raise RuntimeError("Application reader has unexpected memberships.")


def provision_reader(settings: Settings) -> None:
    if settings.reader_user == settings.owner_user:
        raise ValueError("Reader and maintenance roles must differ.")
    with psycopg.connect(**settings.connection_options(maintenance=True)) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (settings.reader_user,)
        ).fetchone()
        if exists is None:
            connection.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT"
                ).format(
                    sql.Identifier(settings.reader_user),
                    sql.Literal(settings.reader_password.get_secret_value()),
                )
            )
        validate_reader(connection, settings)
        connection.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        connection.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(settings.database), sql.Identifier(settings.reader_user)
            )
        )
    # Existing roles are never silently assigned a new password.
    with psycopg.connect(**settings.connection_options()):
        pass


def setup() -> None:
    create_local_settings()
    # These fixed Compose arguments preserve the normal project's volume and settings.
    subprocess.run(["docker", "compose", "config", "--quiet"], cwd=ROOT, check=True)  # noqa: S603, S607
    subprocess.run(  # noqa: S603, S607
        ["docker", "compose", "up", "-d", "--wait", "--wait-timeout", "90", "db"],  # noqa: S607
        cwd=ROOT,
        check=True,
    )
    provision_reader(Settings.load())
    print("PostgreSQL and the application reader are ready. Run pnpm db:migrate next.")


def grant_reader(settings: Settings) -> None:
    with psycopg.connect(**settings.connection_options(maintenance=True)) as connection:
        validate_reader(connection, settings)
        connection.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(
                sql.Identifier(settings.reader_user)
            )
        )
        for table in APPLICATION_TABLES:
            existing = connection.execute(
                "SELECT to_regclass(%s)", (f"public.{table}",)
            ).fetchone()
            if existing and existing[0]:
                connection.execute(
                    sql.SQL("GRANT SELECT ON {} TO {}").format(
                        sql.Identifier("public", table),
                        sql.Identifier(settings.reader_user),
                    )
                )


def migration_config(settings: Settings) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["settings"] = settings
    return config


def migrate(settings: Settings, revision: str = "head") -> None:
    command.upgrade(migration_config(settings), revision)
    grant_reader(settings)


class PostMigrationError(RuntimeError):
    """An upgrade committed, but a subsequent maintenance phase failed."""


def upgrade_and_export(settings: Settings, revision: str = "head") -> None:
    with schema_snapshot.maintenance_lock(settings):
        exact = schema_snapshot.resolve_revision(settings, revision)
        command.upgrade(migration_config(settings), exact)
        try:
            grant_reader(settings)
        except Exception as exc:
            raise PostMigrationError(
                f"Migration succeeded at {exact}, but reader grants failed. "
                "Schema export was not attempted. Retry pnpm db:migrate."
            ) from exc
        try:
            schema_snapshot.publish(settings, exact, ROOT / "sql" / "schema.sql")
        except Exception as exc:
            raise PostMigrationError(
                f"Migration succeeded at {exact}, but schema-file generation failed. "
                "The previous file was preserved. Retry with pnpm db:schema:export."
            ) from exc


def seed(settings: Settings) -> None:
    content = (ROOT / "sql" / "seed.sql").read_text()
    if not any(
        line.strip() and not line.lstrip().startswith("--")
        for line in content.splitlines()
    ):
        raise ValueError(
            "sql/seed.sql is a placeholder; add reviewed inserts before loading."
        )
    with psycopg.connect(**settings.connection_options(maintenance=True)) as connection:
        connection.execute(content)


async def check(settings: Settings) -> None:
    from app.tools import get_database_schema

    schema = await get_database_schema(settings)
    expected = ScriptDirectory.from_config(
        migration_config(settings)
    ).get_current_head()
    with psycopg.connect(**settings.connection_options(maintenance=True)) as connection:
        revision = connection.execute(
            "SELECT version_num FROM public.alembic_version"
        ).fetchone()
        if revision is None or revision[0] != expected:
            raise RuntimeError("Database is not at the current migration revision.")
        validate_reader(connection, settings)
        for table in APPLICATION_TABLES:
            writable = connection.execute(
                "SELECT has_table_privilege(%s, %s, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')",
                (settings.reader_user, f"public.{table}"),
            ).fetchone()
            if writable is None or writable[0]:
                raise RuntimeError("Application reader has unexpected write access.")
        row = connection.execute("SELECT count(*) FROM public.game").fetchone()
    print("Schema tables:", ", ".join(table.name for table in schema.tables))
    print("Game rows:", row[0] if row else 0)
    print("Migration revision and restricted reader verified.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=(
            "setup",
            "roles",
            "migrate",
            "seed",
            "check",
            "schema-export",
            "schema-check",
        ),
    )
    parser.add_argument("revision", nargs="?", default="head")
    args = parser.parse_args()
    try:
        if args.action == "setup":
            setup()
            return
        settings = Settings.load()
        if args.action == "roles":
            provision_reader(settings)
            print("Application reader provisioned for the configured database.")
        elif args.action == "migrate":
            upgrade_and_export(settings, args.revision)
            print("Database migration complete.")
        elif args.action == "seed":
            seed(settings)
            print("Seed SQL loaded.")
        elif args.action in {"schema-export", "schema-check"}:
            with schema_snapshot.maintenance_lock(settings):
                if args.action == "schema-check":
                    schema_snapshot.verify(settings, ROOT / "sql" / "schema.sql")
                    print("Committed schema.sql matches migration history.")
                else:
                    with psycopg.connect(
                        **settings.connection_options(maintenance=True)
                    ) as connection:
                        row = connection.execute(
                            "SELECT version_num FROM public.alembic_version"
                        ).fetchone()
                    if row is None:
                        raise ValueError("Target has no applied revision.")
                    schema_snapshot.publish(
                        settings, row[0], ROOT / "sql" / "schema.sql"
                    )
                    print("Schema SQL generated without upgrading the target.")
        else:
            asyncio.run(check(settings))
    except PostMigrationError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None
    except Exception as exc:
        # Raw connection/SQL exceptions may expose credentials or parameter values.
        print(f"Database {args.action} failed ({type(exc).__name__}).", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
