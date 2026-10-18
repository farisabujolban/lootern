"""Rebuild immutable migration history and publish or independently check its SQL."""

import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from app.settings import ROOT, Settings
from psycopg import sql

from scripts.test_database import POSTGRES_IMAGE


@contextmanager
def maintenance_lock(settings: Settings) -> Iterator[None]:
    with psycopg.connect(
        **settings.connection_options(maintenance=True), autocommit=True
    ) as connection:
        connection.execute("SET lock_timeout = '5s'")
        connection.execute("SELECT pg_advisory_lock(412010)")
        try:
            yield
        finally:
            connection.execute("SELECT pg_advisory_unlock(412010)")


def config_for(settings: Settings) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["settings"] = settings
    return config


def resolve_revision(settings: Settings, revision: str) -> str:
    resolved = ScriptDirectory.from_config(config_for(settings)).get_revision(revision)
    if resolved is None:
        raise ValueError("A concrete migration revision is required.")
    return resolved.revision


def applied_revision(settings: Settings) -> str:
    with psycopg.connect(**settings.connection_options(maintenance=True)) as connection:
        rows = connection.execute(
            "SELECT version_num FROM public.alembic_version"
        ).fetchall()
    if len(rows) != 1:
        raise ValueError("Target must have exactly one applied revision.")
    return resolve_revision(settings, rows[0][0])


@contextmanager
def scratch_database(settings: Settings) -> Iterator[Settings]:
    name = f"lootern_schema_{uuid4().hex}"
    with psycopg.connect(
        **settings.connection_options(maintenance=True), autocommit=True
    ) as connection:
        connection.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(
                sql.Identifier(name)
            )
        )
    try:
        yield settings.model_copy(update={"database": name})
    finally:
        with psycopg.connect(
            **settings.connection_options(maintenance=True), autocommit=True
        ) as connection:
            connection.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
            )


def dump_schema(settings: Settings) -> str:
    # The pinned client runs independently of installed host PostgreSQL versions.
    host = settings.host
    arguments = ["docker", "run", "--rm", "-e", "PGPASSWORD"]
    if host in {"localhost", "127.0.0.1", "::1"}:
        if sys.platform == "darwin":
            host = "host.docker.internal"
        else:
            arguments += ["--network", "host"]
    arguments += [
        POSTGRES_IMAGE,
        "pg_dump",
        "--schema-only",
        "--no-owner",
        "--no-acl",
        "--schema=public",
        "--exclude-table=public.alembic_version",
        "--host",
        host,
        "--port",
        str(settings.port),
        "--username",
        settings.owner_user,
        "--dbname",
        settings.database,
    ]
    result = subprocess.run(  # noqa: S603
        arguments,
        check=True,
        text=True,
        capture_output=True,
        env={**os.environ, "PGPASSWORD": settings.owner_password.get_secret_value()},
        timeout=120,
    )
    # Only a trusted database rebuilt from repository migrations is dumped here.
    # Keep pg_dump's guard, but normalize its random token for meaningful comparisons.
    content = result.stdout.replace(
        "CREATE SCHEMA public;", "CREATE SCHEMA IF NOT EXISTS public;"
    )
    normalized = re.sub(
        r"(?m)^(\\(?:un)?restrict) \S+$",
        r"\1 looternTrustedMigrationSnapshot",
        content,
    )
    return normalized.rstrip() + "\n"


def generate(settings: Settings, revision: str) -> str:
    with scratch_database(settings) as scratch:
        command.upgrade(config_for(scratch), revision)
        return dump_schema(scratch)


def publish(settings: Settings, revision: str, target: Path) -> None:
    content = generate(settings, revision)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent, delete=False
        ) as output:
            temporary = Path(output.name)
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def verify(settings: Settings, target: Path) -> None:
    revision = resolve_revision(settings, "head")
    expected = generate(settings, revision)
    if not target.exists() or target.read_text(encoding="utf-8") != expected:
        raise ValueError("schema.sql is stale; regenerate it from migration history.")
