"""Bounded display contracts and result selection; never model-generated data."""

import hashlib
import json
from typing import Literal
from uuid import uuid4

import rfc8785
from pydantic import BaseModel, ConfigDict, Field, model_validator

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

    def retain(
        self,
        columns: list[TableColumn],
        rows: list[dict[str, str | int | float | bool | None]],
        *,
        truncated: bool,
    ) -> str:
        if (
            len(self._results) >= min(self.max_results, MAX_TABLES)
            or len(rows) > self.max_rows
        ):
            raise ValueError("Request result limits exceeded.")
        result_id = str(uuid4())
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
        known = {column.key for column in available}
        if not columns or any(column.key not in known for column in columns):
            raise ValueError("Unknown result column.")
        selection = json.dumps(
            [column.model_dump() for column in columns], sort_keys=True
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

    def attachments(self) -> list[TableAttachment]:
        tables = [self.attach(key, value[0]) for key, value in self._results.items()]
        validate_table_bytes(tables, self.max_bytes)
        return tables
