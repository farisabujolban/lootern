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
from app.schema import APPLICATION_TABLES
from app.settings import ROOT, Settings
from app.tools import get_database_schema
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from sqlalchemy.exc import ProgrammingError

from scripts.database import check, migrate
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
async def test_fresh_migration_has_no_synthetic_data_and_repeat_preserves_rows(
    empty_database: Settings,
) -> None:
    migrate(empty_database)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert owner.execute("SELECT count(*) FROM public.game").fetchone() == (0,)
        owner.execute(
            "INSERT INTO public.game (appid, title) VALUES (1, 'Actual Game')"
        )
    migrate(empty_database)
    metadata = await get_database_schema(empty_database)
    assert [table.name for table in metadata.tables] == list(APPLICATION_TABLES)
    assert metadata.limitations == [LIMITATION]
    assert "alembic_version" not in [table.name for table in metadata.tables]
    assert any(
        key.kind == "foreign_key"
        for table in metadata.tables
        for key in table.constraints
    )
    async with read_session(empty_database) as connection:
        cursor = await connection.execute("SELECT appid, title FROM public.game")
        assert await cursor.fetchall() == [{"appid": 1, "title": "Actual Game"}]
    await check(empty_database)


def test_legacy_upgrade_preserves_rows_and_removes_only_exact_fixture(
    empty_database: Settings,
) -> None:
    migrate(empty_database, "0002_defer_dlc")
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        # Reproduce the version-table location used by the original migration environment.
        owner.execute("ALTER TABLE public.alembic_version SET SCHEMA poc")
        owner.execute(
            "INSERT INTO poc.game VALUES (1, 'Fixture Game'), (999, 'Keep Me')"
        )
    migrate(empty_database)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert owner.execute("SELECT appid, title FROM public.game").fetchall() == [
            (999, "Keep Me")
        ]
        assert owner.execute(
            "SELECT to_regclass('poc.game'), to_regclass('poc.alembic_version')"
        ).fetchone() == (None, None)


def test_legacy_upgrade_keeps_a_nonfixture_row_with_id_one(
    empty_database: Settings,
) -> None:
    migrate(empty_database, "0001_initial")
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        owner.execute("INSERT INTO poc.game VALUES (1, 'Real Title')")
    migrate(empty_database)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert owner.execute("SELECT appid, title FROM public.game").fetchall() == [
            (1, "Real Title")
        ]


def test_failed_migration_rolls_back_ddl_and_revision(
    database: Settings, tmp_path: Path
) -> None:
    migrate(database)
    shutil.copytree(ROOT / "migrations", tmp_path / "migrations")
    (tmp_path / "migrations" / "versions" / "0004_failure.py").write_text(
        'from alembic import op\nrevision="0004_failure"\n'
        'down_revision="0003_application_schema"\n'
        "def upgrade():\n"
        '    op.execute("CREATE TABLE public.must_rollback (id INT)")\n'
        '    op.execute("SELECT missing_column FROM public.game")\n'
        'def downgrade():\n    raise RuntimeError("unsupported")\n'
    )
    config = Config()
    config.set_main_option("script_location", str(tmp_path / "migrations"))
    config.attributes["settings"] = database
    with pytest.raises(ProgrammingError):
        command.upgrade(config, "head")
    with psycopg.connect(**database.connection_options(maintenance=True)) as connection:
        table = connection.execute(
            "SELECT to_regclass('public.must_rollback')"
        ).fetchone()
        assert table is not None and table[0] is None
        revision = connection.execute(
            "SELECT version_num FROM public.alembic_version"
        ).fetchone()
        assert revision is not None and revision[0] == "0003_application_schema"


@pytest.mark.asyncio
async def test_reader_cannot_write_and_recovers_after_an_error(
    database: Settings,
) -> None:
    with psycopg.connect(**database.connection_options()) as connection:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("DELETE FROM public.game")
    with pytest.raises(AppError):
        async with read_session(database) as connection:
            await connection.execute("SELECT missing_column FROM public.game")
    assert "game" in [
        table.name for table in (await get_database_schema(database)).tables
    ]


@pytest.mark.asyncio
async def test_agent_calls_only_schema_once_then_answers(database: Settings) -> None:
    model = SchemaModel()
    service = ChatService(database, model=model)
    answer = await service.answer("What tables exist?")
    assert "monthly_player_stats" in answer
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


