"""Runtime contracts and generated agent schemas for the internal tools."""

from datetime import date
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .contracts import Table

PositiveId = Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]
IdList = Annotated[list[PositiveId], Field(min_length=1, max_length=100)]
CategoryName = Annotated[str, Field(min_length=1, max_length=200)]


class ToolModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SchemaInput(ToolModel):
    pass


class SearchFilters(ToolModel):
    appids: IdList | None = None
    genre_ids: IdList | None = None
    tag_ids: IdList | None = None
    developer_ids: IdList | None = None
    publisher_ids: IdList | None = None
    category_names: list[CategoryName] | None = Field(
        default=None, min_length=1, max_length=100
    )
    windows: bool | None = None
    mac: bool | None = None
    linux: bool | None = None
    released_from: date | None = None
    released_to: date | None = None
    sort_by: Literal["title", "release_date", "appid"] = "title"
    sort_direction: Literal["asc", "desc"] = "asc"

    @field_validator("released_from", "released_to", mode="before")
    @classmethod
    def calendar_date(cls, value: object) -> object:
        if isinstance(value, str):
            parsed = date.fromisoformat(value)
            if parsed.isoformat() != value:
                raise ValueError("Use an ISO calendar date.")
            return parsed
        return value

    @field_validator("category_names")
    @classmethod
    def categories(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        names = [name.strip() for name in value]
        if not all(names):
            raise ValueError("Category names must contain text.")
        return list(dict.fromkeys(names))

    @field_validator("appids", "genre_ids", "tag_ids", "developer_ids", "publisher_ids")
    @classmethod
    def unique_ids(cls, value: list[int] | None) -> list[int] | None:
        return list(dict.fromkeys(value)) if value is not None else None

    @model_validator(mode="after")
    def date_range(self) -> "SearchFilters":
        if self.released_from and self.released_to:
            if self.released_from > self.released_to:
                raise ValueError("Release date bounds are reversed.")
        return self


class SearchInput(ToolModel):
    keywords: str | None = Field(None, max_length=200)
    filters: SearchFilters = Field(default_factory=lambda: SearchFilters())

    @field_validator("keywords")
    @classmethod
    def trim_keywords(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class SqlInput(ToolModel):
    query: str = Field(min_length=1, max_length=16384)

    @field_validator("query")
    @classmethod
    def bounded_query(cls, value: str) -> str:
        if not value.strip() or len(value.encode("utf-8")) > 16384 or "\x00" in value:
            raise ValueError("SQL must contain text within the 16 KiB input bound.")
        return value


class Game(ToolModel):
    appid: int
    title: str
    release_date: date | None
    windows: bool | None
    mac: bool | None
    linux: bool | None


class SchemaData(ToolModel):
    tables: list[Table]


class SearchData(ToolModel):
    games: list[Game]


class SqlColumn(ToolModel):
    name: str
    data_type: str


Cell = str | int | float | bool | None


class SqlData(ToolModel):
    """Ordered cells retain duplicate labels. Dates use ISO; decimals use strings."""

    columns: list[SqlColumn]
    rows: list[list[Cell]]

    @model_validator(mode="after")
    def row_width(self) -> "SqlData":
        if any(len(row) != len(self.columns) for row in self.rows):
            raise ValueError("SQL cell arrays must match the ordered columns.")
        return self


class Metadata(ToolModel):
    returned_rows: int | None = Field(ge=0)
    truncated: bool = False
    limitations: list[str] = Field(default_factory=list)


Data = TypeVar("Data", SchemaData, SearchData, SqlData)


class Success(ToolModel, Generic[Data]):
    ok: Literal[True] = True
    data: Data
    metadata: Metadata

    @model_validator(mode="after")
    def row_count(self) -> "Success[Data]":
        if isinstance(self.data, SchemaData):
            if self.metadata.returned_rows is not None or self.metadata.truncated:
                raise ValueError("Schema metadata must be complete.")
        else:
            rows = (
                self.data.games if isinstance(self.data, SearchData) else self.data.rows
            )
            if self.metadata.returned_rows != len(rows):
                raise ValueError("Returned row count must match data.")
        return self


class ToolError(ToolModel):
    code: Literal[
        "invalid_arguments",
        "schema_unavailable",
        "schema_required",
        "sql_rejected",
        "query_error",
        "database_timeout",
        "result_too_large",
        "database_unavailable",
    ]
    message: str
    retryable: bool = False


class Failure(ToolModel):
    ok: Literal[False] = False
    error: ToolError


ToolResult = Success[SchemaData] | Success[SearchData] | Success[SqlData] | Failure
TOOL_INPUTS: dict[str, type[ToolModel]] = {
    "get_database_schema": SchemaInput,
    "search_games": SearchInput,
    "execute_sql": SqlInput,
}
