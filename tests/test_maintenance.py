"""Local setup must preserve existing configuration and never add test data."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import database


def test_maintenance_command_runs_outside_repository(tmp_path: Path) -> None:
    # Exercise the documented script entry point, which pytest imports bypass.
    result = subprocess.run(  # noqa: S603
        [sys.executable, str(database.ROOT / "scripts" / "database.py"), "--help"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=True,
    )
    assert "schema-check" in result.stdout
    assert "schema-export" in result.stdout


def test_setup_adds_only_a_missing_reader_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(database, "ROOT", tmp_path)
    monkeypatch.delenv("LOOTERN_READER_PASSWORD", raising=False)
    original = "POSTGRES_DB=my_catalog\nPOSTGRES_PASSWORD=keep-owner\nGOOGLE_API_KEY=keep-provider\n"
    path = tmp_path / ".env"
    path.write_text(original)
    database.create_local_settings()
    first = path.read_text()
    assert first.startswith(original)
    assert first.count("LOOTERN_READER_PASSWORD=") == 1
    database.create_local_settings()
    assert path.read_text() == first


def test_setup_preserves_existing_reader_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(database, "ROOT", tmp_path)
    path = tmp_path / ".env"
    original = "POSTGRES_DB=custom\nLOOTERN_READER_PASSWORD=keep-reader\n"
    path.write_text(original)
    database.create_local_settings()
    assert path.read_text() == original


def test_new_setup_generates_both_local_passwords(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    template = (database.ROOT / ".env.example").read_text()
    monkeypatch.setattr(database, "ROOT", tmp_path)
    (tmp_path / ".env.example").write_text(template)
    database.create_local_settings()
    content = (tmp_path / ".env").read_text()
    assert "replace-with-a-local" not in content
    assert content.count("\nLOOTERN_READER_PASSWORD=") == 1
    if os.name != "nt":
        assert (tmp_path / ".env").stat().st_mode & 0o777 == 0o600
