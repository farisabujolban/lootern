"""Parameterized search and bounded execution behind validated internal contracts."""

import asyncio
import json
import math
import os
import sys
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, cast
from uuid import uuid4

from psycopg import adapters
from psycopg.rows import tuple_row
from pydantic import ValidationError

from .contracts import AppError
from .database import read_session
from .settings import ROOT, Settings
from .sql_access import verify_sql_access
from .table_attachments import ResultTooLargeError, TableColumn
from .tool_contracts import (
    TOOL_INPUTS,
    Cell,
    DisplayData,
    DisplayInput,
    DocumentSearchInput,
    Failure,
    Game,
    Metadata,
    SchemaData,
    SearchData,
    SearchInput,
    SelectableColumn,
    SqlColumn,
    SqlData,
    SqlInput,
    Success,
    TableResult,
    ToolError,
    ToolModel,
    ToolResult,
)
from .tool_limits import ToolBudget
from .tools import get_database_schema

DATA_LIMITATIONS = [
    "Results describe only loaded catalog data; empty results do not establish absence from Steam.",
    "NULL means unknown, not zero. Snapshot values do not establish historical trends or observation dates.",
    "Price currency and free-to-play definitions are unresolved; DLC, derived ranking and similarity are unsupported.",
]
ROW_LIMIT = (
    "The row limit omitted results; this subset cannot establish a global total."
)
BYTE_LIMIT = "The serialized byte limit omitted results; this subset cannot establish a global total."


def search_statement(arguments: SearchInput) -> tuple[str, list[object]]:
    clauses: list[str] = []
    values: list[object] = []
    if arguments.keywords:
        escaped = (
            arguments.keywords.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        )
        clauses.append("g.title ILIKE %s ESCAPE '!'")
        values.append(f"%{escaped}%")
    filters = arguments.filters
    if filters.appids is not None:
        clauses.append("g.appid = ANY(%s)")
        values.append(filters.appids)
    for family, key in (
        ("genre", "genre_id"),
        ("tag", "tag_id"),
        ("developer", "developer_id"),
        ("publisher", "publisher_id"),
        ("category", "category_name"),
    ):
        selected = getattr(
            filters, f"{family}_ids" if family != "category" else "category_names"
        )
        if selected is not None:
            # Identifiers come only from this fixed application vocabulary.
            clauses.append(
                f"EXISTS (SELECT 1 FROM public.game_{family} a WHERE a.appid = g.appid AND a.{key} = ANY(%s))"  # noqa: S608, identifiers are fixed above.
            )
            values.append(selected)
    for platform in ("windows", "mac", "linux"):
        selected = getattr(filters, platform)
        if selected is not None:
            clauses.append(f"g.{platform} = %s")
            values.append(selected)
    for bound, operator in ((filters.released_from, ">="), (filters.released_to, "<=")):
        if bound is not None:
            clauses.append(f"g.release_date {operator} %s")
            values.append(bound)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    # Pydantic Literals are the identifier/direction allowlists.
    order = f" ORDER BY g.{filters.sort_by} {filters.sort_direction} NULLS LAST, g.appid ASC"
    return (
        "SELECT g.appid, g.title, g.release_date, g.windows, g.mac, g.linux FROM public.game g"  # noqa: S608, identifiers and direction use application allowlists.
        + where
        + order,  # noqa: S608, sort fields/direction are Pydantic Literals.
        values,
    )


def cell(value: object) -> Cell:
    if value is None or type(value) in (str, int, bool):
        return cast(Cell, value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal) and value.is_finite():
        return str(value)
    if isinstance(value, float) and math.isfinite(value):
        return value
    raise AppError(
        "result_too_large", "A result type cannot be serialized.", 422, False
    )


def serialized(result: ToolResult) -> dict[str, Any]:
    # Revalidate output before it enters a model message, even after list mutation.
    validated = type(result).model_validate(result.model_dump())
    return validated.model_dump(mode="json")


def byte_size(result: ToolResult) -> int:
    return len(tool_message_content(serialized(result)).encode("utf-8"))


def tool_message_content(result: dict[str, Any]) -> str:
    """Use the same envelope serialization for bounds and model delivery."""
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))


async def validate_sql(query: str, budget: ToolBudget) -> None:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.sql_policy",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
        # The parser receives no application/provider credentials or dotenv settings.
        env={"PATH": os.defpath, "PYTHONPATH": str(ROOT / "apps" / "api")},
    )
    try:
        await asyncio.wait_for(
            process.communicate(query.encode("utf-8")), min(1.0, budget.remaining())
        )
        if process.returncode != 0:
            raise AppError(
                "sql_rejected", "SQL is outside the supported policy.", 422, False
            )
    except asyncio.TimeoutError as exc:
        raise AppError(
            "sql_rejected", "SQL parser deadline exceeded.", 422, False
        ) from exc
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()


