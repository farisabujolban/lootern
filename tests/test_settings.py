"""Configuration behavior shared by host development and the built application."""

import importlib
from pathlib import Path

import pytest
from app.contracts import AppError
from app.main import create_app
from app.settings import Settings
from fastapi.testclient import TestClient
from pydantic import SecretStr

ENVIRONMENT_NAMES = (
    "POC_DB_PASSWORD",
    "POC_READER_PASSWORD",
    "POC_DB_HOST",
    "POC_DB_PORT",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
)


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    import app.settings as module

    for name in ENVIRONMENT_NAMES:
        monkeypatch.delenv(name, raising=False)
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "FIXTURE", fixture)
    return tmp_path


def test_file_and_process_precedence(
    monkeypatch: pytest.MonkeyPatch, isolated_settings: Path
) -> None:
    # Catch root or fixture values overriding newer sources, and verify fallback when a
    # source disappears.
    root = isolated_settings
    (root / ".env").write_text(
        "POC_READER_PASSWORD=root-reader\nPOC_DB_PASSWORD=root-owner\n"
        "POC_DB_HOST=root-host\nPOC_DB_PORT=5444\nGEMINI_MODEL=root-model\n"
        "POSTGRES_PASSWORD=unrelated-root-setting\n"
    )
    (root / "fixture" / ".env").write_text(
        "POC_READER_PASSWORD=fixture-reader\nPOC_DB_PASSWORD=fixture-owner\n"
        "POC_DB_HOST=fixture-host\nPOC_DB_PORT=5445\nGEMINI_MODEL=fixture-model\n"
    )
    fixture_settings = Settings.load()
    assert fixture_settings.reader_password.get_secret_value() == "fixture-reader"
    assert fixture_settings.owner_password.get_secret_value() == "fixture-owner"
    assert (fixture_settings.host, fixture_settings.port, fixture_settings.model) == (
        "fixture-host",
        5445,
        "fixture-model",
    )
    for name, value in {
        "POC_READER_PASSWORD": "process-reader",
        "POC_DB_PASSWORD": "process-owner",
        "POC_DB_HOST": "process-host",
        "POC_DB_PORT": "5446",
        "GEMINI_MODEL": "process-model",
    }.items():
        monkeypatch.setenv(name, value)
    settings = Settings.load()
    assert settings.reader_password.get_secret_value() == "process-reader"
    assert settings.owner_password.get_secret_value() == "process-owner"
    assert (settings.host, settings.port, settings.model) == (
        "process-host",
        5446,
        "process-model",
    )
    monkeypatch.delenv("POC_READER_PASSWORD")
    (root / "fixture" / ".env").unlink()
    assert Settings.load().reader_password.get_secret_value() == "root-reader"


@pytest.mark.parametrize("google", [None, "", "google-key"])
@pytest.mark.parametrize("gemini", [None, "", "gemini-key"])
def test_provider_key_fallback(
    monkeypatch: pytest.MonkeyPatch, google: str | None, gemini: str | None
) -> None:
    # Catch missing or empty Google keys blocking Gemini fallback, or Gemini overriding
    # a nonempty Google key.
    monkeypatch.setenv("POC_READER_PASSWORD", "reader")
    if google is not None:
        monkeypatch.setenv("GOOGLE_API_KEY", google)
    if gemini is not None:
        monkeypatch.setenv("GEMINI_API_KEY", gemini)
    assert Settings.load().api_key.get_secret_value() == (google or gemini or "")


def test_key_choice_follows_source_merging(
    monkeypatch: pytest.MonkeyPatch, isolated_settings: Path
) -> None:
    # Catch process Gemini keys outranking dotenv Google keys before sources merge,
    # including empty and bare overrides.
    (isolated_settings / ".env").write_text(
        "POC_READER_PASSWORD=reader\nGOOGLE_API_KEY=root-google\n"
    )
    (isolated_settings / "fixture" / ".env").write_text(
        "GEMINI_API_KEY=fixture-gemini\n"
    )
    monkeypatch.setenv("GEMINI_API_KEY", "process-gemini")
    assert Settings.load().api_key.get_secret_value() == "root-google"
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    assert Settings.load().api_key.get_secret_value() == "process-gemini"
    monkeypatch.delenv("GOOGLE_API_KEY")
    (isolated_settings / "fixture" / ".env").write_text("GOOGLE_API_KEY\n")
    assert Settings.load().api_key.get_secret_value() == "process-gemini"


