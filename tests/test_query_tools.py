"""Tool acceptance against synthetic data in isolated PostgreSQL 17 databases."""

import asyncio
import json
from typing import Any

import psycopg
import pytest
from app.contracts import AppError
from app.database import read_session
from app.query_tools import dispatch as raw_dispatch
from app.query_tools import retrieve, search_statement
from app.settings import Settings
from app.tool_contracts import SearchInput
from app.tool_limits import ToolBudget
from psycopg import sql

from scripts.database import check

pytestmark = pytest.mark.integration


@pytest.fixture
def catalog(database: Settings) -> Settings:
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute(
            "INSERT INTO public.game (appid,title,release_date,windows,mac,linux,price) VALUES (1,'Alpha', '2025-01-01',true,false,NULL,12.30), (2,'Alpha','2025-02-01',false,true,false,NULL), (3,'100%_Wow!',NULL,NULL,NULL,true,0)"
        )
        for family in ("genre", "tag", "developer", "publisher"):
            for identifier in (1, 2):
                owner.execute(
                    sql.SQL(
                        "INSERT INTO public.{} ({}_id, name) VALUES (%s, %s)"
                    ).format(sql.Identifier(family), sql.SQL(family)),
                    (identifier, f"{family}-{identifier}"),
                )
                owner.execute(
                    sql.SQL(
                        "INSERT INTO public.{} (appid, {}_id) VALUES (1, %s)"
                    ).format(sql.Identifier(f"game_{family}"), sql.SQL(family)),
                    (identifier,),
                )
        owner.execute("INSERT INTO public.category VALUES ('Single-player')")
        owner.execute("INSERT INTO public.game_category VALUES (1,'Single-player')")
    return database


async def dispatch(name: str, arguments: object, budget: ToolBudget) -> dict[str, Any]:
    if name == "execute_sql":
        # Byte-boundary tests limit the SQL envelope separately from the complete schema.
        settings = budget.settings
        budget.settings = settings.model_copy(update={"tool_max_bytes": 65536})
        try:
            schema = await raw_dispatch("get_database_schema", {}, budget)
        finally:
            budget.settings = settings
        if not schema["ok"]:
            return schema
    return await raw_dispatch(name, arguments, budget)


async def search(settings: Settings, **arguments: Any) -> dict[str, Any]:
    return await dispatch("search_games", arguments, ToolBudget(settings))


async def execute(settings: Settings, query: str) -> dict[str, Any]:
    return await dispatch("execute_sql", {"query": query}, ToolBudget(settings))


async def test_search_literals_injection_nulls_and_ties(catalog: Settings) -> None:
    result = await search(catalog, keywords="  alpha ")
    assert result["ok"] and [r["appid"] for r in result["data"]["games"]] == [1, 2]
    assert (
        result["metadata"]["returned_rows"] == 2 and not result["metadata"]["truncated"]
    )
    for keyword in ("%", "_", "!"):
        result = await search(catalog, keywords=keyword)
        assert [r["appid"] for r in result["data"]["games"]] == [3]
    result = await search(catalog, keywords="' OR TRUE; DELETE FROM public.game --")
    assert result["data"]["games"] == []
    assert (
        result["metadata"]["returned_rows"] == 0 and not result["metadata"]["truncated"]
    )
    result = await search(catalog, filters={"windows": False})
    assert [r["appid"] for r in result["data"]["games"]] == [2]
    result = await search(
        catalog, filters={"released_from": "2025-01-01", "released_to": "2025-01-01"}
    )
    assert [r["appid"] for r in result["data"]["games"]] == [1]
    result = await search(
        catalog, filters={"sort_by": "release_date", "sort_direction": "desc"}
    )
    assert [r["appid"] for r in result["data"]["games"]] == [2, 1, 3, 100]


