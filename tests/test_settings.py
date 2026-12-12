"""Configuration behavior shared by host development and the built application."""

import importlib
from pathlib import Path

import pytest
from app.contracts import AppError
from app.factory import create_app
from app.settings import DEFAULT_MODEL, Settings
from fastapi.testclient import TestClient
from pydantic import SecretStr

ENVIRONMENT_NAMES = (
    "POSTGRES_PASSWORD",
    "LOOTERN_READER_PASSWORD",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "LOOTERN_READER_USER",
    "LOOTERN_CLARIFICATION_ENABLED",
)


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    import app.settings as module

    for name in ENVIRONMENT_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    return tmp_path


def test_file_and_process_precedence(
    monkeypatch: pytest.MonkeyPatch, isolated_settings: Path
) -> None:
    root = isolated_settings
    (root / ".env").write_text(
        "LOOTERN_READER_PASSWORD=root-reader\nPOSTGRES_PASSWORD=root-owner\n"
        "POSTGRES_HOST=root-host\nPOSTGRES_PORT=5444\nPOSTGRES_DB=catalog\n"
    )
    settings = Settings.load()
    assert settings.reader_password.get_secret_value() == "root-reader"
    assert settings.owner_password.get_secret_value() == "root-owner"
    assert settings.database == "catalog"
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "process-reader")
    monkeypatch.setenv("POSTGRES_PORT", "5446")
    settings = Settings.load()
    assert settings.reader_password.get_secret_value() == "process-reader"
    assert settings.port == 5446
    monkeypatch.delenv("LOOTERN_READER_PASSWORD")
    assert Settings.load().reader_password.get_secret_value() == "root-reader"


@pytest.mark.parametrize("google", [None, "", "google-key"])
@pytest.mark.parametrize("gemini", [None, "", "gemini-key"])
def test_provider_key_fallback(
    monkeypatch: pytest.MonkeyPatch, google: str | None, gemini: str | None
) -> None:
    # Catch missing or empty Google keys blocking Gemini fallback, or Gemini overriding
    # a nonempty Google key.
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "reader")
    if google is not None:
        monkeypatch.setenv("GOOGLE_API_KEY", google)
    if gemini is not None:
        monkeypatch.setenv("GEMINI_API_KEY", gemini)
    assert Settings.load().api_key.get_secret_value() == (google or gemini or "")


def test_key_choice_follows_source_merging(
    monkeypatch: pytest.MonkeyPatch, isolated_settings: Path
) -> None:
    (isolated_settings / ".env").write_text(
        "LOOTERN_READER_PASSWORD=reader\nGOOGLE_API_KEY=root-google\n"
    )
    monkeypatch.setenv("GEMINI_API_KEY", "process-gemini")
    assert Settings.load().api_key.get_secret_value() == "root-google"
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    assert Settings.load().api_key.get_secret_value() == "process-gemini"
    monkeypatch.delenv("GOOGLE_API_KEY")
    (isolated_settings / ".env").write_text(
        "LOOTERN_READER_PASSWORD=reader\nGOOGLE_API_KEY\n"
    )
    assert Settings.load().api_key.get_secret_value() == "process-gemini"


def test_constructor_uses_default_model() -> None:
    # Catch direct construction using a different fallback than DEFAULT_MODEL.
    settings = Settings(
        owner_password=SecretStr("owner"), reader_password=SecretStr("reader")
    )
    assert settings.model == DEFAULT_MODEL


def test_clarification_rollout_is_enabled_only_for_supported_web_deployment() -> None:
    root = Path(__file__).resolve().parents[1]
    assert not Settings(reader_password=SecretStr("reader")).clarification_enabled
    assert (
        "\n# LOOTERN_CLARIFICATION_ENABLED=false" in (root / ".env.example").read_text()
    )
    assert (
        "LOOTERN_CLARIFICATION_ENABLED: ${LOOTERN_CLARIFICATION_ENABLED:-true}"
        in (root / "compose.yaml").read_text()
    )


@pytest.mark.parametrize("value", ["true", "1", "yes", "false", "0", "no"])
def test_clarification_rollout_uses_boolean_settings_conventions(
    monkeypatch: pytest.MonkeyPatch, isolated_settings: Path, value: str
) -> None:
    (isolated_settings / ".env").write_text(
        "LOOTERN_READER_PASSWORD=reader\nLOOTERN_CLARIFICATION_ENABLED=true\n"
    )
    assert Settings.load().clarification_enabled
    monkeypatch.setenv("LOOTERN_CLARIFICATION_ENABLED", value)
    assert Settings.load().clarification_enabled == (value in {"true", "1", "yes"})
    assert not Settings(clarification_enabled=False).clarification_enabled