def test_constructor_uses_documented_default_model() -> None:
    # Catch direct construction silently changing the documented default model.
    settings = Settings(
        owner_password=SecretStr("owner"), reader_password=SecretStr("reader")
    )
    assert settings.model == "gemini-3.5-flash-lite"


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        (None, "gemini-3.5-flash-lite"),
        ("", "gemini-3.5-flash-lite"),
        ("custom-model", "custom-model"),
    ],
)
def test_defaults_and_model_override(
    monkeypatch: pytest.MonkeyPatch, model: str | None, expected: str
) -> None:
    # Catch the documented default changing for unset or empty overrides, or an
    # explicit model override being ignored.
    monkeypatch.setenv("POC_READER_PASSWORD", "reader")
    if model is not None:
        monkeypatch.setenv("GEMINI_MODEL", model)
    settings = Settings.load()
    assert settings.model == expected
    assert (settings.host, settings.port, settings.database) == (
        "127.0.0.1",
        5443,
        "lootern_poc",
    )


@pytest.mark.parametrize("reader", [None, ""])
def test_reader_is_required_even_with_owner_credentials(
    monkeypatch: pytest.MonkeyPatch, reader: str | None
) -> None:
    # Catch owner or provider credentials masking a missing reader password, or leaking
    # in the resulting error.
    monkeypatch.setenv("POC_DB_PASSWORD", "owner-secret")
    monkeypatch.setenv("GOOGLE_API_KEY", "provider-secret")
    if reader is not None:
        monkeypatch.setenv("POC_READER_PASSWORD", reader)
    with pytest.raises(ValueError, match="POC_READER_PASSWORD") as caught:
        Settings.load()
    assert "owner-secret" not in str(caught.value)
    assert "provider-secret" not in repr(caught.value)


@pytest.mark.parametrize("port", ["0", "65536", "-1", "no-port", "1.5", ""])
def test_invalid_ports(monkeypatch: pytest.MonkeyPatch, port: str) -> None:
    # Catch zero, negative, oversized, nonnumeric, fractional, or empty ports being
    # accepted.
    monkeypatch.setenv("POC_READER_PASSWORD", "reader")
    monkeypatch.setenv("POC_DB_PORT", port)
    with pytest.raises(ValueError):
        Settings.load()


@pytest.mark.parametrize("port", ["1", "65535"])
def test_valid_port_bounds(monkeypatch: pytest.MonkeyPatch, port: str) -> None:
    # Catch off-by-one validation that rejects either valid endpoint of the port range.
    monkeypatch.setenv("POC_READER_PASSWORD", "reader")
    monkeypatch.setenv("POC_DB_PORT", port)
    assert Settings.load().port == int(port)


def test_empty_process_values_override_files(
    monkeypatch: pytest.MonkeyPatch, isolated_settings: Path
) -> None:
    # Catch empty process values restoring stale file values instead of using defaults
    # or rejecting missing credentials.
    (isolated_settings / ".env").write_text(
        "POC_READER_PASSWORD=file-reader\nPOC_DB_HOST=file-host\nGEMINI_MODEL=file-model\n"
    )
    monkeypatch.setenv("POC_DB_HOST", "")
    monkeypatch.setenv("GEMINI_MODEL", "")
    settings = Settings.load()
    assert settings.host == "127.0.0.1"
    assert settings.model == "gemini-3.5-flash-lite"
    monkeypatch.setenv("POC_READER_PASSWORD", "")
    with pytest.raises(ValueError, match="POC_READER_PASSWORD"):
        Settings.load()


@pytest.mark.parametrize("line", ["POC_DB_PORT", "POC_DB_PORT="])
def test_valueless_port_does_not_fall_back(isolated_settings: Path, line: str) -> None:
    # Catch bare or empty fixture ports silently restoring a lower-priority port or the
    # default.
    (isolated_settings / ".env").write_text(
        "POC_READER_PASSWORD=reader\nPOC_DB_PORT=5444\n"
    )
    (isolated_settings / "fixture" / ".env").write_text(line + "\n")
    with pytest.raises(ValueError):
        Settings.load()


def test_app_and_maintenance_credentials_stay_separate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Catch reader connections using owner credentials, maintenance succeeding without
    # an owner, or representations leaking secrets.
    reader = "reader-secret"
    owner = "owner-secret"
    monkeypatch.setenv("POC_READER_PASSWORD", reader)
    settings = Settings.load()
    options = settings.connection_options()
    assert options["user"] == "lootern_poc_reader"
    assert options["password"] == reader
    with pytest.raises(ValueError, match="Maintenance credentials"):
        settings.connection_options(maintenance=True)
    monkeypatch.setenv("POC_DB_PASSWORD", owner)
    monkeypatch.setenv("GOOGLE_API_KEY", "provider-secret")
    settings = Settings.load()
    assert settings.connection_options(maintenance=True)["user"] == "lootern_poc_owner"
    assert settings.connection_options(maintenance=True)["password"] == owner
    for secret in ("owner-secret", "reader-secret", "provider-secret"):
        assert secret not in repr(settings)
        assert secret not in str(settings)


