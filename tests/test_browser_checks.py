"""Isolation and lifecycle checks for the built-page runner, without a browser."""

import importlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_settings import DotEnvSettingsSource

from scripts import browser_checks as runner
from tests.browser_server import ANSWER, fixture_app


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    path = tmp_path / "dist"
    path.mkdir()
    (path / "index.html").write_text("<!doctype html><title>Synthetic page</title>")
    return path


def test_import_and_lifespan_never_load_developer_configuration(
    dist: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.factory as factory
    from app.settings import Settings

    def forbidden(*_args: object, **_kwargs: object) -> None:
        raise AssertionError(
            "Fixture read developer configuration or opened a service."
        )

    # Reload catches accidental module-level app construction, even if .env is absent.
    original_read = DotEnvSettingsSource._read_env_files

    def no_dotenv(source: DotEnvSettingsSource) -> object:
        assert source.env_file is None, "Fixture selected a developer dotenv file."
        return original_read(source)

    monkeypatch.setattr(DotEnvSettingsSource, "_read_env_files", no_dotenv)
    monkeypatch.setattr(Settings, "load", forbidden)
    monkeypatch.setattr("psycopg.connect", forbidden)
    monkeypatch.setattr("app.agent.ChatService.__init__", forbidden)
    monkeypatch.setenv("CHAT_RATE_LIMIT_REQUESTS", "invalid-developer-value")
    importlib.reload(factory)
    with TestClient(fixture_app(dist)) as client:
        assert client.get("/health").json() == {"status": "ready"}
        assert client.get("/").status_code == 200
        assert (
            client.post("/api/chat", json={"message": "Synthetic question"}).json()[
                "answer"
            ]
            == ANSWER
        )
        assert client.post("/__fixture/reset", json={"mode": "error-once"}).is_success
        assert client.post("/api/chat", json={"message": "Error"}).status_code == 502
        assert client.post("/api/chat", json={"message": "Retry"}).status_code == 200
        assert client.post(
            "/__fixture/reset", json={"mode": "tables", "memory": True}
        ).is_success
        created = client.post("/api/conversations", json={}).json()
        headers = {"Authorization": "Bearer " + created["capability"]}
        tables = client.post(
            "/api/chat",
            headers=headers,
            json={
                "message": "Tables",
                "conversation_id": created["conversation_id"],
                "submission_id": "00000000-0000-4000-8000-000000000001",
                "expected_revision": 0,
            },
        )
        assert tables.status_code == 200 and len(tables.json()["tables"]) == 2
        snapshot = client.get(
            "/api/conversations/" + created["conversation_id"], headers=headers
        )
        assert len(snapshot.json()["turns"][0]["tables"]) == 2
    assert not any(
        key.startswith(("POSTGRES", "GOOGLE", "GEMINI", "CHAT_", "LOOTERN_"))
        for key in runner.server_environment()
    )


def test_fixture_routes_are_absent_from_production(dist: Path) -> None:
    from app.factory import create_app

    fixture = fixture_app(dist)
    production = create_app(
        service=fixture.state.service,
        web_dist=dist,
        admission_settings=fixture.state.admission.settings,
    )
    with TestClient(production) as client:
        assert (
            client.post("/__fixture/reset", json={"mode": "success"}).status_code == 404
        )
        assert client.get("/__fixture/state").status_code == 404


def test_missing_assets_fail_without_starting_a_server(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="assets missing"):
        with runner.built_server(tmp_path / "missing", 0, tmp_path / "logs"):
            pytest.fail("Unexpected ready server")
    assert not (tmp_path / "logs/server.json").exists()


def test_occupied_port_is_never_reused(dist: Path, tmp_path: Path) -> None:
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        with pytest.raises(OSError):
            with runner.built_server(
                dist, occupied.getsockname()[1], tmp_path / "logs"
            ):
                pytest.fail("Attached to an unrelated server")
    assert not (tmp_path / "logs/server.json").exists()


def assert_port_closed(url: str) -> None:
    port = int(url.rsplit(":", 1)[1])
    with socket.socket() as probe:
        probe.settimeout(1)
        assert probe.connect_ex(("127.0.0.1", port)) != 0


def test_server_stops_after_a_failed_check(dist: Path, tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="Broken check"):
        with runner.built_server(dist, 0, tmp_path / "logs") as url:
            raise RuntimeError("Broken check")
    assert_port_closed(url)
    assert (tmp_path / "logs/server.log").is_file()


def test_server_startup_failure_preserves_diagnostics(
    dist: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        runner, "server_environment", lambda: {"PYTHONPATH": "/missing"}
    )
    # Change only the subprocess working directory so tests.browser_server cannot import.
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    with pytest.raises(RuntimeError, match="exited before readiness"):
        with runner.built_server(dist, 0, tmp_path / "logs"):
            pytest.fail("Unexpected ready server")
    assert "tests.browser_server" in (tmp_path / "logs/server.log").read_text()


def test_readiness_timeout_is_finite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "STARTUP_TIMEOUT", 0.2)
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{occupied.getsockname()[1]}"
        with runner.child(
            [sys.executable, "-c", "import time; time.sleep(60)"]
        ) as child:
            with pytest.raises(RuntimeError, match="readiness timed out"):
                runner.wait_ready(child, url)


def test_interruption_stops_the_owned_server(dist: Path, tmp_path: Path) -> None:
    output = tmp_path / "interrupted"
    script = "\n".join(
        [
            "import signal, time",
            "from pathlib import Path",
            "from scripts.browser_checks import built_server, interrupted",
            "signal.signal(signal.SIGTERM, interrupted)",
            f"with built_server(Path({str(dist)!r}), 0, Path({str(output)!r})):",
            f"    Path({str(output / 'ready')!r}).touch()",
            "    time.sleep(60)",
        ]
    )
    # Fixed Python and synthetic paths, no shell or external input.
    with runner.child(
        [sys.executable, "-c", script], env=runner.server_environment()
    ) as child:
        deadline = time.monotonic() + 30
        while not (output / "ready").exists():
            assert child.poll() is None
            assert time.monotonic() < deadline
            time.sleep(0.1)
        child.send_signal(signal.SIGTERM)
        assert child.wait(timeout=10) != 0
    metadata = json.loads((output / "server.json").read_text())
    assert_port_closed(metadata["url"])
    with pytest.raises(ProcessLookupError):
        os.kill(metadata["pid"], 0)


def test_command_timeout_stops_its_child() -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        runner.run([sys.executable, "-c", "import time; time.sleep(60)"], timeout=1)
