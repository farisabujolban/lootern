"""Schema publication must not corrupt a prior file or misreport a committed upgrade."""

import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest
from app.settings import Settings

from scripts import database, schema_snapshot
from scripts.test_database import POSTGRES_IMAGE


def test_shorter_export_replaces_every_old_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "schema.sql"
    target.write_text("old\n" * 50 + "STALE TRAILING SQL\n")
    monkeypatch.setattr(schema_snapshot, "generate", lambda *_: "new\n" * 40)
    schema_snapshot.publish(None, "revision", target)  # type: ignore[arg-type]
    assert target.read_text() == "new\n" * 40
    assert list(tmp_path.iterdir()) == [target]


def test_generation_failure_preserves_previous_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "schema.sql"
    target.write_text("previous complete schema\n")

    def fail(*_):
        raise RuntimeError("export failed")

    monkeypatch.setattr(schema_snapshot, "generate", fail)
    with pytest.raises(RuntimeError, match="export failed"):
        schema_snapshot.publish(None, "revision", target)  # type: ignore[arg-type]
    assert target.read_text() == "previous complete schema\n"


def test_failed_atomic_replace_preserves_file_and_cleans_temporary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "schema.sql"
    target.write_text("previous\n")
    monkeypatch.setattr(schema_snapshot, "generate", lambda *_: "new\n")

    def fail(*_):
        raise OSError("replace failed")

    monkeypatch.setattr(schema_snapshot.os, "replace", fail)
    with pytest.raises(OSError, match="replace failed"):
        schema_snapshot.publish(None, "revision", target)  # type: ignore[arg-type]
    assert target.read_text() == "previous\n"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.integration
def test_committed_schema_matches_migration_history(database: Settings) -> None:
    schema_snapshot.verify(database, schema_snapshot.ROOT / "sql" / "schema.sql")


@pytest.mark.integration
def test_maintenance_operations_share_a_serialization_lock(database: Settings) -> None:
    with psycopg.connect(
        **database.connection_options(maintenance=True), autocommit=True
    ) as other:
        with schema_snapshot.maintenance_lock(database):
            assert other.execute("SELECT pg_try_advisory_lock(412010)").fetchone() == (
                False,
            )
        assert other.execute("SELECT pg_try_advisory_lock(412010)").fetchone() == (
            True,
        )
        other.execute("SELECT pg_advisory_unlock(412010)")


@pytest.mark.integration
def test_post_commit_export_failure_is_explicit_and_does_not_undo_migration(
    empty_database: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "sql").mkdir()
    target = tmp_path / "sql" / "schema.sql"
    target.write_text("previous schema\n")
    monkeypatch.setattr(database, "ROOT", tmp_path)
    # Keep the real migration environment while changing only the publication path.
    monkeypatch.setattr(database, "migration_config", schema_snapshot.config_for)

    def fail(*_):
        raise RuntimeError("failed export")

    monkeypatch.setattr(schema_snapshot, "generate", fail)
    with pytest.raises(
        database.PostMigrationError,
        match="Migration succeeded.*schema-file generation failed",
    ):
        database.upgrade_and_export(empty_database)
    assert target.read_text() == "previous schema\n"
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as connection:
        assert connection.execute(
            "SELECT version_num FROM public.alembic_version"
        ).fetchone() == ("0004_source_imports",)


@pytest.mark.integration
def test_export_is_deterministic_independent_and_restorable(
    database: Settings,
    tmp_path: Path,
) -> None:
    # Add a target-only object to prove export inputs come exclusively from migrations.
    with psycopg.connect(**database.connection_options(maintenance=True)) as connection:
        connection.execute("CREATE TABLE public.unrelated_target_object (secret TEXT)")
    target = tmp_path / "schema.sql"
    schema_snapshot.publish(database, "0004_source_imports", target)
    first = target.read_text()
    assert "unrelated_target_object" not in first
    assert "alembic_version" not in first
    schema_snapshot.verify(database, target)
    assert target.read_text() == first
    target.write_text(first + "\nSELECT 'stale';\n")
    with pytest.raises(ValueError, match="stale"):
        schema_snapshot.verify(database, target)
    assert target.read_text().endswith("SELECT 'stale';\n")
    with schema_snapshot.scratch_database(database) as restore:
        host = restore.host
        arguments = ["docker", "run", "--rm", "-i", "-e", "PGPASSWORD"]
        if sys.platform == "darwin":
            host = "host.docker.internal"
        else:
            arguments += ["--network", "host"]
        arguments += [
            POSTGRES_IMAGE,
            "psql",
            "-X",
            "-v",
            "ON_ERROR_STOP=1",
            "-h",
            host,
            "-p",
            str(restore.port),
            "-U",
            restore.owner_user,
            "-d",
            restore.database,
        ]
        subprocess.run(  # noqa: S603
            arguments,
            input=first,
            text=True,
            check=True,
            capture_output=True,
            env={**os.environ, "PGPASSWORD": restore.owner_password.get_secret_value()},
        )  # noqa: S603
        with psycopg.connect(
            **restore.connection_options(maintenance=True)
        ) as connection:
            assert connection.execute(
                "SELECT count(*) FROM public.game"
            ).fetchone() == (0,)
            assert connection.execute(
                "SELECT to_regclass('public.active_review')"
            ).fetchone() == ("active_review",)


@pytest.mark.integration
def test_export_uses_the_requested_historical_revision(database: Settings) -> None:
    earlier = schema_snapshot.generate(database, "0002_defer_dlc")
    assert "CREATE TABLE poc.game" in earlier
    assert "CREATE TABLE public.game" not in earlier
    assert "active_catalog" not in earlier