@pytest.mark.parametrize(
    "family",
    [
        "genre_ids",
        "tag_ids",
        "developer_ids",
        "publisher_ids",
        "category_names",
        "appids",
    ],
)
async def test_search_or_within_family_deduplicates_and_unknown_ids(
    catalog: Settings, family: str
) -> None:
    values = ["Single-player", "absent"] if family == "category_names" else [1, 2, 999]
    result = await search(catalog, filters={family: values})
    expected = [1, 2] if family == "appids" else [1]
    assert [r["appid"] for r in result["data"]["games"]] == expected
    result = await search(
        catalog, filters={family: ["absent"] if family == "category_names" else [999]}
    )
    assert result["data"]["games"] == []


async def test_search_and_between_families(catalog: Settings) -> None:
    result = await search(
        catalog,
        keywords="Alpha",
        filters={
            "genre_ids": [1],
            "tag_ids": [2],
            "windows": True,
            "category_names": ["Single-player"],
        },
    )
    assert [r["appid"] for r in result["data"]["games"]] == [1]
    result = await search(catalog, filters={"genre_ids": [1], "windows": False})
    assert result["data"]["games"] == []


async def test_sql_joins_ctes_aggregation_duplicate_labels_and_exact_values(
    catalog: Settings,
) -> None:
    result = await execute(
        catalog,
        "WITH a AS (SELECT g.appid, g.title, count(t.tag_id) AS n FROM public.game g LEFT JOIN public.game_tag t ON t.appid=g.appid GROUP BY g.appid, g.title) SELECT title, n FROM a ORDER BY appid",
    )
    assert result["ok"], result
    assert result["data"]["rows"] == [
        ["Alpha", 2],
        ["Alpha", 0],
        ["100%_Wow!", 0],
        ["Test Game", 0],
    ]
    result = await execute(
        catalog,
        "SELECT price AS x, release_date AS x, windows, linux FROM public.game WHERE appid=1",
    )
    assert [col["name"] for col in result["data"]["columns"]] == [
        "x",
        "x",
        "windows",
        "linux",
    ]
    assert result["data"]["rows"] == [["12.30", "2025-01-01", True, None]]
    assert [c["data_type"] for c in result["data"]["columns"]] == [
        "numeric",
        "date",
        "bool",
        "bool",
    ]
    result = await execute(
        catalog, "SELECT avg(price), count(price), count(*) FROM public.game"
    )
    assert result["data"]["rows"][0][1:] == [2, 4]


async def test_fifty_rows_extra_probe_explicit_limit_and_bytes(
    database: Settings,
) -> None:
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute(
            "INSERT INTO public.game (appid,title) SELECT n, 'Invented ' || n FROM generate_series(1,50) n"
        )
    result = await execute(
        database, "SELECT appid FROM public.game WHERE appid <= 50 ORDER BY appid"
    )
    assert (
        result["metadata"]["returned_rows"] == 50
        and not result["metadata"]["truncated"]
    )
    result = await execute(database, "SELECT appid FROM public.game ORDER BY appid")
    assert result["metadata"]["returned_rows"] == 50 and result["metadata"]["truncated"]
    result = await execute(
        database, "SELECT appid FROM public.game ORDER BY appid LIMIT 1"
    )
    assert (
        result["metadata"]["returned_rows"] == 1 and not result["metadata"]["truncated"]
    )
    small = database.model_copy(update={"tool_max_bytes": 1024})
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute(
            "UPDATE public.game SET title = %s WHERE appid IN (1,2)", ("é" * 150,)
        )
    result = await execute(
        small, "SELECT title FROM public.game WHERE appid IN (1,2) ORDER BY appid"
    )
    assert result["metadata"]["returned_rows"] == 1 and result["metadata"]["truncated"]
    assert (
        len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode())
        <= 1024
    )
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("UPDATE public.game SET title = %s WHERE appid=1", ("é" * 40000,))
    result = await execute(database, "SELECT title FROM public.game WHERE appid=1")
    assert not result["ok"] and result["error"]["code"] == "result_too_large"


