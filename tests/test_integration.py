import shutil
from pathlib import Path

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
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from sqlalchemy.exc import ProgrammingError

from scripts.poc import migrate, seed
from tests.fakes import SchemaModel

pytestmark = pytest.mark.integration


def test_test_roles_have_only_expected_maintenance_and_reader_privileges(
    database: Settings,
) -> None:
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname = current_user"
        ).fetchone() == (False, True, False, False, False)
    with psycopg.connect(**database.connection_options()) as reader:
        assert reader.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname = current_user"
        ).fetchone() == (False, False, False, False, False)
        memberships = reader.execute(
            "SELECT count(*) FROM pg_auth_members WHERE member = "
            "(SELECT oid FROM pg_roles WHERE rolname = current_user)"
        ).fetchone()
        assert memberships is not None and memberships[0] == 0


@pytest.mark.asyncio
async def test_migration_changes_metadata_and_preserves_the_only_row(
    database: Settings,
) -> None:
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
        row = await cursor.fetchone()
        assert row is not None and row["literal"] == "'; DROP TABLE poc.game;--"
    assert after.limitations == [LIMITATION]


def test_failed_migration_rolls_back_ddl_and_revision(
    database: Settings, tmp_path: Path
) -> None:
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
        table = connection.execute("SELECT to_regclass('poc.must_rollback')").fetchone()
        assert table is not None and table[0] is None
        revision = connection.execute(
            "SELECT version_num FROM poc.alembic_version"
        ).fetchone()
        assert revision is not None and revision[0] == "0002_defer_dlc"


@pytest.mark.asyncio
async def test_reader_cannot_write_and_recovers_after_an_error(
    database: Settings,
) -> None:
    with psycopg.connect(**database.connection_options()) as connection:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("DELETE FROM poc.game")
    with pytest.raises(AppError):
        async with read_session(database) as connection:
            await connection.execute("SELECT missing_column FROM poc.game")
    assert (await get_database_schema(database)).tables[0].name == "game"


@pytest.mark.asyncio
async def test_agent_calls_only_schema_once_then_answers(database: Settings) -> None:
    model = SchemaModel()
    service = ChatService(database, model=model)
    answer = await service.answer("What tables exist?")
    assert "game, has_dlc" in answer
    assert model.calls == 2


def test_api_reaches_real_database_through_langchain(database: Settings) -> None:
    model = SchemaModel()
    with TestClient(create_app(service=ChatService(database, model=model))) as client:
        response = client.post(
            "/api/chat", json={"message": "Show schema", "history": []}
        )
        assert response.status_code == 200
        assert "game" in response.json()["answer"]
        assert response.json()["limitations"] == [LIMITATION]
        assert response.headers["x-request-id"] == response.json()["request_id"]


@pytest.mark.asyncio
async def test_repeated_tool_calls_stop_at_the_execution_limit(
    database: Settings,
) -> None:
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
