from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row

from .contracts import AppError
from .settings import Settings


@asynccontextmanager
async def read_session(
    settings: Settings,
) -> AsyncIterator[psycopg.AsyncConnection[dict[str, Any]]]:
    try:
        async with await psycopg.AsyncConnection.connect(
            **settings.connection_options(), autocommit=True, row_factory=dict_row
        ) as connection:
            async with connection.transaction():
                await connection.execute("SET TRANSACTION READ ONLY")
                await connection.execute("SET LOCAL statement_timeout = '5s'")
                await connection.execute("SET LOCAL lock_timeout = '1s'")
                yield connection
    except psycopg.errors.QueryCanceled as exc:
        raise AppError("database_timeout", "Database query timed out.", 504) from exc
    except psycopg.Error as exc:
        raise AppError(
            "database_unavailable", "The fixture database is unavailable."
        ) from exc
