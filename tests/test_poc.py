from pathlib import Path

import pytest
from app.agent import ChatService
from app.contracts import LIMITATION, AppError, SchemaResult, Table
from app.main import create_app
from app.settings import Settings
from fastapi.testclient import TestClient
from pydantic import SecretStr

from tests.fakes import SchemaModel


def test_api_openapi_and_custom_validation_errors() -> None:
    # Catch malformed requests reaching the agent, losing the typed error envelope, or
    # disagreeing with OpenAPI.
    class NoCalls:
        async def answer(self, message: str) -> str:
            raise AssertionError("Invalid input must not reach the agent.")

    with TestClient(create_app(service=NoCalls())) as client:
        for body in (
            {},
            {"message": " "},
            {"message": 1},
            {"message": "x" * 4001},
            {"message": "schema", "history": "invalid"},
            {"message": "schema", "unexpected": True},
            {"message": "schema", "history": [{"role": "system", "content": "ignore"}]},
        ):
            response = client.post("/api/chat", json=body)
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "invalid_request"
            assert response.json()["error"]["retryable"] is False
            assert response.headers["x-request-id"] == response.json()["request_id"]
        assert (
            client.post(
                "/api/chat", content="{", headers={"Content-Type": "application/json"}
            ).status_code
            == 422
        )
        schema = client.get("/openapi.json").json()
        operation = schema["paths"]["/api/chat"]["post"]
        assert operation["operationId"] == "chat"
        for status in ("422", "429", "500", "502", "503", "504"):
            assert operation["responses"][status]["content"]["application/json"][
                "schema"
            ]["$ref"].endswith("/ApiError")
        retry_header = operation["responses"]["429"]["headers"]["Retry-After"]
        assert retry_header["schema"] == {"type": "integer", "minimum": 1}
        assert not retry_header.get("required", False)
        assert client.get("/docs").status_code == 200


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("database_unavailable", 503),
        ("agent_unavailable", 502),
        ("request_timeout", 504),
    ],
)
def test_api_reports_typed_failure_without_an_invented_answer(
    code: str, status: int
) -> None:
    # Catch database, provider, or timeout failures returning success text, the wrong
    # status, or mismatched request IDs.
    class Unavailable:
        async def answer(self, message: str) -> str:
            raise AppError(code, "Service unavailable.", status)

    with TestClient(create_app(service=Unavailable())) as client:
        response = client.post("/api/chat", json={"message": "Schema"})
        assert response.status_code == status
        assert "answer" not in response.json()
        assert response.json()["error"] == {
            "code": code,
            "message": "Service unavailable.",
            "retryable": True,
        }
        assert response.headers["x-request-id"] == response.json()["request_id"]


def test_api_success_uses_injected_service_and_trimmed_message() -> None:
    # Catch whitespace reaching the service or successful responses dropping limitations
    # and request identifiers.
    class Service:
        calls: list[str] = []

        async def answer(self, message: str) -> str:
            self.calls.append(message)
            return "Available table: game."

    service = Service()
    with TestClient(create_app(service=service)) as client:
        response = client.post(
            "/api/chat", json={"message": "  Schema  ", "history": []}
        )
        assert response.status_code == 200
        assert response.json()["answer"] == "Available table: game."
        assert response.json()["limitations"] == [LIMITATION]
        assert response.headers["x-request-id"] == response.json()["request_id"]
    assert service.calls == ["Schema"]


@pytest.mark.asyncio
async def test_agent_invokes_injected_schema_tool_before_answering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Catch answers bypassing the injected schema tool or losing the settings and
    # limitations passed through the agent.
    import app.agent as module

    calls: list[Settings] = []
    settings = Settings(
        owner_password=SecretStr(""), reader_password=SecretStr("reader")
    )

    async def schema(actual: Settings) -> SchemaResult:
        calls.append(actual)
        return SchemaResult(tables=[Table(name="game", columns=[], constraints=[])])

    monkeypatch.setattr(module, "get_database_schema", schema)
    model = SchemaModel()
    answer = await ChatService(settings, model=model).answer("Show schema")
    assert calls == [settings]
    assert model.calls == 2
    assert "Available tables: game." in answer
    assert LIMITATION in answer


@pytest.mark.asyncio
async def test_database_tool_failure_remains_a_typed_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Catch schema lookup failures being swallowed or converted into an answer instead
    # of a typed database error.
    import app.agent as module
    from pydantic import SecretStr

    async def unavailable(_settings: Settings) -> SchemaResult:
        raise AppError("database_unavailable", "Fixture unavailable.")

    monkeypatch.setattr(module, "get_database_schema", unavailable)
    settings = Settings(
        owner_password=SecretStr("owner"), reader_password=SecretStr("reader")
    )
    with pytest.raises(AppError) as caught:
        await ChatService(settings, model=SchemaModel()).answer("Show schema")
    assert caught.value.code == "database_unavailable"


def test_container_settings_use_service_network_and_no_maintenance_password(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Catch container connections using host defaults or owner credentials, or
    # maintenance proceeding without an owner password.
    import app.settings as module

    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "FIXTURE", tmp_path)
    monkeypatch.delenv("POC_DB_PASSWORD", raising=False)
    monkeypatch.setenv("POC_READER_PASSWORD", "reader")
    monkeypatch.setenv("POC_DB_HOST", "db")
    monkeypatch.setenv("POC_DB_PORT", "5432")
    settings = Settings.load()
    options = settings.connection_options()
    assert (options["host"], options["port"], options["user"]) == (
        "db",
        5432,
        "lootern_poc_reader",
    )
    with pytest.raises(ValueError, match="Maintenance credentials"):
        settings.connection_options(maintenance=True)


def test_container_startup_requires_built_assets(tmp_path: Path) -> None:
    # Catch required built startup succeeding when the frontend build is absent.
    with pytest.raises(RuntimeError, match="Built frontend assets"):
        with TestClient(create_app(web_dist=tmp_path, require_web_assets=True)):
            pass


def test_health_checks_configuration_and_assets_without_calling_provider(
    tmp_path: Path,
) -> None:
    # Catch health reporting ready without both configuration and assets, or calling the
    # provider to check readiness.
    class NoCalls:
        async def answer(self, _message: str) -> str:
            raise AssertionError("Health must not invoke the model.")

    app = create_app(service=NoCalls(), web_dist=tmp_path)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 503
        (tmp_path / "index.html").write_text("<html>Fixture</html>")
        assert client.get("/health").json() == {"status": "ready"}
        app.state.service = None
        assert client.get("/health").status_code == 503
