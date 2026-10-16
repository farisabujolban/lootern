from collections.abc import Iterator
from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from app.settings import Settings
from psycopg import sql

from scripts.poc import migrate, seed


@pytest.fixture
def database() -> Iterator[Settings]:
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
