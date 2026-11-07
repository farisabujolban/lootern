from collections.abc import Mapping
from pathlib import Path
from typing import TypedDict, cast

from pydantic import (
    AliasChoices,
    Field,
    SecretStr,
    ValidationInfo,
    field_validator,
)
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)
from pydantic_settings.sources import EnvSettingsSource

from .conversations import MemoryLimits

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MODEL = "gemini-3.5-flash-lite"


class ConnectionOptions(TypedDict):
    host: str
    port: int
    dbname: str
    user: str
    password: str
    connect_timeout: int
    application_name: str


class _ApplicationSource(DotEnvSettingsSource):
    def _load_env_vars(self) -> Mapping[str, str | None]:
        # Merge sources before AliasChoices resolves the provider key. Otherwise a
        # process GEMINI_API_KEY would incorrectly outrank a dotenv GOOGLE_API_KEY.
        values = {
            **super()._load_env_vars(),
            **EnvSettingsSource(self.settings_cls, case_sensitive=True).env_vars,
        }
        # A bare dotenv entry overrides lower sources just like an empty value.
        # Keep the existing uppercase-only environment names. Python field names
        # remain available to explicit constructors, not to dotenv or the shell.
        values = {name: value or "" for name, value in values.items() if name.isupper()}
        if not values.get("GOOGLE_API_KEY"):
            values.pop("GOOGLE_API_KEY", None)
        return values


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        frozen=True,
        extra="ignore",
        case_sensitive=True,
        populate_by_name=True,
        hide_input_in_errors=True,
        env_file_encoding="utf-8",
    )

    owner_password: SecretStr = Field(
        default=SecretStr(""), validation_alias="POSTGRES_PASSWORD", repr=False
    )
    reader_password: SecretStr = Field(
        default=SecretStr(""), validation_alias="LOOTERN_READER_PASSWORD", repr=False
    )
    api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("GOOGLE_API_KEY", "GEMINI_API_KEY"),
        repr=False,
    )
    host: str = Field(default="127.0.0.1", validation_alias="POSTGRES_HOST")
    port: int = Field(default=5433, ge=1, le=65535, validation_alias="POSTGRES_PORT")
    database: str = Field(default="steam", min_length=1, validation_alias="POSTGRES_DB")
    owner_user: str = Field(
        default="steamdev", min_length=1, validation_alias="POSTGRES_USER"
    )
    reader_user: str = Field(
        default="lootern_reader", min_length=1, validation_alias="LOOTERN_READER_USER"
    )
    model: str = Field(default=DEFAULT_MODEL, validation_alias="GEMINI_MODEL")

    conversation_memory: bool = Field(
        default=False, validation_alias="LOOTERN_CONVERSATION_MEMORY"
    )

    memory_idle_seconds: float = Field(
        default=1800, gt=0, le=1800, validation_alias="MEMORY_IDLE_SECONDS"
    )
    memory_lifetime_seconds: float = Field(
        default=28800, gt=0, le=28800, validation_alias="MEMORY_LIFETIME_SECONDS"
    )
    memory_max_conversations: int = Field(
        default=64, ge=1, le=64, validation_alias="MEMORY_MAX_CONVERSATIONS"
    )
    memory_max_turns: int = Field(
        default=10, ge=1, le=10, validation_alias="MEMORY_MAX_TURNS"
    )
    memory_context_chars: int = Field(
        default=20000, ge=1, le=20000, validation_alias="MEMORY_CONTEXT_CHARS"
    )
    memory_display_bytes: int = Field(
        default=262144, ge=1024, le=262144, validation_alias="MEMORY_DISPLAY_BYTES"
    )
    memory_checkpoint_bytes: int = Field(
        default=33554432,
        ge=1024,
        le=33554432,
        validation_alias="MEMORY_CHECKPOINT_BYTES",
    )
    memory_sweep_seconds: float = Field(
        default=60, gt=0, le=60, validation_alias="MEMORY_SWEEP_SECONDS"
    )

    def memory_limits(self) -> MemoryLimits:
        return MemoryLimits(
            idle_seconds=self.memory_idle_seconds,
            lifetime_seconds=self.memory_lifetime_seconds,
            max_conversations=self.memory_max_conversations,
            max_turns=self.memory_max_turns,
            context_chars=self.memory_context_chars,
            display_bytes=self.memory_display_bytes,
            checkpoint_bytes=self.memory_checkpoint_bytes,
            sweep_seconds=self.memory_sweep_seconds,
        )

    analytical_tools: bool = Field(
        default=False, validation_alias="LOOTERN_ANALYTICAL_TOOLS"
    )
    document_rag: bool = Field(default=False, validation_alias="LOOTERN_DOCUMENT_RAG")

    clarification_enabled: bool = Field(
        default=False, validation_alias="LOOTERN_CLARIFICATION_ENABLED"
    )
    agent_tool_calls: int = Field(
        default=8, ge=1, le=8, validation_alias="AGENT_TOOL_CALLS"
    )
    agent_model_calls: int = Field(
        default=10, ge=1, le=10, validation_alias="AGENT_MODEL_CALLS"
    )
    agent_timeout_seconds: float = Field(
        default=60, gt=0, le=60, validation_alias="AGENT_TIMEOUT_SECONDS"
    )
    statement_timeout_seconds: float = Field(
        default=5, gt=0, le=5, validation_alias="TOOL_STATEMENT_TIMEOUT_SECONDS"
    )
    tool_max_rows: int = Field(
        default=50, ge=1, le=50, validation_alias="TOOL_MAX_ROWS"
    )
    tool_max_bytes: int = Field(
        default=65536, ge=1024, le=65536, validation_alias="TOOL_MAX_BYTES"
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            _ApplicationSource(
                settings_cls,
                env_file=ROOT / ".env",
            ),
        )

    @field_validator("reader_password")
    @classmethod
    def require_reader(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value():
            raise ValueError(
                "Missing LOOTERN_READER_PASSWORD; run pnpm db:setup first."
            )
        return value

    @field_validator("host", "model", mode="before")
    @classmethod
    def default_blank_values(cls, value: object, info: ValidationInfo) -> object:
        if not value:
            return "127.0.0.1" if info.field_name == "host" else DEFAULT_MODEL
        return value

    @field_validator("port", mode="before")
    @classmethod
    def parse_port(cls, value: object) -> int:
        # Keep int() semantics, including whitespace, and never echo invalid input.
        try:
            return int(cast(str, value))
        except (TypeError, ValueError):
            raise ValueError("POSTGRES_PORT must be an integer.") from None

    @classmethod
    def load(cls) -> "Settings":
        return cls()

    def connection_options(self, *, maintenance: bool = False) -> ConnectionOptions:
        if maintenance and not self.owner_password.get_secret_value():
            raise ValueError(
                "Maintenance credentials are required for database changes."
            )
        return {
            "host": self.host,
            "port": self.port,
            "dbname": self.database,
            "user": self.owner_user if maintenance else self.reader_user,
            "password": (
                self.owner_password if maintenance else self.reader_password
            ).get_secret_value(),
            "connect_timeout": 5,
            "application_name": "lootern",
        }
