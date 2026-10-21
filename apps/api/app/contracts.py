from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LIMITATION = (
    "Schema inspection only; game data and catalog completeness are not checked."
)


class ChatRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        json_schema_extra={
            "example": {
                "message": "What tables and columns are available?",
                "history": [],
            }
        },
    )
    message: str = Field(min_length=1, max_length=4000)
    history: list[dict[str, object]] = Field(default_factory=list, max_length=0)

    @field_validator("message")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message must contain text.")
        return value.strip()


class ChatResponse(BaseModel):
    request_id: str
    answer: str = Field(min_length=1, max_length=12000)
    limitations: list[str]


class ErrorDetail(BaseModel):
    code: str
    message: str
    retryable: bool


class ApiError(BaseModel):
    request_id: str
    error: ErrorDetail


class Column(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str
    data_type: str
    nullable: bool
    meaning: str = ""


ConstraintKind = Literal["primary_key", "foreign_key", "unique", "check"]


class Constraint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str
    kind: ConstraintKind
    definition: str


class Table(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str
    columns: list[Column]
    constraints: list[Constraint]
    meaning: str = ""


class SchemaResult(BaseModel):
    tables: list[Table]
    limitations: list[str] = Field(default_factory=lambda: [LIMITATION])


class AppError(Exception):
    def __init__(
        self, code: str, message: str, status: int = 503, retryable: bool = True
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retryable = retryable