@pytest.mark.parametrize("value", ["", "enabled", "invalid-secret"])
def test_invalid_clarification_rollout_values_fail_without_exposing_input(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "reader")
    monkeypatch.setenv("LOOTERN_CLARIFICATION_ENABLED", value)
    with pytest.raises(ValueError, match="LOOTERN_CLARIFICATION_ENABLED") as caught:
        Settings.load()
    assert "invalid-secret" not in str(caught.value)


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        (None, DEFAULT_MODEL),
        ("", DEFAULT_MODEL),
        ("custom-model", "custom-model"),
    ],
)
def test_defaults_and_model_override(
    monkeypatch: pytest.MonkeyPatch, model: str | None, expected: str
) -> None:
    # Catch unset or empty overrides bypassing DEFAULT_MODEL, or an explicit model
    # override being ignored.
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "reader")
    if model is not None:
        monkeypatch.setenv("GEMINI_MODEL", model)
    settings = Settings.load()
    assert settings.model == expected
    assert (settings.host, settings.port, settings.database) == (
        "127.0.0.1",
        5433,
        "steam",
    )


@pytest.mark.parametrize("reader", [None, ""])
def test_reader_is_required_even_with_owner_credentials(
    monkeypatch: pytest.MonkeyPatch, reader: str | None
) -> None:
    # Catch owner or provider credentials masking a missing reader password, or leaking
    # in the resulting error.
    monkeypatch.setenv("POSTGRES_PASSWORD", "owner-secret")
    monkeypatch.setenv("GOOGLE_API_KEY", "provider-secret")
    if reader is not None:
        monkeypatch.setenv("LOOTERN_READER_PASSWORD", reader)
    with pytest.raises(ValueError, match="LOOTERN_READER_PASSWORD") as caught:
        Settings.load()
    assert "owner-secret" not in str(caught.value)
    assert "provider-secret" not in repr(caught.value)


@pytest.mark.parametrize("port", ["0", "65536", "-1", "no-port", "1.5", ""])
def test_invalid_ports(monkeypatch: pytest.MonkeyPatch, port: str) -> None:
    # Catch zero, negative, oversized, nonnumeric, fractional, or empty ports being
    # accepted.
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "reader")
    monkeypatch.setenv("POSTGRES_PORT", port)
    with pytest.raises(ValueError):
        Settings.load()


@pytest.mark.parametrize("port", ["1", "65535"])
def test_valid_port_bounds(monkeypatch: pytest.MonkeyPatch, port: str) -> None:
    # Catch off-by-one validation that rejects either valid endpoint of the port range.
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "reader")
    monkeypatch.setenv("POSTGRES_PORT", port)
    assert Settings.load().port == int(port)


def test_empty_process_values_override_files(
    monkeypatch: pytest.MonkeyPatch, isolated_settings: Path
) -> None:
    # Catch empty process values restoring stale file values instead of using defaults
    # or rejecting missing credentials.
    (isolated_settings / ".env").write_text(
        "LOOTERN_READER_PASSWORD=file-reader\nPOSTGRES_HOST=file-host\nGEMINI_MODEL=file-model\n"
    )
    monkeypatch.setenv("POSTGRES_HOST", "")
    monkeypatch.setenv("GEMINI_MODEL", "")
    settings = Settings.load()
    assert settings.host == "127.0.0.1"
    assert settings.model == DEFAULT_MODEL
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "")
    with pytest.raises(ValueError, match="LOOTERN_READER_PASSWORD"):
        Settings.load()


@pytest.mark.parametrize("line", ["POSTGRES_PORT", "POSTGRES_PORT="])
def test_valueless_port_does_not_fall_back(isolated_settings: Path, line: str) -> None:
    (isolated_settings / ".env").write_text(
        "LOOTERN_READER_PASSWORD=reader\n" + line + "\n"
    )
    with pytest.raises(ValueError):
        Settings.load()


def test_app_and_maintenance_credentials_stay_separate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Catch reader connections using owner credentials, maintenance succeeding without
    # an owner, or representations leaking secrets.
    reader = "reader-secret"
    owner = "owner-secret"
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", reader)
    settings = Settings.load()
    options = settings.connection_options()
    assert options["user"] == "lootern_reader"
    assert options["password"] == reader
    with pytest.raises(ValueError, match="Maintenance credentials"):
        settings.connection_options(maintenance=True)
    monkeypatch.setenv("POSTGRES_PASSWORD", owner)
    monkeypatch.setenv("GOOGLE_API_KEY", "provider-secret")
    settings = Settings.load()
    assert settings.connection_options(maintenance=True)["user"] == "steamdev"
    assert settings.connection_options(maintenance=True)["password"] == owner
    for secret in ("owner-secret", "reader-secret", "provider-secret"):
        assert secret not in repr(settings)
        assert secret not in str(settings)


