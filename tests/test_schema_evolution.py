"""Successor migrations preserve existing catalog records and relationships."""

import psycopg
import pytest
from app.settings import Settings
from psycopg import sql

from scripts.database import migrate

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("table", ["developer", "publisher", "genre", "tag"])
def test_lookup_ids_preserve_existing_associations(
    empty_database: Settings, table: str
) -> None:
    migrate(empty_database, "0002_discovery_fields")
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        owner.execute(
            "INSERT INTO public.game (appid, title) VALUES (1, 'One'), (2, 'Two')"
        )
        owner.execute(
            sql.SQL("INSERT INTO public.{} (name) VALUES ('Shared'), ('Other')").format(
                sql.Identifier(table)
            )
        )
        owner.execute(
            sql.SQL(
                "INSERT INTO public.{} (appid, {}) VALUES (1, 'Shared'), (2, 'Shared'), (1, 'Other')"
            ).format(sql.Identifier(f"game_{table}"), sql.Identifier(f"{table}_name"))
        )
    migrate(empty_database)
    query = sql.SQL(
        "SELECT a.appid, l.name, l.{} FROM public.{} a JOIN public.{} l USING ({}) ORDER BY a.appid, l.name"
    ).format(
        sql.Identifier(f"{table}_id"),
        sql.Identifier(f"game_{table}"),
        sql.Identifier(table),
        sql.Identifier(f"{table}_id"),
    )
    with psycopg.connect(**empty_database.connection_options()) as reader:
        before = reader.execute(query).fetchall()
    assert [(row[0], row[1]) for row in before] == [
        (1, "Other"),
        (1, "Shared"),
        (2, "Shared"),
    ]
    migrate(empty_database)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert owner.execute(query).fetchall() == before
        with pytest.raises(psycopg.errors.UniqueViolation), owner.transaction():
            owner.execute(
                sql.SQL("INSERT INTO public.{} (name) VALUES ('Shared')").format(
                    sql.Identifier(table)
                )
            )
        with pytest.raises(psycopg.errors.ForeignKeyViolation), owner.transaction():
            owner.execute(
                sql.SQL("INSERT INTO public.{} (appid, {}) VALUES (1, -1)").format(
                    sql.Identifier(f"game_{table}"), sql.Identifier(f"{table}_id")
                )
            )
        owner.execute(
            sql.SQL(
                "UPDATE public.{} SET name = 'Renamed' WHERE name = 'Shared'"
            ).format(sql.Identifier(table))
        )
        new_id = owner.execute(
            sql.SQL("INSERT INTO public.{} (name) VALUES ('New') RETURNING {}").format(
                sql.Identifier(table), sql.Identifier(f"{table}_id")
            )
        ).fetchone()
        assert new_id is not None and new_id[0] > max(row[2] for row in before)
        assert [row[:2] for row in owner.execute(query).fetchall()] == [
            (1, "Other"),
            (1, "Renamed"),
            (2, "Renamed"),
        ]


def test_exported_review_fields_preserve_existing_counts(
    empty_database: Settings,
) -> None:
    migrate(empty_database, "0003_lookup_ids")
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        owner.execute("INSERT INTO public.game (appid, title) VALUES (1, 'Existing')")
        owner.execute(
            "INSERT INTO public.review (appid, positive_review_count, negative_review_count) VALUES (1, 7, 3)"
        )
    migrate(empty_database)
    query = "SELECT positive_review_count, negative_review_count, total_review_count, num_reviews_total, pct_pos_total FROM public.review WHERE appid = 1"
    with psycopg.connect(**empty_database.connection_options()) as reader:
        assert reader.execute(query).fetchone() == (7, 3, 10, None, None)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        # Exported measurement families may disagree with the count pair.
        owner.execute(
            "UPDATE public.review SET num_reviews_total = 200, pct_pos_total = 65 WHERE appid = 1"
        )
        for column, value in (
            ("num_reviews_total", -1),
            ("pct_pos_total", -1),
            ("pct_pos_total", 101),
        ):
            with pytest.raises(psycopg.errors.CheckViolation), owner.transaction():
                owner.execute(
                    sql.SQL("UPDATE public.review SET {} = %s WHERE appid = 1").format(
                        sql.Identifier(column)
                    ),
                    (value,),
                )
    migrate(empty_database)
    with psycopg.connect(**empty_database.connection_options()) as reader:
        assert reader.execute(query).fetchone() == (7, 3, 10, 200, 65)
        with pytest.raises(psycopg.errors.InsufficientPrivilege), reader.transaction():
            reader.execute(
                "UPDATE public.review SET num_reviews_total = 0 WHERE appid = 1"
            )
