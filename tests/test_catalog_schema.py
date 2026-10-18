"""Check the agreed ER relations and measurement constraints."""

import psycopg
import pytest
from app.settings import Settings
from app.tools import get_database_schema

from scripts.database import migrate

pytestmark = pytest.mark.integration


def test_categories_support_multiple_games_and_reader_filtering(
    database: Settings,
) -> None:
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute(
            "INSERT INTO public.game (appid, title) VALUES (101, 'Other Game')"
        )
        owner.execute(
            "INSERT INTO public.category VALUES ('Single-player'), ('Multi-player')"
        )
        owner.execute(
            "INSERT INTO public.game_category VALUES "
            "(100, 'Single-player'), (100, 'Multi-player'), (101, 'Single-player')"
        )
        for statement in (
            "INSERT INTO public.category VALUES ('')",
            "INSERT INTO public.category VALUES (' Single-player ')",
            "INSERT INTO public.category VALUES ('Single-player')",
            "INSERT INTO public.game_category VALUES (100, 'Single-player')",
            "INSERT INTO public.game_category VALUES (999, 'Single-player')",
            "INSERT INTO public.game_category VALUES (100, 'Missing')",
        ):
            with pytest.raises(psycopg.IntegrityError), owner.transaction():
                owner.execute(statement)
    with psycopg.connect(**database.connection_options()) as reader:
        assert reader.execute(
            "SELECT g.appid FROM public.game g JOIN public.game_category gc USING (appid) "
            "WHERE gc.category_name = %s ORDER BY g.appid",
            ("Single-player",),
        ).fetchall() == [(100,), (101,)]
        assert reader.execute(
            "SELECT category_name FROM public.game_category WHERE appid = %s ORDER BY category_name",
            (100,),
        ).fetchall() == [("Multi-player",), ("Single-player",)]
        with pytest.raises(psycopg.errors.InsufficientPrivilege), reader.transaction():
            reader.execute("INSERT INTO public.category VALUES ('Forbidden')")


@pytest.mark.asyncio
async def test_schema_matches_agreed_er_diagram(empty_database: Settings) -> None:
    migrate(empty_database)
    metadata = await get_database_schema(empty_database)
    expected = {
        "game": "appid title release_date windows mac linux price required_age short_description",
        "category": "name",
        "genre": "name genre_id",
        "tag": "name tag_id",
        "developer": "name developer_id",
        "publisher": "name publisher_id",
        "game_genre": "appid genre_id",
        "game_category": "appid category_name",
        "game_tag": "appid tag_id",
        "game_developer": "appid developer_id",
        "game_publisher": "appid publisher_id",
        "review": "appid positive_review_count negative_review_count total_review_count num_reviews_total pct_pos_total",
        "source_snapshot": "source_snapshot_id source_name source_url dataset_version file_sha256 downloaded_at imported_at observed_at",
        "game_snapshot_metrics": "appid source_snapshot_id average_playtime_minutes median_playtime_minutes owners_lower owners_upper average_playtime_quality median_playtime_quality",
        "monthly_player_stats": "appid month avg_concurrent_players peak_concurrent_players source_snapshot_id",
    }
    assert {table.name for table in metadata.tables} == set(expected)
    for table in metadata.tables:
        assert {column.name for column in table.columns} == set(
            expected[table.name].split()
        )
        if table.name == "category":
            primary_key = "PRIMARY KEY (name)"
        elif table.name in {"genre", "tag", "developer", "publisher"}:
            primary_key = f"PRIMARY KEY ({table.name}_id)"
        elif table.name in {"game", "review"}:
            primary_key = "PRIMARY KEY (appid)"
        elif table.name == "game_category":
            primary_key = "PRIMARY KEY (appid, category_name)"
        elif table.name == "source_snapshot":
            primary_key = "PRIMARY KEY (source_snapshot_id)"
        elif table.name == "monthly_player_stats":
            primary_key = "PRIMARY KEY (appid, month)"
        elif table.name == "game_snapshot_metrics":
            primary_key = "PRIMARY KEY (appid, source_snapshot_id)"
        else:
            primary_key = (
                f"PRIMARY KEY (appid, {table.name.removeprefix('game_')}_id)"
            )
        assert [
            key.definition for key in table.constraints if key.kind == "primary_key"
        ] == [primary_key]
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert (
            owner.execute(
                "SELECT nspname FROM pg_namespace WHERE nspname NOT LIKE 'pg_%' "
                "AND nspname NOT IN ('public', 'information_schema')"
            ).fetchall()
            == []
        )
        # Check the entire schema, including relations hidden from the reader.
        assert {
            row[0]
            for row in owner.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
            ).fetchall()
        } == set(expected)


def test_monthly_measurements_allow_independently_missing_values(
    database: Settings,
) -> None:
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        source = owner.execute(
            "INSERT INTO public.source_snapshot (source_name, source_url, file_sha256) "
            "VALUES ('monthly', 'https://example.test/monthly', repeat('c', 64)) "
            "RETURNING source_snapshot_id"
        ).fetchone()
        assert source is not None
        owner.execute(
            "INSERT INTO public.monthly_player_stats VALUES "
            "(100, '2021-09-01', NULL, 20, %s), "
            "(100, '2021-10-01', 10.5, NULL, %s)",
            (source[0], source[0]),
        )
        assert owner.execute(
            "SELECT avg_concurrent_players IS NULL, peak_concurrent_players IS NULL "
            "FROM public.monthly_player_stats ORDER BY month"
        ).fetchall() == [(True, False), (False, True)]