@pytest.mark.parametrize("database", ["steam", "catalog", "custom_database"])
def test_database_name_and_roles_are_configurable(database: str) -> None:
    settings = Settings(
        owner_password=SecretStr("owner"),
        reader_password=SecretStr("reader"),
        database=database,
        owner_user="custom_owner",
        reader_user="custom_reader",
    )
    assert settings.connection_options()["dbname"] == database
    assert settings.connection_options()["user"] == "custom_reader"
    assert settings.connection_options(maintenance=True)["user"] == "custom_owner"


@pytest.mark.parametrize(
    "entry_point,docs_status", [("app.main", 404), ("app.dev", 200)]
)
def test_entry_points_without_credentials(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    entry_point: str,
    docs_status: int,
) -> None:
    monkeypatch.delenv("LOOTERN_REQUIRE_WEB_BUILD", raising=False)
    module = importlib.reload(importlib.import_module(entry_point))
    with TestClient(module.app) as client:
        for path in ("/docs", "/redoc", "/docs/oauth2-redirect", "/openapi.json"):
            assert client.get(path).status_code == docs_status
        assert client.get("/health").status_code == 503
        response = client.post("/api/chat", json={"message": "Schema"})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "configuration_unavailable"
    assert "configuration_unavailable" in caplog.text


def test_built_startup_ignores_invalid_public_url_when_voice_is_disabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "index.html").write_text("<html>Fixture</html>")
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "reader-secret")
    monkeypatch.setenv("GOOGLE_API_KEY", "provider-secret")
    monkeypatch.setenv("LOOTERN_VOICE_ENABLED", "false")
    monkeypatch.setenv("LOOTERN_VOICE_PUBLIC_URL", "http://livekit.example")

    with TestClient(create_app(web_dist=tmp_path, require_web_assets=True)) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ready"}


def test_built_startup_requires_reader(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Catch built startup accepting provider credentials and assets without the required
    # reader password.
    (tmp_path / "index.html").write_text("<html>Fixture</html>")
    monkeypatch.setenv("GOOGLE_API_KEY", "provider-secret")
    with pytest.raises(ValueError, match="LOOTERN_READER_PASSWORD"):
        with TestClient(create_app(web_dist=tmp_path, require_web_assets=True)):
            pass


def test_built_startup_requires_provider(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Catch built startup accepting reader credentials and assets without a provider
    # key.
    (tmp_path / "index.html").write_text("<html>Fixture</html>")
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "reader-secret")
    with pytest.raises(AppError, match="Add GOOGLE_API_KEY"):
        with TestClient(create_app(web_dist=tmp_path, require_web_assets=True)):
            pass


@pytest.mark.parametrize("port", ["credential-shaped-invalid-port", "0", "65536"])
def test_validation_errors_hide_all_input_values(
    monkeypatch: pytest.MonkeyPatch, port: str
) -> None:
    # Catch invalid port errors exposing the raw port input or credentials through error
    # text or repr.
    monkeypatch.setenv("POSTGRES_PORT", port)
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "reader-error-sentinel")
    monkeypatch.setenv("POSTGRES_PASSWORD", "owner-error-sentinel")
    monkeypatch.setenv("GOOGLE_API_KEY", "provider-error-sentinel")
    with pytest.raises(ValueError, match="POSTGRES_PORT") as caught:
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
    monkeypatch.setenv("LOOTERN_READER_PASSWORD", "reader")
    monkeypatch.setenv("model", "unexpected-model")
    monkeypatch.setenv("database", "wrong-database")
    (isolated_settings / ".env").write_text("port=9876\nPOSTGRES_DB=catalog\n")
    settings = Settings.load()
    assert settings.model == DEFAULT_MODEL
    assert settings.database == "catalog"
    assert settings.port == 5433


def test_dotenv_paths_are_independent_of_working_directory(
    monkeypatch: pytest.MonkeyPatch, isolated_settings: Path, tmp_path: Path
) -> None:
    # Catch settings loading the launch directory's dotenv file instead of the explicit
    # repository paths.
    (isolated_settings / ".env").write_text("LOOTERN_READER_PASSWORD=reader\n")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / ".env").write_text("LOOTERN_READER_PASSWORD=wrong-reader\n")
    monkeypatch.chdir(elsewhere)
    assert Settings.load().reader_password.get_secret_value() == "reader"