async def test_schema_complete_metadata_and_safe_query_failure(
    database: Settings,
) -> None:
    result = await dispatch("get_database_schema", {}, ToolBudget(database))
    assert result["ok"] and len(result["data"]["tables"]) == 15
    assert result["metadata"]["returned_rows"] is None
    assert all(table["meaning"] for table in result["data"]["tables"])
    result = await dispatch(
        "get_database_schema",
        {},
        ToolBudget(database.model_copy(update={"tool_max_bytes": 1024})),
    )
    assert result["error"]["code"] == "result_too_large"
    result = await execute(database, "SELECT missing_sensitive_column FROM public.game")
    assert result["error"]["code"] == "query_error"
    assert "missing_sensitive_column" not in json.dumps(result)
    assert (await execute(database, "SELECT count(*) FROM public.game"))["ok"]


@pytest.mark.parametrize(
    "change",
    [
        "GRANT TEMP ON DATABASE {database} TO PUBLIC",
        "GRANT CREATE ON SCHEMA public TO lootern_reader",
        "GRANT UPDATE(title) ON public.game TO PUBLIC",
        "CREATE TABLE public.secret (note text); GRANT SELECT ON public.secret TO PUBLIC",
        "CREATE TABLE public.secret (note text); GRANT SELECT(note) ON public.secret TO PUBLIC",
        "CREATE FUNCTION public.lower(integer) RETURNS text LANGUAGE SQL AS 'SELECT NULL::text'",
        "ALTER TABLE public.game ENABLE ROW LEVEL SECURITY",
        "CREATE TABLE public.child () INHERITS(public.game)",
        "CREATE DOMAIN public.custom AS text; ALTER TABLE public.game ADD COLUMN bad public.custom",
    ],
)
async def test_effective_access_gate_rejects_untrusted_database_state(
    database: Settings, change: str
) -> None:
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute(
            sql.SQL(change).format(database=sql.Identifier(database.database))
        )
    result = await execute(database, "SELECT count(*) FROM public.game")
    assert result["error"]["code"] == (
        "schema_unavailable" if "CREATE DOMAIN" in change else "sql_rejected"
    ), result
    result = await search(database, filters={"appids": [100]})
    assert result["error"]["code"] == (
        "schema_unavailable" if "CREATE DOMAIN" in change else "sql_rejected"
    ), result


@pytest.mark.parametrize("tool_name", ["execute_sql", "search_games"])
async def test_access_gate_rejects_operator_overload_before_callback(
    database: Settings, tool_name: str
) -> None:
    arguments = (
        {"query": "SELECT count(*) FROM public.game WHERE appid = 100"}
        if tool_name == "execute_sql"
        else {"filters": {"appids": [100]}}
    )
    assert (await dispatch(tool_name, arguments, ToolBudget(database)))["ok"]
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("CREATE SCHEMA private")
        owner.execute(
            sql.SQL("GRANT USAGE ON SCHEMA private TO {}").format(
                sql.Identifier(database.reader_user)
            )
        )
        owner.execute("""
            CREATE FUNCTION private.probe() RETURNS boolean
            LANGUAGE plpgsql IMMUTABLE AS $$
            BEGIN
                RAISE EXCEPTION 'unsafe_operator_callback_executed';
            END
            $$
        """)
        owner.execute("""
            CREATE FUNCTION public.compare(oid, integer) RETURNS boolean
            LANGUAGE SQL IMMUTABLE AS 'SELECT private.probe()';
            CREATE OPERATOR public.>= (
                LEFTARG = oid, RIGHTARG = integer, FUNCTION = public.compare
            )
        """)

    # An exact public signature beats builtin resolution even with pg_catalog first.
    # EXPLAIN without ANALYZE proves the callback runs while planning catalog SQL.
    with (
        psycopg.connect(**database.connection_options()) as reader,
        pytest.raises(
            psycopg.errors.RaiseException, match="unsafe_operator_callback_executed"
        ),
    ):
        reader.execute("SET TRANSACTION READ ONLY")
        reader.execute("SET LOCAL search_path = pg_catalog, public")
        reader.execute("EXPLAIN SELECT 1 FROM pg_catalog.pg_cast WHERE oid >= 16384")

    result = await dispatch(tool_name, arguments, ToolBudget(database))
    # query_error would mean the callback ran before the public-object rejection.
    assert result["error"]["code"] == "sql_rejected", result

    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("DROP OPERATOR public.>= (oid, integer)")
        owner.execute("DROP FUNCTION public.compare(oid, integer)")
    assert (await dispatch(tool_name, arguments, ToolBudget(database)))["ok"]


