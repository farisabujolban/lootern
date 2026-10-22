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
    *,
    timeout: float | None = None,
) -> AsyncIterator[psycopg.AsyncConnection[dict[str, Any]]]:
    try:
        async with await psycopg.AsyncConnection.connect(
            **settings.connection_options(), autocommit=True, row_factory=dict_row
        ) as connection:
            async with connection.transaction():
                await connection.execute("SET TRANSACTION READ ONLY")
                # Exact public overloads can beat builtin resolution during planning,
                # including in metadata SQL and the access gate itself.
                await connection.execute("SET LOCAL search_path = pg_catalog")
                await connection.execute("SET LOCAL standard_conforming_strings = on")
                await connection.execute("SET LOCAL timezone = 'UTC'")
                await connection.execute("SET LOCAL datestyle = 'ISO, YMD'")
                milliseconds = max(
                    1,
                    int(
                        (
                            timeout
                            if timeout is not None
                            else settings.statement_timeout_seconds
                        )
                        * 1000
                    ),
                )
                await connection.execute(
                    "SELECT pg_catalog.set_config('statement_timeout', %s, true)",
                    (str(milliseconds),),
                )
                await connection.execute("SET LOCAL lock_timeout = '1s'")
                yield connection
    except psycopg.errors.QueryCanceled as exc:
        raise AppError("database_timeout", "Database query timed out.", 504) from exc
    except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
        raise AppError("database_unavailable", "The database is unavailable.") from exc
    except psycopg.Error as exc:
        raise AppError(
            "query_error", "The database rejected the query.", 422, False
        ) from exc
    except OSError as exc:
        raise AppError("database_unavailable", "The database is unavailable.") from exc
