from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .clarification import AttemptView, SubmissionOutcome
from .table_attachments import TableAttachment, validate_table_bytes

LIMITATION = (
    "Schema inspection only; game data and catalog completeness are not checked."
)


ThinkingLevel = Literal["minimal", "low", "medium", "high"]
DEFAULT_THINKING_LEVEL: ThinkingLevel = "low"


class BaseChatRequest(BaseModel):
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
    thinking_level: ThinkingLevel = DEFAULT_THINKING_LEVEL

    @field_validator("message")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message must contain text.")
        return value.strip()


CONVERSATION_FIELDS = ("conversation_id", "submission_id", "expected_revision")


def stateless_schema(schema: dict[str, Any]) -> None:
    for name in CONVERSATION_FIELDS:
        schema["properties"][name] = False


class StatelessChatRequest(BaseChatRequest):
    model_config = ConfigDict(json_schema_extra=stateless_schema)

    @model_validator(mode="before")
    @classmethod
    def omitted_conversation_fields(cls, value: Any) -> Any:
        if isinstance(value, dict) and any(
            name in value for name in CONVERSATION_FIELDS
        ):
            raise ValueError("Conversation fields must be supplied together.")
        return value

    conversation_id: None = None
    submission_id: None = None
    expected_revision: None = None


class ConversationChatRequest(BaseChatRequest):
    supports_clarification: bool = False
    conversation_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    submission_id: str = Field(
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )
    expected_revision: int = Field(ge=0)


ChatRequest = StatelessChatRequest | ConversationChatRequest


class ToolActivity(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: Literal[
        "get_database_schema",
        "search_games",
        "search_documents",
        "execute_sql",
        "display_table",
        "unknown_tool",
    ]
    status: Literal["success", "error"]
    summary: str = Field(min_length=1, max_length=300)
    details: str = Field(default="", max_length=20000)


class ChatResponse(BaseModel):
    request_id: str
    conversation_id: str | None = None
    submission_id: str | None = None
    revision: int | None = Field(default=None, ge=1)
    question_at: str | None = None
    answer_at: str | None = None
    context_truncated: bool | None = None
    retained_from_revision: int | None = Field(default=None, ge=1)
    answer: str = Field(min_length=1, max_length=12000)
    limitations: list[str]
    tool_calls: list[ToolActivity] = Field(default_factory=list, max_length=8)

    tables: list[TableAttachment] = Field(default_factory=list, max_length=8)

    @field_validator("tables")
    @classmethod
    def bounded_tables(cls, value: list[TableAttachment]) -> list[TableAttachment]:
        # Revalidate nested mutable models at the final publication boundary.
        tables = [TableAttachment.model_validate(table.model_dump()) for table in value]
        if len({table.id for table in tables}) != len(tables):
            raise ValueError("Attachment IDs must be unique.")
        validate_table_bytes(tables)
        return tables


class ConversationTurn(ChatResponse):
    conversation_id: str
    submission_id: str
    revision: int = Field(ge=1)
    question_at: str
    answer_at: str
    message: str = Field(min_length=1, max_length=4000)


class ConversationSnapshot(BaseModel):
    conversation_id: str
    revision: int = Field(ge=0)
    expires_at: str
    turns: list[ConversationTurn] = Field(max_length=10)
    attempt: AttemptView | None = None
    outcomes: list[SubmissionOutcome] = Field(default_factory=list, max_length=32)
    context_truncated: bool
    retained_from_revision: int = Field(ge=1)


class ClarificationResponse(BaseModel):
    request_id: str
    conversation_id: str
    submission_id: str
    revision: int
    snapshot: ConversationSnapshot


class ConversationCreated(ConversationSnapshot):
    capability: str


class CreateConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorDetail(BaseModel):
    code: str
    message: str
    retryable: bool
    provider_status: int | None = Field(
        default=None,
        strict=True,
        ge=400,
        le=599,
        description="Validated provider HTTP error status, distinct from the API response status.",
    )


class ApiError(BaseModel):
    current_revision: int | None = None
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
        self,
        code: str,
        message: str,
        status: int = 503,
        retryable: bool = True,
        *,
        provider_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.request_id: str | None = None
        self.current_revision: int | None = None
        self.code = code
        self.message = message
        self.status = status
        self.retryable = retryable
        self.provider_status = provider_status