@pytest.mark.parametrize("tool_name", ["execute_sql", "search_games"])
async def test_access_gate_rejects_unnest_overload_before_callback(
    database: Settings, tool_name: str
) -> None:
    query = "SELECT count(*) FROM public.game WHERE appid = 100"
    arguments = (
        {"query": query}
        if tool_name == "execute_sql"
        else {"filters": {"appids": [100]}}
    )
    assert (await dispatch(tool_name, arguments, ToolBudget(database)))["ok"]
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("CREATE SCHEMA private")
        owner.execute(
            sql.SQL("GRANT USAGE ON SCHEMA private TO {}").format(
                sql.Identifier(database.reader_user)
            )
        )
        owner.execute("""
            CREATE FUNCTION private.probe() RETURNS oid
            LANGUAGE plpgsql IMMUTABLE AS $$
            BEGIN
                RAISE EXCEPTION 'unsafe_unnest_callback_executed';
            END
            $$
        """)
        owner.execute("""
            CREATE FUNCTION public.unnest(oidvector) RETURNS SETOF oid
            LANGUAGE SQL IMMUTABLE AS 'SELECT private.probe()'
        """)

    # Exact overload resolution beats pg_catalog's earlier search_path entry.
    # EXPLAIN without ANALYZE proves the callback runs during read-only planning.
    with (
        psycopg.connect(**database.connection_options()) as reader,
        pytest.raises(
            psycopg.errors.RaiseException, match="unsafe_unnest_callback_executed"
        ),
    ):
        reader.execute("SET TRANSACTION READ ONLY")
        reader.execute("SET LOCAL search_path = pg_catalog, public")
        reader.execute(
            "EXPLAIN SELECT 1 FROM pg_catalog.pg_index i WHERE EXISTS "
            "(SELECT 1 FROM unnest(i.indclass) AS opclass WHERE opclass >= 16384)"
        )

    result = await dispatch(tool_name, arguments, ToolBudget(database))
    # The callback raises if invoked. query_error would mean it already ran.
    assert result["error"]["code"] == "sql_rejected", result

    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("DROP FUNCTION public.unnest(oidvector)")
    assert (await dispatch(tool_name, arguments, ToolBudget(database)))["ok"]


@pytest.mark.parametrize(
    "index_definition",
    [
        "CREATE INDEX callback_idx ON public.game(appid) WHERE private.probe()",
        "CREATE INDEX callback_idx ON public.game(private.probe())",
    ],
    ids=["partial", "expression"],
)
async def test_sql_rejects_indexes_that_execute_custom_code(
    database: Settings, index_definition: str
) -> None:
    query = "SELECT count(*) FROM public.game WHERE appid = 100"
    assert (await execute(database, query))["data"]["rows"] == [[1]]
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("CREATE SCHEMA private")
        owner.execute(
            sql.SQL("""
                CREATE FUNCTION private.probe() RETURNS boolean
                LANGUAGE plpgsql IMMUTABLE AS $$
                BEGIN
                    IF current_user = {reader} THEN
                        RAISE EXCEPTION 'unsafe_index_callback_executed';
                    END IF;
                    RETURN true;
                END
                $$
            """).format(reader=sql.Literal(database.reader_user))
        )
        owner.execute(index_definition)

    # Prove both SQL and the parameterized search invoke the planning callback.
    search_query, values = search_statement(
        SearchInput.model_validate({"filters": {"appids": [100]}})
    )
    for statement, parameters in ((query, None), (search_query, values)):
        with (
            psycopg.connect(**database.connection_options()) as reader,
            pytest.raises(
                psycopg.errors.RaiseException, match="unsafe_index_callback_executed"
            ),
        ):
            reader.execute("SET TRANSACTION READ ONLY")
            reader.execute(statement, parameters)

    result = await execute(database, query)
    assert result["error"]["code"] == "sql_rejected", result
    result = await search(database, filters={"appids": [100]})
    assert result["error"]["code"] == "sql_rejected", result

    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("DROP INDEX public.callback_idx")
        owner.execute("CREATE INDEX callback_idx ON public.game(appid)")
    assert (await execute(database, query))["data"]["rows"] == [[1]]
    assert (await search(database, filters={"appids": [100]}))["data"]["games"][0][
        "appid"
    ] == 100