@pytest.mark.parametrize("database", ["steam", "postgres", "lootern_other"])
def test_database_safety_boundary(database: str) -> None:
    # Catch application or maintenance connections escaping the allowed proof-of-concept
    # database names.
    settings = Settings(
        owner_password=SecretStr("owner"),
        reader_password=SecretStr("reader"),
        database=database,
    )
    for maintenance in (False, True):
        with pytest.raises(ValueError, match="outside the proof of concept"):
            settings.connection_options(maintenance=maintenance)


def test_import_and_development_startup_without_credentials(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Catch missing credentials breaking imports or API docs, or making unconfigured
    # chat and health appear ready.
    import app.main as module

    importlib.reload(module)
    with TestClient(module.create_app()) as client:
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/health").status_code == 503
        response = client.post("/api/chat", json={"message": "Schema"})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "configuration_unavailable"
    assert "configuration_unavailable" in caplog.text


def test_built_startup_requires_reader(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Catch built startup accepting provider credentials and assets without the required
    # reader password.
    (tmp_path / "index.html").write_text("<html>Fixture</html>")
    monkeypatch.setenv("GOOGLE_API_KEY", "provider-secret")
    with pytest.raises(ValueError, match="POC_READER_PASSWORD"):
        with TestClient(create_app(web_dist=tmp_path, require_web_assets=True)):
            pass


def test_built_startup_requires_provider(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Catch built startup accepting reader credentials and assets without a provider
    # key.
    (tmp_path / "index.html").write_text("<html>Fixture</html>")
    monkeypatch.setenv("POC_READER_PASSWORD", "reader-secret")
    with pytest.raises(AppError, match="Add GOOGLE_API_KEY"):
        with TestClient(create_app(web_dist=tmp_path, require_web_assets=True)):
            pass


@pytest.mark.parametrize("port", ["credential-shaped-invalid-port", "0", "65536"])
def test_validation_errors_hide_all_input_values(
    monkeypatch: pytest.MonkeyPatch, port: str
) -> None:
    # Catch invalid port errors exposing the raw port input or credentials through error
    # text or repr.
    monkeypatch.setenv("POC_DB_PORT", port)
    monkeypatch.setenv("POC_READER_PASSWORD", "reader-error-sentinel")
    monkeypatch.setenv("POC_DB_PASSWORD", "owner-error-sentinel")
    monkeypatch.setenv("GOOGLE_API_KEY", "provider-error-sentinel")
    with pytest.raises(ValueError, match="POC_DB_PORT") as caught:
        Settings.load()
    for text in (str(caught.value), repr(caught.value)):
        for secret in (
            "credential-shaped-invalid-port",
            "reader-error-sentinel",
            "owner-error-sentinel",
            "provider-error-sentinel",
        ):
            assert secret not in text


def test_unrelated_and_lowercase_environment_names_are_ignored(
    monkeypatch: pytest.MonkeyPatch, isolated_settings: Path
) -> None:
    # Catch Compose variables or lowercase Python field names unexpectedly changing
    # application settings.
    monkeypatch.setenv("POC_READER_PASSWORD", "reader")
    monkeypatch.setenv("model", "unexpected-model")
    monkeypatch.setenv("database", "steam")
    (isolated_settings / ".env").write_text("port=9876\nPOSTGRES_DB=steam\n")
    settings = Settings.load()
    assert settings.model == "gemini-3.5-flash-lite"
    assert settings.database == "lootern_poc"
    assert settings.port == 5443


def test_dotenv_paths_are_independent_of_working_directory(
    monkeypatch: pytest.MonkeyPatch, isolated_settings: Path, tmp_path: Path
) -> None:
    # Catch settings loading the launch directory's dotenv file instead of the explicit
    # repository paths.
    (isolated_settings / ".env").write_text("POC_READER_PASSWORD=reader\n")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / ".env").write_text("POC_READER_PASSWORD=wrong-reader\n")
    monkeypatch.chdir(elsewhere)
    assert Settings.load().reader_password.get_secret_value() == "reader"
