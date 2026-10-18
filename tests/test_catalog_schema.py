"""Catalog schema constraints and safe lookup upgrades, without CSV loading."""

import psycopg
import pytest
from app.settings import Settings
from psycopg import sql

from scripts.database import migrate

pytestmark = pytest.mark.integration


def test_source_measurements_and_active_views(database: Settings) -> None:
    # These rows exercise DDL and views only; no source-file parsing is involved.
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        sources = owner.execute(
            "INSERT INTO public.source_snapshot (source_name, source_url, file_sha256) "
            "VALUES ('first', 'https://example.test/first', repeat('a', 64)), "
            "('second', 'https://example.test/second', repeat('b', 64)) "
            "RETURNING source_snapshot_id"
        ).fetchall()
        first, second = (row[0] for row in sources)
        tag = owner.execute(
            "INSERT INTO public.tag (name) VALUES ('Strategy') RETURNING tag_id"
        ).fetchone()
        assert tag is not None and isinstance(tag[0], int)
        for source, votes, positive in ((first, 12, 9), (second, 20, 8)):
            owner.execute(
                "INSERT INTO public.game_tag VALUES (100, %s, %s, %s)",
                (votes, tag[0], source),
            )
            owner.execute(
                "INSERT INTO public.review (appid, source_snapshot_id, "
                "positive_review_count, negative_review_count, num_reviews_total) "
                "VALUES (100, %s, %s, %s, 55)",
                (source, positive, 10 - positive),
            )
        owner.execute(
            "UPDATE public.game SET catalog_source_snapshot_id = %s", (second,)
        )
        owner.execute(
            "INSERT INTO public.active_catalog (source_snapshot_id) VALUES (%s)",
            (second,),
        )
        assert owner.execute("SELECT count(*) FROM public.review").fetchone() == (2,)
        assert owner.execute(
            "SELECT count_pair_total, num_reviews_total, positive_percentage "
            "FROM public.active_review"
        ).fetchone() == (10, 55, 80)
        assert owner.execute(
            "SELECT source_tag_votes FROM public.active_game_tag"
        ).fetchone() == (20,)
        assert owner.execute("SELECT appid FROM public.active_game").fetchone() == (
            100,
        )
        for table in ("game", "source_snapshot"):
            with pytest.raises(psycopg.errors.ForeignKeyViolation), owner.transaction():
                owner.execute(
                    sql.SQL("DELETE FROM public.{}").format(sql.Identifier(table))
                )
    with psycopg.connect(**database.connection_options()) as reader:
        assert reader.execute(
            "SELECT positive_percentage FROM public.active_review"
        ).fetchone() == (80,)
        for table in ("import_attempt", "import_staging", "alembic_version"):
            with (
                pytest.raises(psycopg.errors.InsufficientPrivilege),
                reader.transaction(),
            ):
                reader.execute(
                    sql.SQL("SELECT * FROM public.{}").format(sql.Identifier(table))
                )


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


def test_lookup_upgrade_preserves_associations_and_blocks_unprovenanced_tags(
    empty_database: Settings,
) -> None:
    migrate(empty_database, "0003_application_schema")
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        owner.execute("INSERT INTO public.game(appid,title) VALUES (100,'Keep')")
        owner.execute("INSERT INTO public.developer(name) VALUES ('Studio')")
        owner.execute("INSERT INTO public.game_developer VALUES (100,'Studio')")
        owner.execute("INSERT INTO public.tag(name) VALUES ('Strategy')")
        owner.execute("INSERT INTO public.game_tag VALUES (100,'Strategy',12)")
    with pytest.raises(Exception, match="Legacy tag associations"):
        migrate(empty_database)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert owner.execute("SELECT name FROM public.tag").fetchone() == ("Strategy",)
        # Explicitly archive/remove the unprovenanced test association before retry.
        owner.execute("DELETE FROM public.game_tag")
    migrate(empty_database)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert owner.execute(
            "SELECT name FROM public.game_developer JOIN public.developer USING(developer_id)"
        ).fetchone() == ("Studio",)
        owner.execute("DELETE FROM public.developer")
        assert owner.execute(
            "SELECT count(*) FROM public.game_developer"
        ).fetchone() == (0,)
