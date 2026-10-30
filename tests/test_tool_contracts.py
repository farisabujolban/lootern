"""Contract, policy and deadline tests do not require PostgreSQL or a model API."""

import asyncio
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

import pytest
from app.contracts import AppError
from app.query_tools import cell, dispatch, validate_sql
from app.settings import Settings
from app.sql_policy import MAX_DEPTH, MAX_NODES, RejectedSqlError, check_size, validate
from app.tool_contracts import TOOL_INPUTS, SearchInput, SqlInput
from app.tool_limits import ToolBudget
from pydantic import SecretStr, ValidationError


def settings(**values: Any) -> Settings:
    return Settings(reader_password=SecretStr("test-reader"), **values)


@pytest.mark.parametrize(
    "arguments",
    [
        {"filters": {"appids": []}},
        {"filters": {"appids": [True]}},
        {"filters": {"genre_ids": [0]}},
        {"filters": {"tag_ids": ["1"]}},
        {"filters": {"appids": list(range(1, 102))}},
        {"filters": {"category_names": [" "]}},
        {"filters": {"windows": "false"}},
        {"filters": {"free": True}},
        {"filters": {"sort_by": "title; DELETE FROM game"}},
        {"filters": {"released_from": "2025-02-30"}},
        {"filters": {"released_from": "2025-01-02", "released_to": "2025-01-01"}},
        {"filters": {"released_from": 20250101}},
        {"keywords": "x" * 201},
        {"keywords": 1},
        {"extra": True},
    ],
)
def test_search_rejects_invalid_arguments(arguments: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        SearchInput.model_validate(arguments)


def test_generated_schemas_and_runtime_normalization() -> None:
    for contract in TOOL_INPUTS.values():
        schema = contract.model_json_schema()
        assert schema["additionalProperties"] is False
    result = SearchInput.model_validate(
        {
            "keywords": "  ",
            "filters": {
                "appids": [3, 3, 1],
                "category_names": [" A ", "A"],
                "released_from": "2025-01-01",
            },
        }
    )
    assert result.keywords is None
    assert result.filters.appids == [3, 1]
    assert result.filters.category_names == ["A"]
    assert result.filters.released_from == date(2025, 1, 1)
    schema = SearchInput.model_json_schema()
    assert schema["properties"]["keywords"]["anyOf"][0]["maxLength"] == 200
    assert (
        schema["$defs"]["SearchFilters"]["properties"]["appids"]["anyOf"][0]["maxItems"]
        == 100
    )


@pytest.mark.parametrize("query", [" ", "x" * 16385, "é" * 8193, "SELECT 1\x00"])
def test_sql_input_byte_bound(query: str) -> None:
    with pytest.raises(ValidationError):
        SqlInput(query=query)


@pytest.mark.parametrize(
    "query",
    [
        "SELECT appid, title FROM public.game ORDER BY title, appid LIMIT 50",
        "SELECT g.title, count(*) FROM public.game g LEFT JOIN public.game_tag t ON t.appid=g.appid GROUP BY g.title HAVING count(*) > 0",
        "WITH games AS (SELECT appid FROM public.game) SELECT * FROM games",
        "WITH a AS (SELECT appid FROM public.game), b AS (SELECT * FROM a) SELECT * FROM b",
        "SELECT count(DISTINCT appid), avg(price), sum(price), min(title), max(release_date) FROM public.game",
        "SELECT lower(title), price::numeric, CASE WHEN price > 0 THEN price ELSE NULL END FROM public.game",
        "SELECT * FROM public.game WHERE appid IN (1, 2) AND windows IS FALSE AND release_date IS NOT NULL",
        "SELECT * FROM public.game WHERE EXISTS (SELECT 1 FROM public.game_tag t WHERE t.appid=game.appid)",
        'SELECT "g"."title" FROM "public"."game" AS "g"',
        "SELECT 'DELETE FROM public.game; pg_sleep(10)' AS text",
    ],
)
def test_supported_sql_policy(query: str) -> None:
    validate(query)


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM public.game",
        "SELECT 1; SELECT 2",
        "SELECT 1 INTO temporary x",
        "WITH x AS (DELETE FROM public.game RETURNING *) SELECT * FROM x",
        "SELECT * FROM public.game FOR UPDATE",
        "SELECT * FROM public.game FOR SHARE",
        "WITH RECURSIVE x AS (SELECT 1) SELECT * FROM x",
        "SELECT pg_sleep(10)",
        "SELECT pg_catalog.set_config('search_path','evil',false)",
        "SELECT * FROM pg_catalog.pg_authid",
        "SELECT * FROM game",
        "SELECT * FROM private.game",
        "SELECT * FROM public.alembic_version",
        "SELECT public.lower(title) FROM public.game",
        "SELECT title::regclass FROM public.game",
        "SELECT title COLLATE public.custom FROM public.game",
        "SELECT * FROM public.game WHERE title OPERATOR(public.=) 'x'",
        "SELECT row_number() OVER () FROM public.game",
        "SELECT * FROM generate_series(1, 100)",
        "SELECT ARRAY[1,2]",
        "SELECT * FROM public.game TABLESAMPLE SYSTEM(1)",
        "SELECT title FROM public.game UNION SELECT 'x'",
        "SET ROLE steamdev",
        'SELECT * FROM "Public".game',
        "EXPLAIN SELECT 1",
        "SELECT current_user",
    ],
)
def test_sql_rejections(query: str) -> None:
    with pytest.raises(RejectedSqlError):
        validate(query)