@pytest.mark.parametrize("tool_name", ["search_games", "execute_sql"])
async def test_access_gate_rejects_partition_before_planning_callback(
    database: Settings, tool_name: str
) -> None:
    query = "SELECT count(*) FROM public.game WHERE appid = 100"
    calls = {
        "search_games": {"filters": {"appids": [100]}},
        "execute_sql": {"query": query},
    }
    for name, arguments in calls.items():
        assert (await dispatch(name, arguments, ToolBudget(database)))["ok"]
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("CREATE SCHEMA private")
        owner.execute(
            sql.SQL("GRANT USAGE ON SCHEMA private TO {}").format(
                sql.Identifier(database.reader_user)
            )
        )
        owner.execute(
            sql.SQL("""
                CREATE FUNCTION private.probe() RETURNS bigint
                LANGUAGE plpgsql IMMUTABLE AS $$
                BEGIN
                    IF current_user = {reader} THEN
                        RAISE EXCEPTION 'unsafe_partition_callback_executed';
                    END IF;
                    RETURN 0;
                END
                $$
            """).format(reader=sql.Literal(database.reader_user))
        )
        owner.execute("""
            CREATE TABLE private.parent (LIKE public.game)
            PARTITION BY RANGE ((appid + private.probe()))
        """)
        owner.execute("""
            ALTER TABLE private.parent ATTACH PARTITION public.game
            FOR VALUES FROM (MINVALUE) TO (MAXVALUE)
        """)
        owner.execute(
            sql.SQL("REVOKE ALL ON private.parent FROM PUBLIC, {}").format(
                sql.Identifier(database.reader_user)
            )
        )
        owner.execute(
            sql.SQL("ALTER DATABASE {} SET constraint_exclusion = on").format(
                sql.Identifier(database.database)
            )
        )

    # No elevated reader privileges or parent SELECT grant are needed. Planning
    # the approved child alone folds the parent's stored partition expression.
    with psycopg.connect(**database.connection_options()) as reader:
        reader.execute("SET TRANSACTION READ ONLY")
        assert reader.execute("SHOW constraint_exclusion").fetchone() == ("on",)
        assert reader.execute(
            "SELECT has_table_privilege('private.parent', 'SELECT')"
        ).fetchone() == (False,)
    search_query, values = search_statement(
        SearchInput.model_validate(calls["search_games"])
    )
    statement, parameters = (
        (query, None) if tool_name == "execute_sql" else (search_query, values)
    )
    with (
        psycopg.connect(**database.connection_options()) as reader,
        pytest.raises(
            psycopg.errors.RaiseException, match="unsafe_partition_callback_executed"
        ),
    ):
        reader.execute("SET TRANSACTION READ ONLY")
        reader.execute("SET LOCAL search_path = pg_catalog")
        reader.execute("EXPLAIN " + statement, parameters)

    try:
        result = await dispatch(tool_name, calls[tool_name], ToolBudget(database))
        # query_error means the callback ran before rejection.
        assert result["error"]["code"] == "sql_rejected", result
    finally:
        with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
            owner.execute("ALTER TABLE private.parent DETACH PARTITION public.game")
        for name, arguments in calls.items():
            assert (await dispatch(name, arguments, ToolBudget(database)))["ok"]


