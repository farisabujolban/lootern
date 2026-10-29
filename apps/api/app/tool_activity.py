"""Bounded presentation records from actual tool results, without raw rows or diagnostics."""

import json
from typing import Any, Literal

from .contracts import ToolActivity
from .tool_contracts import SearchInput, SqlInput


def describe_tool_activity(
    name: str, arguments: dict[str, Any], result: dict[str, Any]
) -> ToolActivity:
    public_name: Literal[
        "get_database_schema",
        "search_games",
        "execute_sql",
        "display_table",
        "unknown_tool",
    ]
    if name == "get_database_schema":
        public_name = "get_database_schema"
    elif name == "search_games":
        public_name = "search_games"
    elif name == "execute_sql":
        public_name = "execute_sql"
    elif name == "display_table":
        public_name = "display_table"
    else:
        public_name = "unknown_tool"
    if not result["ok"]:
        return ToolActivity(
            name=public_name,
            status="error",
            summary="Tool did not complete successfully",
            details=f"Error code: {result['error']['code']}",
        )
    if name == "get_database_schema":
        tables = result["data"]["tables"]
        summary = f"Inspected {len(tables)} tables"
        details = "\n".join(table["name"] for table in tables)
    elif name == "display_table":
        summary = "Selected a table for the answer"
        details = ""
    else:
        count = result["metadata"]["returned_rows"]
        summary = f"Returned {count} rows"
        if result["metadata"]["truncated"]:
            summary += " (results truncated)"
        if name == "execute_sql":
            details = SqlInput.model_validate(arguments).query
        else:
            details = json.dumps(
                SearchInput.model_validate(arguments).model_dump(
                    mode="json", exclude_none=True
                ),
                indent=2,
            )
    return ToolActivity(
        name=public_name, status="success", summary=summary, details=details[:20000]
    )
