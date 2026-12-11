"""Runtime contracts and generated agent schemas for the internal tools."""

from datetime import date
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .clarification import ClarificationQuestion
from .contracts import Table
from .table_attachments import MAX_TABLE_COLUMNS

PositiveId = Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]
IdList = Annotated[list[PositiveId], Field(min_length=1, max_length=100)]
CategoryName = Annotated[str, Field(min_length=1, max_length=200)]


class ToolModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SchemaInput(ToolModel):
    pass


class DocumentSearchInput(ToolModel):
    query: str = Field(min_length=1, max_length=1000)

    @field_validator("query")
    @classmethod
    def nonblank_query(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("A document query must contain text.")
        return value.strip()


class DocumentPassage(ToolModel):
    source_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    document_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    generation: str = Field(pattern=r"^[a-f0-9]{64}$")
    title: str = Field(min_length=1, max_length=200)
    page: int = Field(ge=1, le=300)
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=1200)

    @model_validator(mode="after")
    def exact_offsets(self) -> "DocumentPassage":
        if self.end - self.start != len(self.text):
            raise ValueError("Passage offsets must match its complete text.")
        return self


class DocumentData(ToolModel):
    passages: list[DocumentPassage] = Field(max_length=8)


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


ColumnKey = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")]
ResultId = Annotated[str, Field(min_length=1, max_length=100)]


class DisplayInput(ToolModel):
    result_id: ResultId
    column_keys: list[ColumnKey] = Field(min_length=1, max_length=MAX_TABLE_COLUMNS)
    title: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("column_keys")
    @classmethod
    def unique_keys(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("Column keys must be unique.")
        return value

    @field_validator("title")
    @classmethod
    def nonblank_title(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("A supplied title must contain text.")
        return value


class ClarificationInput(ToolModel):
    questions: list[ClarificationQuestion] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def bounded_questions(self) -> "ClarificationInput":
        if len({q.id for q in self.questions}) != len(self.questions):
            raise ValueError("Question IDs must be unique.")
        # Leave room for server identity, round and expiration in the 16 KiB payload.
        if len(self.model_dump_json().encode()) > 15 * 1024:
            raise ValueError("Questions exceed the questionnaire byte bound.")
        return self


class SelectableColumn(ToolModel):
    key: ColumnKey
    label: str = Field(min_length=1, max_length=200)


class TableResult(ToolModel):
    result_id: ResultId
    columns: list[SelectableColumn] = Field(min_length=1, max_length=MAX_TABLE_COLUMNS)


class DisplayData(ToolModel):
    attachment_id: str = Field(min_length=1, max_length=100)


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
    table_result: TableResult | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


Data = TypeVar("Data", SchemaData, SearchData, SqlData, DisplayData, DocumentData)


class Success(ToolModel, Generic[Data]):
    ok: Literal[True] = True
    data: Data
    metadata: Metadata

    @model_validator(mode="after")
    def row_count(self) -> "Success[Data]":
        if isinstance(self.data, (SchemaData, DisplayData)):
            if self.metadata.returned_rows is not None or self.metadata.truncated:
                raise ValueError("Schema and display metadata must be complete.")
            if self.metadata.table_result is not None:
                raise ValueError("Only query results advertise selectable columns.")
            if isinstance(self.data, DisplayData) and self.metadata.limitations:
                raise ValueError(
                    "Display acknowledgments contain no query limitations."
                )
        else:
            if isinstance(self.data, DocumentData):
                count = len(self.data.passages)
                if self.metadata.table_result is not None:
                    raise ValueError("Document passages are not selectable game rows.")
            else:
                rows = (
                    self.data.games
                    if isinstance(self.data, SearchData)
                    else self.data.rows
                )
                count = len(rows)
            if self.metadata.returned_rows != count:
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
        "document_index_unavailable",
    ]
    message: str
    retryable: bool = False


class Failure(ToolModel):
    ok: Literal[False] = False
    error: ToolError


ToolResult = (
    Success[SchemaData]
    | Success[SearchData]
    | Success[SqlData]
    | Success[DisplayData]
    | Success[DocumentData]
    | Failure
)
TOOL_INPUTS: dict[str, type[ToolModel]] = {
    "get_database_schema": SchemaInput,
    "search_games": SearchInput,
    "execute_sql": SqlInput,
    "display_table": DisplayInput,
    "search_documents": DocumentSearchInput,
}

AGENT_INPUTS: dict[str, type[BaseModel]] = {
    **TOOL_INPUTS,
    "ask_clarification": ClarificationInput,
}