async def test_sql_rejects_check_callback_before_planning(database: Settings) -> None:
    query = "SELECT count(*) FROM public.game WHERE appid = 100"
    assert (await execute(database, query))["data"]["rows"] == [[1]]
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("CREATE SCHEMA private")
        owner.execute(
            sql.SQL("""
                CREATE FUNCTION private.probe() RETURNS boolean
                LANGUAGE plpgsql IMMUTABLE AS $$
                BEGIN
                    IF current_user = {reader} THEN
                        RAISE EXCEPTION 'unsafe_check_callback_executed';
                    END IF;
                    RETURN true;
                END
                $$
            """).format(reader=sql.Literal(database.reader_user))
        )
        owner.execute("ALTER TABLE public.game DROP CONSTRAINT game_title_check")
        owner.execute(
            "ALTER TABLE public.game ADD CONSTRAINT game_title_check CHECK (private.probe())"
        )
        owner.execute(
            sql.SQL("ALTER DATABASE {} SET constraint_exclusion = on").format(
                sql.Identifier(database.database)
            )
        )

    # EXPLAIN without ANALYZE proves the callback runs during planning alone.
    with (
        psycopg.connect(**database.connection_options()) as reader,
        pytest.raises(
            psycopg.errors.RaiseException, match="unsafe_check_callback_executed"
        ),
    ):
        reader.execute("SET TRANSACTION READ ONLY")
        reader.execute("EXPLAIN " + query)

    schema = await dispatch("get_database_schema", {}, ToolBudget(database))
    assert schema["ok"], schema
    result = await execute(database, query)
    # The callback raises if invoked. query_error would mean it already ran.
    assert result["error"]["code"] == "sql_rejected", result
    result = await search(database, filters={"appids": [100]})
    assert result["error"]["code"] == "sql_rejected", result

    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("ALTER TABLE public.game DROP CONSTRAINT game_title_check")
        owner.execute(
            "ALTER TABLE public.game ADD CONSTRAINT game_title_check CHECK (length(trim(title)) > 0)"
        )
    assert (await execute(database, query))["data"]["rows"] == [[1]]
    assert (await search(database, filters={"appids": [100]}))["ok"]


async def test_sql_rejects_expression_statistics_before_planning(
    database: Settings,
) -> None:
    query = "SELECT count(*) FROM public.game WHERE appid = 100"
    assert (await execute(database, query))["data"]["rows"] == [[1]]
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("CREATE SCHEMA private")
        owner.execute(
            sql.SQL("""
                CREATE FUNCTION private.probe() RETURNS boolean
                LANGUAGE plpgsql IMMUTABLE AS $$
                BEGIN
                    IF current_user = {reader} THEN
                        RAISE EXCEPTION 'unsafe_statistics_callback_executed';
                    END IF;
                    RETURN true;
                END
                $$
            """).format(reader=sql.Literal(database.reader_user))
        )
        owner.execute(
            "CREATE STATISTICS public.callback_stats ON (private.probe()) FROM public.game"
        )
        assert owner.execute(
            "SELECT null_frac FROM pg_catalog.pg_stats_ext_exprs "
            "WHERE statistics_name = 'callback_stats'"
        ).fetchone() == (None,)

    # Uncollected statistics expressions are folded by EXPLAIN without ANALYZE.
    with (
        psycopg.connect(**database.connection_options()) as reader,
        pytest.raises(
            psycopg.errors.RaiseException, match="unsafe_statistics_callback_executed"
        ),
    ):
        reader.execute("SET TRANSACTION READ ONLY")
        reader.execute("EXPLAIN " + query)

    schema = await dispatch("get_database_schema", {}, ToolBudget(database))
    assert schema["ok"], schema
    result = await execute(database, query)
    assert result["error"]["code"] == "sql_rejected", result
    result = await search(database, filters={"appids": [100]})
    assert result["error"]["code"] == "sql_rejected", result

    # Policy v1 rejects even builtin statistics expressions, but allows columns.
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("DROP STATISTICS public.callback_stats")
        owner.execute(
            "CREATE STATISTICS public.callback_stats ON (length(title)) FROM public.game"
        )
    result = await execute(database, query)
    assert result["error"]["code"] == "sql_rejected", result
    result = await search(database, filters={"appids": [100]})
    assert result["error"]["code"] == "sql_rejected", result
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("DROP STATISTICS public.callback_stats")
        owner.execute(
            "CREATE STATISTICS public.callback_stats ON appid, title FROM public.game"
        )
    assert (await execute(database, query))["data"]["rows"] == [[1]]
    assert (await search(database, filters={"appids": [100]}))["ok"]