def test_schema_rejects_invalid_catalog_and_metrics_values(database: Settings) -> None:
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        source = owner.execute(
            "INSERT INTO public.source_snapshot (source_name, source_url, file_sha256) "
            "VALUES (%s, %s, %s) RETURNING source_snapshot_id",
            ("test-source", "https://example.test/catalog", "a" * 64),
        ).fetchone()
        assert source is not None
        source_id = source[0]
        invalid = [
            ("INSERT INTO public.game (appid, title) VALUES (0, 'Invalid')", ()),
            ("INSERT INTO public.game (appid, title) VALUES (101, ' ')", ()),
            ("INSERT INTO public.genre VALUES ('')", ()),
            ("INSERT INTO public.game_genre VALUES (999, 'Missing')", ()),
            ("INSERT INTO public.review VALUES (100, %s, -1, 0)", (source_id,)),
            (
                "INSERT INTO public.monthly_player_stats VALUES (100, '2025-01-02', 1, 2, %s)",
                (source_id,),
            ),
            (
                "INSERT INTO public.monthly_player_stats VALUES (100, '2025-01-01', 3, 2, %s)",
                (source_id,),
            ),
            (
                "INSERT INTO public.game_snapshot_metrics (appid, source_snapshot_id, owners_lower, average_playtime_quality, median_playtime_quality) VALUES (100, %s, 0, 'missing_source_value', 'missing_source_value')",
                (source_id,),
            ),
            (
                "INSERT INTO public.game_snapshot_metrics (appid, source_snapshot_id) VALUES (100, %s)",
                (source_id,),
            ),
        ]
        for statement, parameters in invalid:
            with pytest.raises(psycopg.IntegrityError), owner.transaction():
                owner.execute(statement, parameters)
        # Verified zero differs from unknown, and missing monthly values remain NULL.
        owner.execute(
            "INSERT INTO public.game_snapshot_metrics "
            "(appid, source_snapshot_id, average_playtime_minutes, median_playtime_quality) "
            "VALUES (100, %s, 0, 'unverified_definition')",
            (source_id,),
        )
        owner.execute(
            "INSERT INTO public.monthly_player_stats VALUES (100, '2025-01-01', NULL, NULL, %s)",
            (source_id,),
        )
        owner.execute(
            "INSERT INTO public.review (appid, source_snapshot_id, positive_review_count, negative_review_count) VALUES (100, %s, 0, 0)",
            (source_id,),
        )
        assert owner.execute(
            "SELECT total_review_count FROM public.review"
        ).fetchone() == (0,)


def test_seed_loading_is_explicit_repeatable_and_transactional(
    database: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scripts.database as maintenance

    monkeypatch.setattr(maintenance, "ROOT", tmp_path)
    (tmp_path / "sql").mkdir()
    path = tmp_path / "sql" / "seed.sql"
    path.write_text("-- No actual seed has been supplied.\n")
    with pytest.raises(ValueError, match="placeholder"):
        maintenance.seed(database)
    path.write_text(
        "INSERT INTO public.game (appid, title) VALUES (101, 'Seed Test') ON CONFLICT DO NOTHING;"
    )
    maintenance.seed(database)
    maintenance.seed(database)
    path.write_text(
        "INSERT INTO public.game (appid, title) VALUES (102, 'Rollback Test'); INSERT INTO public.game (appid, title) VALUES (0, 'Invalid');"
    )
    with pytest.raises(psycopg.IntegrityError):
        maintenance.seed(database)
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT appid FROM public.game ORDER BY appid"
        ).fetchall() == [(100,), (101,)]


def test_failed_upgrade_preserves_legacy_data_and_version_location(
    empty_database: Settings,
) -> None:
    migrate(empty_database, "0002_defer_dlc")
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        owner.execute("ALTER TABLE public.alembic_version SET SCHEMA poc")
        owner.execute("INSERT INTO poc.game VALUES (1, 'Fixture Game')")
        owner.execute("CREATE TABLE public.genre (unrelated TEXT)")
    with pytest.raises(ProgrammingError):
        migrate(empty_database)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert owner.execute("SELECT * FROM poc.game").fetchall() == [
            (1, "Fixture Game")
        ]
        assert owner.execute(
            "SELECT version_num FROM poc.alembic_version"
        ).fetchone() == ("0002_defer_dlc",)
        assert owner.execute(
            "SELECT to_regclass('public.alembic_version')"
        ).fetchone() == (None,)


@pytest.mark.asyncio
async def test_schema_lookup_excludes_unrelated_tables(database: Settings) -> None:
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("CREATE TABLE public.private_notes (note TEXT)")
        owner.execute("GRANT SELECT ON public.private_notes TO lootern_reader")
    schema = await get_database_schema(database)
    assert [table.name for table in schema.tables] == list(APPLICATION_TABLES)


def test_existing_reader_setup_does_not_change_credentials(database: Settings) -> None:
    from scripts.database import provision_reader

    provision_reader(database)
    provision_reader(database)
    with psycopg.connect(**database.connection_options()) as reader:
        assert reader.execute(
            "SELECT title FROM public.game WHERE appid = 100"
        ).fetchone() == ("Test Game",)


@pytest.mark.asyncio
async def test_readiness_rejects_unexpected_reader_write_grants(
    database: Settings,
) -> None:
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("GRANT INSERT ON public.game TO lootern_reader")
    with pytest.raises(RuntimeError, match="write access"):
        await check(database)