def sql_column(name: str, oid: int) -> SqlColumn:
    info = adapters.types.get(oid)
    if info is None:
        raise AppError(
            "result_too_large", "A result type cannot be serialized.", 422, False
        )
    return SqlColumn(name=name, data_type=info.name)


def table_reference(analytical: bool, columns: list[SqlColumn]) -> TableResult:
    if analytical:
        descriptors = [
            SelectableColumn(key=f"c{index}", label=column.name or f"c{index}")
            for index, column in enumerate(columns)
        ]
    else:
        descriptors = [
            SelectableColumn(key=key, label=key.replace("_", " ").capitalize())
            for key in Game.model_fields
        ]
    return TableResult(result_id=str(uuid4()), columns=descriptors)


def empty_result(
    analytical: bool, columns: list[SqlColumn]
) -> Success[SqlData] | Success[SearchData]:
    metadata = Metadata(
        returned_rows=0,
        limitations=list(DATA_LIMITATIONS),
        table_result=table_reference(analytical, columns),
    )
    if analytical:
        return Success(data=SqlData(columns=columns, rows=[]), metadata=metadata)
    return Success(data=SearchData(games=[]), metadata=metadata)


async def retrieve(
    settings: Settings,
    budget: ToolBudget,
    statement: str,
    values: list[object] | None,
    *,
    analytical: bool,
) -> Success[SqlData] | Success[SearchData]:
    async with read_session(
        settings, timeout=min(settings.statement_timeout_seconds, budget.remaining())
    ) as connection:
        # Fixed search SQL can also invoke stored callbacks during planning.
        await verify_sql_access(connection)
        async with connection.cursor(
            name=f"tool_{uuid4().hex}", row_factory=tuple_row
        ) as cursor:
            await cursor.execute(statement, values)
            description = cursor.description or ()
            columns = [
                sql_column(column.name, column.type_code) for column in description
            ]
            try:
                result = empty_result(analytical, columns)
            except ValueError as exc:
                raise AppError(
                    "result_too_large",
                    "Result columns exceed display limits.",
                    422,
                    False,
                ) from exc
            data = result.data
            # Reserve the longer truncation annotation before accepting rows.
            result.metadata.truncated = True
            result.metadata.limitations.append(BYTE_LIMIT)
            if byte_size(result) > settings.tool_max_bytes:
                raise AppError(
                    "result_too_large",
                    "Required metadata exceeds the result bound.",
                    422,
                    False,
                )
            for index in range(settings.tool_max_rows + 1):
                budget.remaining()
                row = await cursor.fetchone()
                if row is None:
                    result.metadata.truncated = False
                    result.metadata.limitations.pop()
                    break
                if index == settings.tool_max_rows:
                    result.metadata.limitations[-1] = ROW_LIMIT
                    break
                if isinstance(data, SqlData):
                    data.rows.append([cell(value) for value in row])
                else:
                    data.games.append(
                        Game(
                            **dict(zip((c.name for c in description), row, strict=True))
                        )
                    )
                result.metadata.returned_rows = index + 1
                if byte_size(result) > settings.tool_max_bytes:
                    if isinstance(data, SqlData):
                        data.rows.pop()
                    else:
                        data.games.pop()
                    result.metadata.returned_rows = index
                    if index == 0:
                        raise AppError(
                            "result_too_large",
                            "One complete row exceeds the result bound.",
                            422,
                            False,
                        )
                    break
            budget.remaining()
            return result


async def dispatch(name: str, arguments: object, budget: ToolBudget) -> dict[str, Any]:
    budget.reserve()
    try:
        try:
            model = TOOL_INPUTS.get(name)
            if model is None:
                raise ValueError("Unknown tool")
            validated = model.model_validate(arguments)
            if name == "search_documents" and not budget.settings.document_rag:
                raise ValueError("Document retrieval is disabled")
            if (
                budget.settings.document_rag
                and not budget.settings.analytical_tools
                and name in {"search_games", "execute_sql", "display_table"}
            ):
                raise ValueError("Analytical tools are disabled")
        except (ValueError, ValidationError):
            return serialized(
                Failure(
                    error=ToolError(
                        code="invalid_arguments",
                        message="Tool arguments do not match the generated schema.",
                    )
                )
            )

        result = await asyncio.wait_for(run_tool(validated, budget), budget.remaining())
        output = complete_result(result, budget)
        budget.schema_succeeded = budget.schema_succeeded or (
            name == "get_database_schema" and output["ok"]
        )
        return output
    except asyncio.TimeoutError as exc:
        raise AppError(
            "execution_limit", "The execution deadline was reached.", 504, False
        ) from exc
    except AppError as exc:
        if exc.code in {"database_unavailable", "execution_limit"}:
            raise
        return serialized(
            Failure(
                error=ToolError.model_validate(
                    {
                        "code": exc.code,
                        "message": exc.message,
                        "retryable": exc.retryable
                        if exc.code == "document_index_unavailable"
                        else False,
                    }
                )
            )
        )
    except ValueError:
        return serialized(
            Failure(
                error=ToolError(
                    code="result_too_large", message="The result exceeds tool limits."
                )
            )
        )