def test_tree_bounds() -> None:
    check_size([0] * (MAX_NODES - 1))
    with pytest.raises(RejectedSqlError):
        check_size([0] * MAX_NODES)
    value: object = 0
    for _ in range(MAX_DEPTH + 1):
        value = [value]
    with pytest.raises(RejectedSqlError):
        check_size(value)


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, None),
        (0, 0),
        (False, False),
        (Decimal("123.4500"), "123.4500"),
        (date(2025, 1, 1), "2025-01-01"),
        (datetime(2025, 1, 1, tzinfo=timezone.utc), "2025-01-01T00:00:00+00:00"),
    ],
)
def test_exact_cell_serialization(value: object, expected: object) -> None:
    assert cell(value) == expected


@pytest.mark.parametrize(
    "value", [b"binary", object(), float("nan"), Decimal("Infinity")]
)
def test_unsupported_cells_fail(value: object) -> None:
    with pytest.raises(AppError, match="cannot be serialized"):
        cell(value)


async def test_rejected_parallel_calls_consume_all_eight_slots() -> None:
    budget = ToolBudget(settings())
    results = await asyncio.gather(
        *(dispatch("search_games", {"unknown": True}, budget) for _ in range(8))
    )
    assert all(result["error"]["code"] == "invalid_arguments" for result in results)
    assert budget.calls == 8
    with pytest.raises(AppError) as caught:
        await dispatch("get_database_schema", {}, budget)
    assert caught.value.code == "execution_limit" and not caught.value.retryable
    assert "unknown" not in json.dumps(results)


async def test_parser_child_and_outer_deadline() -> None:
    await validate_sql("SELECT count(*) FROM public.game", ToolBudget(settings()))
    with pytest.raises(AppError) as caught:
        await validate_sql("SELECT pg_sleep(1)", ToolBudget(settings()))
    assert caught.value.code == "sql_rejected"
    budget = ToolBudget(settings())
    budget.deadline = 0
    with pytest.raises(AppError) as caught:
        await dispatch("search_games", {}, budget)
    assert caught.value.code == "execution_limit"


def test_output_contract_rejects_inconsistent_counts_and_cell_widths() -> None:
    from app.tool_contracts import Metadata, SearchData, SqlColumn, SqlData, Success

    with pytest.raises(ValidationError):
        Success(data=SearchData(games=[]), metadata=Metadata(returned_rows=1))
    with pytest.raises(ValidationError):
        SqlData(columns=[SqlColumn(name="x", data_type="text")], rows=[["a", "b"]])


async def test_parser_timeout_reaps_its_child(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    original = asyncio.create_subprocess_exec
    children = []

    async def slow_parser(*_args: Any, **kwargs: Any) -> asyncio.subprocess.Process:
        assert set(kwargs["env"]) == {"PATH", "PYTHONPATH"}
        child = await original(
            sys.executable, "-c", "import time; time.sleep(10)", **kwargs
        )
        children.append(child)
        return child

    monkeypatch.setattr("app.query_tools.asyncio.create_subprocess_exec", slow_parser)
    with pytest.raises(AppError) as caught:
        await validate_sql("SELECT 1", ToolBudget(settings()))
    assert caught.value.code == "sql_rejected"
    assert children[0].returncode is not None


@pytest.mark.parametrize(
    "changes",
    [
        {"returned_rows": 0},
        {"truncated": True},
        {"limitations": ["query rows"]},
        {"table_result": {"result_id": "id", "columns": [{"key": "c0", "label": "X"}]}},
    ],
)
def test_display_acknowledgment_requires_row_free_metadata(
    changes: dict[str, Any],
) -> None:
    from app.tool_contracts import DisplayData, Metadata, Success

    with pytest.raises(ValidationError):
        Success(
            data=DisplayData(attachment_id="table"),
            metadata=Metadata.model_validate({"returned_rows": None, **changes}),
        )


def test_typed_display_schema_and_success_union() -> None:
    from app.tool_contracts import DisplayData, DisplayInput, Success, ToolResult
    from pydantic import TypeAdapter

    schema = DisplayInput.model_json_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == {"result_id", "column_keys", "title"}
    assert schema["properties"]["column_keys"]["maxItems"] == 32
    payload = {
        "ok": True,
        "data": {"attachment_id": "table"},
        "metadata": {"returned_rows": None, "truncated": False, "limitations": []},
    }
    result = TypeAdapter(ToolResult).validate_python(payload)
    assert isinstance(result, Success)
    assert isinstance(result.data, DisplayData)
    assert result.model_dump(mode="json") == payload
