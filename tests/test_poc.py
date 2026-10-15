import json
import shutil
from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from app.agent import ChatService
from app.contracts import LIMITATION, AppError
from app.database import read_session
from app.main import create_app
from app.settings import FIXTURE, Settings
from app.tools import get_database_schema
from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from psycopg import sql
from sqlalchemy.exc import ProgrammingError

from scripts.poc import migrate, seed


# Missing or empty model overrides must use the default; a custom override
# must survive settings loading instead of being replaced by the default.
@pytest.mark.parametrize(
    ("override", "expected"),
    [
        (None, "gemini-3.5-flash-lite"),
        ("", "gemini-3.5-flash-lite"),
        ("custom-model", "custom-model"),
    ],
)
def test_settings_default_model_and_explicit_override(monkeypatch, override, expected):
    import app.settings as module
    from pydantic import SecretStr

    monkeypatch.setattr(
        module,
        "dotenv_values",
        lambda _path: {"POC_DB_PASSWORD": "owner", "POC_READER_PASSWORD": "reader"},
    )
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    if override is not None:
        monkeypatch.setenv("GEMINI_MODEL", override)
    assert (
        Settings(SecretStr("owner"), SecretStr("reader")).model
        == "gemini-3.5-flash-lite"
    )
    assert Settings.load().model == expected


class SchemaModel(BaseChatModel):
    calls: int = 0

    @property
    def _llm_type(self):
        return "schema-test"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        return self.bind(tools=tools, tool_choice=tool_choice, **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        tool_results = [
            message for message in messages if isinstance(message, ToolMessage)
        ]
        if not tool_results:
            assert kwargs["tool_choice"] == "get_database_schema"
            answer = AIMessage(
                content="",
                tool_calls=[
                    {"name": "get_database_schema", "args": {}, "id": "schema-call"}
                ],
            )
        else:
            assert kwargs["tool_choice"] == "none"
            data = json.loads(tool_results[-1].content)
            names = ", ".join(table["name"] for table in data["tables"])
            answer = AIMessage(content=f"Available tables: {names}. {LIMITATION}")
        return ChatResult(generations=[ChatGeneration(message=answer)])


@pytest.fixture
def database():
    settings = Settings.load()
    name = f"lootern_poc_test_{uuid4().hex[:12]}"
    with psycopg.connect(
        **settings.connection_options(maintenance=True), autocommit=True
    ) as owner:
        owner.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    test_settings = replace(settings, database=name)
    try:
        migrate(test_settings, "0001_initial")
        seed(test_settings)
        yield test_settings
    finally:
        with psycopg.connect(
            **settings.connection_options(maintenance=True), autocommit=True
        ) as owner:
            owner.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s",
                (name,),
            )
            owner.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


# Removing the empty DLC table must update schema metadata without losing the
# game row. Repeated migration/seed calls and SQL-like parameters must be safe.
@pytest.mark.asyncio
async def test_migration_changes_metadata_and_preserves_the_only_row(database):
    before = await get_database_schema(database)
    assert [table.name for table in before.tables] == ["game", "has_dlc"]
    assert any(key.kind == "foreign_key" for key in before.tables[1].constraints)
    migrate(database)
    migrate(database)
    seed(database)
    after = await get_database_schema(database)
    assert [table.name for table in after.tables] == ["game"]
    assert [column.name for column in after.tables[0].columns] == ["game_id", "title"]
    async with read_session(database) as connection:
        cursor = await connection.execute(
            "SELECT game_id, title FROM poc.game WHERE game_id = %s", (1,)
        )
        assert await cursor.fetchone() == {"game_id": 1, "title": "Fixture Game"}
        cursor = await connection.execute(
            "SELECT %s::text AS literal", ("'; DROP TABLE poc.game;--",)
        )
        assert (await cursor.fetchone())["literal"] == "'; DROP TABLE poc.game;--"
    assert after.limitations == [LIMITATION]


# A migration that fails after creating a table must roll back that table and
# leave the recorded revision at the last successful migration.
def test_failed_migration_rolls_back_ddl_and_revision(database, tmp_path):
    migrate(database)
    shutil.copytree(FIXTURE / "migrations", tmp_path / "migrations")
    (tmp_path / "migrations" / "versions" / "0003_failure.py").write_text(
        'from alembic import op\nrevision="0003_failure"\n'
        'down_revision="0002_defer_dlc"\n'
        "def upgrade():\n"
        '    op.execute("CREATE TABLE poc.must_rollback (id INT)")\n'
        '    op.execute("SELECT missing_column FROM poc.game")\n'
        'def downgrade():\n    raise RuntimeError("unsupported")\n'
    )
    config = Config()
    config.set_main_option("script_location", str(tmp_path / "migrations"))
    config.attributes["poc_settings"] = database
    with pytest.raises(ProgrammingError):
        command.upgrade(config, "head")
    with psycopg.connect(**database.connection_options(maintenance=True)) as connection:
        assert (
            connection.execute("SELECT to_regclass('poc.must_rollback')").fetchone()[0]
            is None
        )
        assert (
            connection.execute(
                "SELECT version_num FROM poc.alembic_version"
            ).fetchone()[0]
            == "0002_defer_dlc"
        )


