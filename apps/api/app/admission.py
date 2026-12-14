"""Process-local chat admission. No I/O or awaits occur while holding the lock."""

import math
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import Lock
from typing import cast

from pydantic import Field
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from .contracts import AppError
from .settings import ROOT


class AdmissionSettings(BaseSettings):
    model_config = SettingsConfigDict(
        frozen=True,
        extra="ignore",
        case_sensitive=True,
        populate_by_name=True,
        env_file=ROOT / ".env",
        hide_input_in_errors=True,
    )
    requests: int = Field(default=10, gt=0, validation_alias="CHAT_RATE_LIMIT_REQUESTS")
    window_seconds: int = Field(
        default=60, gt=0, validation_alias="CHAT_RATE_LIMIT_WINDOW_SECONDS"
    )
    max_runs: int = Field(default=2, gt=0, validation_alias="CHAT_MAX_CONCURRENT_RUNS")
    max_clients: int = Field(
        default=10_000, gt=0, validation_alias="CHAT_RATE_LIMIT_MAX_CLIENTS"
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
        dotenv = cast(DotEnvSettingsSource, dotenv_settings)
        # Pydantic treats None from a bare dotenv entry as missing. An empty
        # string preserves the entry so the integer validator can reject it.
        dotenv.env_vars = {
            name: "" if value is None else value
            for name, value in dotenv.env_vars.items()
        }
        return init_settings, env_settings, dotenv, file_secret_settings


class AdmissionError(AppError):
    def __init__(
        self, code: str, message: str, status: int, retry_after: int | None = None
    ) -> None:
        super().__init__(code, message, status)
        self.retry_after = retry_after


class Admission:
    def __init__(
        self, settings: AdmissionSettings, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.settings = settings
        self.clock = clock
        # Ordered by last counted attempt. Rejections never refresh timestamps.
        self.clients: OrderedDict[str, deque[float]] = OrderedDict()
        self.active_runs = 0
        self._lock = Lock()

    def check_rate(self, client: str) -> None:
        with self._lock:
            now = self.clock()
            cutoff = now - self.settings.window_seconds
            self._expire(cutoff)
            attempts = self.clients.get(client)
            if attempts is None:
                if len(self.clients) >= self.settings.max_clients:
                    raise AdmissionError(
                        "admission_capacity",
                        "Temporary request capacity is full. Please try again later.",
                        503,
                    )
                attempts = deque()
                self.clients[client] = attempts
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if len(attempts) >= self.settings.requests:
                raise AdmissionError(
                    "rate_limited",
                    "Too many requests. Please wait before trying again.",
                    429,
                    max(1, math.ceil(attempts[0] + self.settings.window_seconds - now)),
                )
            attempts.append(now)
            self.clients.move_to_end(client)

    def _expire(self, cutoff: float) -> None:
        # Bound maintenance per attempt. If any expired entries remain, the first
        # removal has already made room for a new key. Never evict active quotas.
        for _ in range(64):
            if not self.clients:
                break
            oldest = next(iter(self.clients.values()))
            if oldest[-1] > cutoff:
                break
            self.clients.popitem(last=False)

    @contextmanager
    def run_slot(self) -> Iterator[None]:
        with self._lock:
            if self.active_runs >= self.settings.max_runs:
                raise AdmissionError(
                    "concurrency_limit",
                    "The service is busy. Please try again when a run finishes.",
                    429,
                )
            self.active_runs += 1
        try:
            yield
        finally:
            with self._lock:
                self.active_runs -= 1