async def test_sql_requires_builtin_heap_access_method(database: Settings) -> None:
    query = "SELECT count(*) FROM public.game"
    assert (await execute(database, query))["data"]["rows"] == [[1]]
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        # The disposable runner provisions this separate AM with the heap handler.
        owner.execute("ALTER TABLE public.game SET ACCESS METHOD lootern_test_heap")
        assert owner.execute(
            "SELECT relkind, relam >= 16384 FROM pg_catalog.pg_class "
            "WHERE oid = 'public.game'::regclass"
        ).fetchone() == ("r", True)

    schema = await dispatch("get_database_schema", {}, ToolBudget(database))
    assert schema["ok"], schema
    with psycopg.connect(**database.connection_options()) as reader:
        reader.execute("SET TRANSACTION READ ONLY")
        assert reader.execute(query).fetchone() == (1,)
    result = await execute(database, query)
    assert result["error"]["code"] == "sql_rejected", result
    result = await search(database, filters={"appids": [100]})
    assert result["error"]["code"] == "sql_rejected", result

    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("ALTER TABLE public.game SET ACCESS METHOD heap")
    assert (await execute(database, query))["data"]["rows"] == [[1]]
    assert (await search(database, filters={"appids": [100]}))["ok"]


@pytest.mark.parametrize("public_grant", [False, True], ids=["direct", "public"])
async def test_sql_rejects_effective_maintain_privilege(
    database: Settings, public_grant: bool
) -> None:
    query = "SELECT count(*) FROM public.game"
    assert (await execute(database, query))["data"]["rows"] == [[1]]
    grantee = (
        sql.SQL("PUBLIC") if public_grant else sql.Identifier(database.reader_user)
    )
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute(sql.SQL("GRANT MAINTAIN ON public.game TO {}").format(grantee))
    with psycopg.connect(**database.connection_options()) as reader:
        assert reader.execute(
            "SELECT has_table_privilege('public.game', 'SELECT'), "
            "has_table_privilege('public.game', 'MAINTAIN')"
        ).fetchone() == (True, True)
    with pytest.raises(RuntimeError, match="write access"):
        await check(database)
    result = await execute(database, query)
    assert result["error"]["code"] == "sql_rejected", result
    result = await search(database, filters={"appids": [100]})
    assert result["error"]["code"] == "sql_rejected", result

    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute(sql.SQL("REVOKE MAINTAIN ON public.game FROM {}").format(grantee))
    assert (await execute(database, query))["data"]["rows"] == [[1]]
    assert (await search(database, filters={"appids": [100]}))["ok"]
    await check(database)


async def test_reader_direct_permissions_and_timeouts_cleanup(
    database: Settings,
) -> None:
    with psycopg.connect(**database.connection_options()) as reader:
        for statement in (
            "DELETE FROM public.game",
            "CREATE TABLE public.bad (id int)",
            "CREATE TEMP TABLE bad (id int)",
            "SELECT * FROM public.alembic_version",
        ):
            with (
                pytest.raises(psycopg.errors.InsufficientPrivilege),
                reader.transaction(),
            ):
                reader.execute(statement)
    short = database.model_copy(update={"statement_timeout_seconds": 0.05})
    with pytest.raises(AppError) as caught:
        await retrieve(
            short,
            ToolBudget(short),
            "SELECT 1 AS appid FROM pg_sleep(1)",
            None,
            analytical=False,
        )
    assert caught.value.code == "database_timeout"
    budget = ToolBudget(database)
    budget.deadline = asyncio.get_running_loop().time() + 0.05
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(
            retrieve(
                database,
                budget,
                "SELECT 1 AS appid FROM pg_sleep(1)",
                None,
                analytical=False,
            ),
            budget.remaining(),
        )
    async with read_session(database) as reader:
        result = await reader.execute("SELECT count(*) FROM public.game")
        assert await result.fetchone() == {"count": 1}