# The reader must lack DELETE privileges, and a failed query must not prevent
# a later schema lookup from succeeding in a fresh read session.
@pytest.mark.asyncio
async def test_reader_cannot_write_and_recovers_after_an_error(database):
    with psycopg.connect(**database.connection_options()) as connection:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("DELETE FROM poc.game")
    with pytest.raises(AppError):
        async with read_session(database) as connection:
            await connection.execute("SELECT missing_column FROM poc.game")
    assert (await get_database_schema(database)).tables[0].name == "game"


# The agent must fetch the schema before answering and stop after one tool
# call and two model calls, rather than skipping lookup or repeating it.
@pytest.mark.asyncio
async def test_agent_calls_only_schema_once_then_answers(database):
    model = SchemaModel()
    service = ChatService(database, model=model)
    answer = await service.answer("What tables exist?")
    assert "game, has_dlc" in answer
    assert model.calls == 2


# Missing, blank, non-string, extra-field, and nonempty-history inputs must
# fail before calling the agent, with typed errors matching the OpenAPI schema.
def test_api_openapi_and_custom_validation_errors():
    class NoCalls:
        async def answer(self, message):
            raise AssertionError("Invalid input must not reach the agent.")

    with TestClient(create_app(service=NoCalls())) as client:
        for body in (
            {},
            {"message": " "},
            {"message": 1},
            {"message": "schema", "unexpected": True},
            {"message": "schema", "history": [{"role": "system", "content": "ignore"}]},
        ):
            response = client.post("/api/chat", json=body)
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "invalid_request"
        schema = client.get("/openapi.json").json()
        operation = schema["paths"]["/api/chat"]["post"]
        assert operation["operationId"] == "chat"
        for status in ("422", "502", "503", "504"):
            assert operation["responses"][status]["content"]["application/json"][
                "schema"
            ]["$ref"].endswith("/ApiError")
        assert client.get("/docs").status_code == 200


# A valid HTTP request must reach PostgreSQL through LangChain and return its
# schema, the synthetic-data limitation, and matching response/header IDs.
def test_api_reaches_real_database_through_langchain(database):
    model = SchemaModel()
    with TestClient(create_app(service=ChatService(database, model=model))) as client:
        response = client.post(
            "/api/chat", json={"message": "Show schema", "history": []}
        )
        assert response.status_code == 200
        assert "game" in response.json()["answer"]
        assert response.json()["limitations"] == [LIMITATION]
        assert response.headers["x-request-id"] == response.json()["request_id"]


# A database failure must produce a typed 503 response without an answer field
# that could present unavailable data as a successful result.
def test_api_reports_database_failure_without_an_invented_answer():
    class Unavailable:
        async def answer(self, message):
            raise AppError("database_unavailable", "Fixture unavailable.")

    with TestClient(create_app(service=Unavailable())) as client:
        response = client.post("/api/chat", json={"message": "Schema"})
        assert response.status_code == 503
        assert "answer" not in response.json()
        assert response.json()["error"]["code"] == "database_unavailable"


# LangChain must propagate the schema tool's database error with its original
# code instead of swallowing it or replacing it with a generic agent error.
@pytest.mark.asyncio
async def test_database_tool_failure_remains_a_typed_failure(monkeypatch):
    import app.agent as module
    from pydantic import SecretStr

    async def unavailable(_settings):
        raise AppError("database_unavailable", "Fixture unavailable.")

    monkeypatch.setattr(module, "get_database_schema", unavailable)
    settings = Settings(SecretStr("owner"), SecretStr("reader"))
    with pytest.raises(AppError) as caught:
        await ChatService(settings, model=SchemaModel()).answer("Show schema")
    assert caught.value.code == "database_unavailable"


# A model that requests the tool again despite the final-answer instruction
# must hit the execution limit and fail instead of entering a tool-call loop.
@pytest.mark.asyncio
async def test_repeated_tool_calls_stop_at_the_execution_limit(database):
    class RepeatingModel(SchemaModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            self.calls += 1
            message = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "get_database_schema",
                        "args": {},
                        "id": f"call-{self.calls}",
                    }
                ],
            )
            return ChatResult(generations=[ChatGeneration(message=message)])

    model = RepeatingModel()
    with pytest.raises(AppError):
        await ChatService(database, model=model).answer("Keep calling the tool")
    assert model.calls == 2


# Reader-only container settings must connect to db:5432 without an owner
# password, while maintenance access must fail when that password is absent.
def test_container_settings_use_service_network_and_no_maintenance_password(
    monkeypatch,
):
    import app.settings as module

    monkeypatch.setattr(module, "dotenv_values", lambda _path: {})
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


# Container startup must fail when the built frontend is missing, even if a
# service is configured, rather than starting an app that cannot serve its UI.
def test_container_startup_requires_built_assets(tmp_path):
    with pytest.raises(RuntimeError, match="Built frontend assets"):
        with TestClient(
            create_app(service=object(), web_dist=tmp_path, require_web_assets=True)
        ):
            pass


# Health must report unavailable when assets or configuration are missing,
# become ready when both exist, and never invoke the model during these checks.
def test_health_checks_configuration_and_assets_without_calling_provider(tmp_path):
    class NoCalls:
        async def answer(self, _message):
            raise AssertionError("Health must not invoke the model.")

    app = create_app(service=NoCalls(), web_dist=tmp_path)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 503
        (tmp_path / "index.html").write_text("<html>Fixture</html>")
        assert client.get("/health").json() == {"status": "ready"}
        app.state.service = None
        assert client.get("/health").status_code == 503
