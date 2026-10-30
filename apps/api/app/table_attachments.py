"""Bounded display contracts and result selection; never model-generated data."""

import hashlib
import json
from typing import Literal
from uuid import uuid4

import rfc8785
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ResultTooLargeError(ValueError):
    """A valid selection cannot fit the request presentation limits."""


MAX_TABLE_BYTES = 65536
MAX_TABLE_ROWS = 50
MAX_TABLE_COLUMNS = 32
MAX_TABLES = 8


class TableColumn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    key: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
    label: str = Field(min_length=1, max_length=200)
    format: Literal["text", "number", "boolean"] = "text"


class TableMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    query_truncated: bool


class TableAttachment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    id: str = Field(min_length=1, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    columns: list[TableColumn] = Field(min_length=1, max_length=MAX_TABLE_COLUMNS)
    rows: list[dict[str, str | int | float | bool | None]] = Field(
        max_length=MAX_TABLE_ROWS
    )
    metadata: TableMetadata

    @model_validator(mode="after")
    def validate_table_shape(self) -> "TableAttachment":
        keys = {column.key for column in self.columns}
        if len(keys) != len(self.columns) or any(set(row) != keys for row in self.rows):
            raise ValueError("Table rows must match unique column keys.")
        for column in self.columns:
            for row in self.rows:
                value = row[column.key]
                if isinstance(value, (int, float)) and abs(value) > 9007199254740991:
                    raise ValueError(
                        "Table numbers must stay within JavaScript safe numeric bounds."
                    )
                if value is not None and (
                    (column.format == "number" and type(value) not in (int, float))
                    or (column.format == "boolean" and type(value) is not bool)
                ):
                    raise ValueError("Table values must match the display format.")
        validate_table_bytes([self])
        return self


def validate_table_bytes(
    tables: list[TableAttachment], limit: int = MAX_TABLE_BYTES
) -> None:
    # RFC 8785 uses the same number/string encoding as JSON.stringify. Key
    # sorting does not affect length. Python json.dumps differs at e.g. 1e-6.
    size = len(rfc8785.dumps([table.model_dump(mode="json") for table in tables]))
    if size > limit:
        raise ValueError("Table attachments exceed the serialized byte limit.")


class ResultRegistry:
    """Owned by one ToolBudget; never placed in a conversation or model message."""

    def __init__(self, *, max_results: int, max_rows: int, max_bytes: int) -> None:
        self.max_results = max_results
        self.max_rows = max_rows
        self.max_bytes = max_bytes
        self._results: dict[
            str,
            tuple[
                list[TableColumn],
                list[dict[str, str | int | float | bool | None]],
                bool,
            ],
        ] = {}
        self._staged: dict[
            tuple[str, tuple[str, ...], str | None], TableAttachment
        ] = {}

    def retain(
        self,
        columns: list[TableColumn],
        rows: list[dict[str, str | int | float | bool | None]],
        *,
        truncated: bool,
        result_id: str | None = None,
    ) -> str:
        if (
            len(self._results) >= min(self.max_results, MAX_TABLES)
            or len(rows) > self.max_rows
        ):
            raise ValueError("Request result limits exceeded.")
        result_id = result_id or str(uuid4())
        if result_id in self._results:
            raise ValueError("Result ID is already retained.")
        # Validate and copy so later mutations cannot change the retained result.
        table = TableAttachment.model_validate(
            TableAttachment(
                id=result_id,
                columns=columns,
                rows=rows,
                metadata=TableMetadata(query_truncated=truncated),
            ).model_dump()
        )
        validate_table_bytes([table], self.max_bytes)
        self._results[result_id] = (table.columns, table.rows, truncated)
        return result_id

    def attach(
        self, result_id: str, columns: list[TableColumn], *, title: str | None = None
    ) -> TableAttachment:
        """Select unique keys from this request's result, retaining caller order."""
        if result_id not in self._results:
            raise ValueError("Unknown result ID for this request.")
        available, rows, truncated = self._results[result_id]
        known = {column.key: column for column in available}
        if not columns or any(known.get(column.key) != column for column in columns):
            raise ValueError("Unknown result column.")
        selection = json.dumps(
            {"columns": [column.model_dump() for column in columns], "title": title},
            sort_keys=True,
        )
        suffix = hashlib.sha256(selection.encode()).hexdigest()[:16]
        table = TableAttachment.model_validate(
            TableAttachment(
                id=f"{result_id}-{suffix}",
                title=title,
                columns=columns,
                rows=[
                    {column.key: row[column.key] for column in columns} for row in rows
                ],
                metadata=TableMetadata(query_truncated=truncated),
            ).model_dump()
        )
        validate_table_bytes([table], self.max_bytes)
        return table

    def select(self, result_id: str, column_keys: list[str]) -> list[TableColumn]:
        """Resolve authoritative definitions without accepting model labels/formats."""
        if result_id not in self._results:
            raise ValueError("Unknown result ID for this request.")
        available = {column.key: column for column in self._results[result_id][0]}
        if (
            not column_keys
            or len(column_keys) > MAX_TABLE_COLUMNS
            or len(set(column_keys)) != len(column_keys)
            or any(key not in available for key in column_keys)
        ):
            raise ValueError("Invalid result column selection.")
        return [available[key].model_copy() for key in column_keys]

    def stage(
        self, result_id: str, column_keys: list[str], *, title: str | None = None
    ) -> TableAttachment:
        columns = self.select(result_id, column_keys)
        identity = (result_id, tuple(column_keys), title)
        if identity in self._staged:
            return self._staged[identity].model_copy(deep=True)
        try:
            table = self.attach(result_id, columns, title=title)
            if len(self._staged) >= min(self.max_results, MAX_TABLES):
                raise ValueError("Request attachment count exceeded.")
            validate_table_bytes([*self._staged.values(), table], self.max_bytes)
        except ValueError as exc:
            raise ResultTooLargeError(
                "Table attachments exceed response limits."
            ) from exc
        self._staged[identity] = table
        return table.model_copy(deep=True)

    def snapshot(self) -> dict[str, list[dict[str, object]]]:
        """JSON data only; the live registry remains request-owned."""
        results = [
            TableAttachment(
                id=key,
                columns=columns,
                rows=rows,
                metadata=TableMetadata(query_truncated=truncated),
            ).model_dump(mode="json")
            for key, (columns, rows, truncated) in self._results.items()
        ]
        selections = [
            {
                "result_id": key[0],
                "column_keys": list(key[1]),
                "title": key[2],
                "table": table.model_dump(mode="json"),
            }
            for key, table in self._staged.items()
        ]
        return {"results": results, "selections": selections}

    def restore(self, snapshot: dict[str, list[dict[str, object]]]) -> None:
        """Restore validated source data and stable selections without database work."""
        if self._results or self._staged:
            raise ValueError("Restore requires an empty registry.")
        for raw in snapshot["results"]:
            table = TableAttachment.model_validate(raw)
            self.retain(
                table.columns,
                table.rows,
                truncated=table.metadata.query_truncated,
                result_id=table.id,
            )
        for selection in snapshot["selections"]:
            result_id = selection["result_id"]
            column_keys = selection["column_keys"]
            title = selection["title"]
            if not isinstance(result_id, str) or not isinstance(column_keys, list):
                raise ValueError("Invalid retained selection.")
            if title is not None and not isinstance(title, str):
                raise ValueError("Invalid retained title.")
            columns = self.select(result_id, column_keys)
            table = TableAttachment.model_validate(selection["table"])
            if table.columns != columns or table.title != title:
                raise ValueError("Invalid retained attachment.")
            self._staged[(result_id, tuple(column_keys), title)] = table
        self.attachments()

    def discard(self, result_id: str) -> None:
        self._results.pop(result_id, None)

    def clear(self) -> None:
        self._results.clear()
        self._staged.clear()

    def attachments(self) -> list[TableAttachment]:
        tables = [table.model_copy(deep=True) for table in self._staged.values()]
        validate_table_bytes(tables, self.max_bytes)
        return tables