async def run_tool(validated: ToolModel, budget: ToolBudget) -> ToolResult:
    if isinstance(validated, DocumentSearchInput):
        from .document_tools import search_documents

        return await search_documents(validated.query, budget)
    if isinstance(validated, DisplayInput):
        return display_table(validated, budget)
    if isinstance(validated, SearchInput):
        statement, values = search_statement(validated)
        return await retrieve(
            budget.settings, budget, statement, values, analytical=False
        )
    if isinstance(validated, SqlInput):
        require_schema(budget)
        await validate_sql(validated.query, budget)
        return await retrieve(
            budget.settings, budget, validated.query, None, analytical=True
        )
    schema = await get_database_schema(budget.settings)
    result = Success(
        data=SchemaData(tables=schema.tables),
        metadata=Metadata(returned_rows=None, limitations=list(DATA_LIMITATIONS)),
    )
    if byte_size(result) > budget.settings.tool_max_bytes:
        raise AppError(
            "result_too_large",
            "Complete schema exceeds the result bound.",
            422,
            False,
        )
    return result


def complete_result(result: ToolResult, budget: ToolBudget) -> dict[str, Any]:
    result_id = retain_table_result(result, budget)
    try:
        output = serialized(result)
        if byte_size(result) > budget.settings.tool_max_bytes:
            raise ValueError("Complete result exceeds the tool envelope limit.")
        budget.remaining()
    except (ValueError, AppError):
        if result_id is not None:
            budget.results.discard(result_id)
        raise
    return output


def display_table(
    arguments: DisplayInput, budget: ToolBudget
) -> Success[DisplayData] | Failure:
    try:
        table = budget.results.stage(
            arguments.result_id, arguments.column_keys, title=arguments.title
        )
    except ResultTooLargeError:
        return Failure(
            error=ToolError(
                code="result_too_large",
                message="Table attachments exceed response limits.",
            )
        )
    except ValueError:
        return Failure(
            error=ToolError(
                code="invalid_arguments",
                message="The table selection is invalid for this request.",
            )
        )
    budget.remaining()
    return Success(
        data=DisplayData(attachment_id=table.id), metadata=Metadata(returned_rows=None)
    )


def require_schema(budget: ToolBudget) -> None:
    if not budget.schema_succeeded:
        raise AppError(
            "schema_required",
            "Inspect the schema successfully before analytical SQL.",
            422,
            False,
        )


def display_format(values: list[Cell]) -> Literal["text", "number", "boolean"]:
    known = [value for value in values if value is not None]
    if known and all(type(value) in (int, float) for value in known):
        return "number"
    if known and all(type(value) is bool for value in known):
        return "boolean"
    return "text"


def retain_table_result(result: ToolResult, budget: ToolBudget) -> str | None:
    if not isinstance(result, Success) or not isinstance(
        result.data, (SqlData, SearchData)
    ):
        return None
    data = result.data
    if result.metadata.table_result is None:
        result.metadata.table_result = table_reference(
            isinstance(data, SqlData), data.columns if isinstance(data, SqlData) else []
        )
    reference = result.metadata.table_result
    if isinstance(data, SqlData):
        keys = [f"c{index}" for index in range(len(data.columns))]
        rows = [dict(zip(keys, row, strict=True)) for row in data.rows]
        labels = [column.name for column in data.columns]
    else:
        keys = list(Game.model_fields)
        rows = [game.model_dump(mode="json") for game in data.games]
        labels = [key.replace("_", " ").capitalize() for key in keys]
    try:
        columns = [
            TableColumn(
                key=key,
                label=label or key,
                format=display_format([row[key] for row in rows]),
            )
            for key, label in zip(keys, labels, strict=True)
        ]
        # Validate the complete envelope before committing retained data.
        serialized(result)
        if byte_size(result) > budget.settings.tool_max_bytes:
            raise ValueError("Complete result exceeds the tool envelope limit.")
        expected = [SelectableColumn(key=c.key, label=c.label) for c in columns]
        if reference.columns != expected:
            raise ValueError("Result reference must match source columns.")
        return budget.results.retain(
            columns,
            rows,
            truncated=result.metadata.truncated,
            result_id=reference.result_id,
        )
    except ValueError as exc:
        raise AppError(
            "result_too_large", "The table result exceeds display limits.", 422, False
        ) from exc
