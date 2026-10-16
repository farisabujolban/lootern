import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict

from dotenv import dotenv_values
from pydantic import SecretStr

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "experiments" / "integration-poc"
DEFAULT_MODEL = "gemini-3.5-flash-lite"


class ConnectionOptions(TypedDict):
    host: str
    port: int
    dbname: str
    user: str
    password: str
    connect_timeout: int
    application_name: str


@dataclass(frozen=True)
class Settings:
    owner_password: SecretStr = field(repr=False)
    reader_password: SecretStr = field(repr=False)
    api_key: SecretStr = field(default_factory=lambda: SecretStr(""), repr=False)
    host: str = "127.0.0.1"
    port: int = 5443
    database: str = "lootern_poc"
    model: str = DEFAULT_MODEL

    @classmethod
    def load(cls) -> "Settings":
        values = {**dotenv_values(ROOT / ".env"), **dotenv_values(FIXTURE / ".env")}
        values.update(os.environ)
        reader_password = values.get("POC_READER_PASSWORD")
        if not reader_password:
            raise ValueError("Missing POC_READER_PASSWORD; run pnpm db:setup first.")
        port_value = values.get("POC_DB_PORT", "5443")
        if port_value is None:
            raise ValueError("POC_DB_PORT must have a value.")
        port = int(port_value)
        if not 1 <= port <= 65535:
            raise ValueError("POC_DB_PORT must be between 1 and 65535.")
        return cls(
            owner_password=SecretStr(values.get("POC_DB_PASSWORD") or ""),
            reader_password=SecretStr(reader_password),
            api_key=SecretStr(
                values.get("GOOGLE_API_KEY") or values.get("GEMINI_API_KEY") or ""
            ),
            host=values.get("POC_DB_HOST") or "127.0.0.1",
            port=port,
            model=values.get("GEMINI_MODEL") or DEFAULT_MODEL,
        )

    def connection_options(self, *, maintenance: bool = False) -> ConnectionOptions:
        if self.database != "lootern_poc" and not self.database.startswith(
            "lootern_poc_test_"
        ):
            raise ValueError("Refusing a database outside the proof of concept.")
        if maintenance and not self.owner_password.get_secret_value():
            raise ValueError(
                "Maintenance credentials are required for database changes."
            )
        return {
            "host": self.host,
            "port": self.port,
            "dbname": self.database,
            "user": "lootern_poc_owner" if maintenance else "lootern_poc_reader",
            "password": (
                self.owner_password if maintenance else self.reader_password
            ).get_secret_value(),
            "connect_timeout": 5,
            "application_name": "lootern-poc",
        }