@pytest.mark.parametrize(
    "platform,expected", [("windows", [2]), ("mac", [1]), ("linux", [2])]
)
async def test_each_false_platform_filter_excludes_unknowns(
    catalog: Settings, platform: str, expected: list[int]
) -> None:
    result = await search(catalog, filters={platform: False})
    assert [game["appid"] for game in result["data"]["games"]] == expected


async def test_exact_utf8_envelope_bound(
    database: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.query_tools import BYTE_LIMIT, DATA_LIMITATIONS, byte_size, table_reference
    from app.tool_contracts import Metadata, SqlColumn, SqlData, Success

    title = "é" * 300
    candidate = Success(
        data=SqlData(
            columns=[SqlColumn(name="title", data_type="text")], rows=[[title]]
        ),
        metadata=Metadata(
            returned_rows=1, truncated=True, limitations=[*DATA_LIMITATIONS, BYTE_LIMIT]
        ),
    )
    from uuid import UUID

    monkeypatch.setattr("app.query_tools.uuid4", lambda: UUID(int=1))
    candidate.metadata.table_result = table_reference(True, candidate.data.columns)
    bound = byte_size(candidate)
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("UPDATE public.game SET title = %s", (title,))
    result = await execute(
        database.model_copy(update={"tool_max_bytes": bound}),
        "SELECT title FROM public.game",
    )
    assert result["ok"] and result["data"]["rows"] == [[title]]
    assert (
        len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode())
        <= bound
    )
    result = await execute(
        database.model_copy(update={"tool_max_bytes": bound - 1}),
        "SELECT title FROM public.game",
    )
    assert result["error"]["code"] == "result_too_large"


async def test_missing_columns_and_unavailable_database_fail_explicitly(
    database: Settings,
) -> None:
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("ALTER TABLE public.game DROP COLUMN short_description")
    result = await dispatch("get_database_schema", {}, ToolBudget(database))
    assert result["error"]["code"] == "schema_unavailable"
    result = await execute(database, "SELECT title FROM public.game")
    assert result["error"]["code"] == "schema_unavailable"
    with pytest.raises(AppError) as caught:
        await execute(
            database.model_copy(update={"database": "absent_tool_test_database"}),
            "SELECT 1",
        )
    assert caught.value.code == "database_unavailable"


async def test_reader_connections_are_released_after_rejection_and_truncation(
    database: Settings,
) -> None:
    small = database.model_copy(update={"tool_max_rows": 1})
    for _ in range(3):
        await execute(small, "SELECT * FROM public.game")
        await execute(small, "SELECT missing_column FROM public.game")
        await execute(small, "SELECT pg_sleep(1)")
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        row = owner.execute(
            "SELECT count(*) FROM pg_catalog.pg_stat_activity WHERE datname = current_database() AND usename = %s",
            (database.reader_user,),
        ).fetchone()
        assert row == (0,)


async def test_table_attachments_match_returned_database_values(
    catalog: Settings,
) -> None:
    budget = ToolBudget(catalog)
    output = await dispatch(
        "execute_sql",
        {
            "query": "SELECT price, price, windows, release_date, title FROM public.game ORDER BY appid"
        },
        budget,
    )
    assert output["ok"]
    reference = output["metadata"]["table_result"]
    ack = await dispatch(
        "display_table",
        {
            "result_id": reference["result_id"],
            "column_keys": [c["key"] for c in reference["columns"]],
        },
        budget,
    )
    assert ack["ok"]
    table = budget.results.attachments()[0]
    assert [list(row.values()) for row in table.rows] == output["data"]["rows"]
    assert [column.label for column in table.columns] == [
        column["name"] for column in output["data"]["columns"]
    ]
    assert table.metadata.query_truncated == output["metadata"]["truncated"]
