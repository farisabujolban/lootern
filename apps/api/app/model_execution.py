"""Bounded model attempts within one admitted execution; no tool orchestration."""

import asyncio
import json
import logging
import math
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar, cast, get_args

import httpx
from google.genai.errors import APIError
from langchain_google_genai.chat_models import (
    ChatGoogleGenerativeAIError,
    GoogleAuthenticationError,
    GoogleInvalidRequestError,
    GoogleModelNotFoundError,
    GooglePermissionDeniedError,
    GoogleRateLimitError,
)

from .contracts import AppError, ProviderStatus

logger = logging.getLogger(__name__)
T = TypeVar("T")
Path = Literal["analytical", "schema"]
FailureKind = Literal[
    "provider_http",
    "transport_connect",
    "transport_timeout",
    "attempt_deadline",
    "unknown",
]
StopReason = Literal[
    "attempts_exhausted",
    "retry_budget_exhausted",
    "insufficient_budget",
    "provider_delay",
    "backoff_budget_exhausted",
]
MAX_STAGE_ATTEMPTS = 3
MAX_RUN_RETRIES = 2
MAX_BACKOFF_SECONDS = 6
MAX_ATTEMPT_SECONDS = 25
DEADLINE_RESERVE = 0.5
ATTEMPT_GRACE = 0.25
MIN_RETRY_TIMEOUT = 5
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}
WRAPPERS = (
    ChatGoogleGenerativeAIError,
    GoogleAuthenticationError,
    GoogleInvalidRequestError,
    GoogleModelNotFoundError,
    GooglePermissionDeniedError,
    GoogleRateLimitError,
)


@dataclass(frozen=True)
class Failure:
    kind: FailureKind = "unknown"
    provider_status: ProviderStatus | None = None
    retry_after: float = 0
    blocked_hint: bool = False

    @property
    def retryable(self) -> bool:
        return self.provider_status in RETRY_STATUSES or self.kind in {
            "transport_connect",
            "transport_timeout",
            "attempt_deadline",
        }


def provider_failure(error: APIError) -> Failure:
    status = error.code
    if type(status) is not int or status not in get_args(ProviderStatus):
        return Failure()
    # Only inspect the retry header, never provider bodies or arbitrary responses.
    response = error.response
    hint = (
        response.headers.get("Retry-After")
        if isinstance(response, httpx.Response)
        else None
    )
    delay, blocked = retry_hint(hint)
    return Failure("provider_http", cast(ProviderStatus, status), delay, blocked)


def retry_hint(hint: str | None) -> tuple[float, bool]:
    if hint is None:
        return 0, False
    try:
        delay = float(hint)
    except ValueError:
        return 0, True
    if not math.isfinite(delay) or delay < 0 or delay > 4:
        return 0, True
    return delay, False


def classify(error: Exception) -> Failure:
    """Follow at most four explicit, trusted wrapper causes, with cycle protection."""
    current: BaseException | None = error
    seen: set[int] = set()
    for depth in range(5):
        if current is None or id(current) in seen:
            break
        seen.add(id(current))
        if isinstance(current, APIError):
            failure = provider_failure(current)
            # A wrapper may lack the response header preserved by its SDK cause.
            if depth < 4 and isinstance(current.__cause__, APIError):
                cause = provider_failure(current.__cause__)
                if cause.provider_status == failure.provider_status:
                    return cause
            return failure
        if not isinstance(current, WRAPPERS):
            break
        current = current.__cause__
    if isinstance(error, httpx.ConnectError):
        return Failure("transport_connect")
    if isinstance(error, (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout)):
        return Failure("transport_timeout")
    return Failure()


ERRORS: dict[int, tuple[int, str, str]] = {
    503: (503, "provider_busy", "AI is temporarily busy. Please try again."),
    504: (
        504,
        "provider_deadline_exceeded",
        "The AI provider did not finish within its deadline. Please try again.",
    ),
    408: (
        504,
        "provider_request_timeout",
        "The AI provider timed out. Please try again.",
    ),
    429: (
        429,
        "provider_rate_limited",
        "The AI provider is rate limiting requests. Please try again.",
    ),
    500: (
        502,
        "provider_unavailable",
        "The AI provider is temporarily unavailable. Please try again.",
    ),
    502: (
        502,
        "provider_unavailable",
        "The AI provider is temporarily unavailable. Please try again.",
    ),
}


def public_error(failure: Failure) -> AppError:
    status = failure.provider_status
    if status in ERRORS:
        http_status, code, message = ERRORS[cast(int, status)]
    elif status in {401, 402, 403, 404}:
        http_status, code, message = (
            503,
            "provider_configuration_error",
            "The AI provider configuration is unavailable.",
        )
    elif status is not None:
        http_status, code, message = (
            502,
            "provider_request_failed",
            "The AI provider could not process the request.",
        )
    elif failure.retryable:
        http_status, code, message = (
            502,
            "provider_unreachable",
            "The AI provider could not be reached. Please try again.",
        )
    else:
        http_status, code, message = (
            502,
            "agent_unavailable",
            "The model could not complete the request.",
        )
    return AppError(
        code, message, http_status, failure.retryable, provider_status=status
    )


async def wait_attempt(task: asyncio.Future[Any], seconds: float) -> bool:
    done, _ = await asyncio.wait({task}, timeout=seconds)
    return task in done


@dataclass
class ExecutionControl:
    path: Path
    seconds: float
    model_limit: int
    request_id: str | None = None
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    jitter: Callable[[float, float], float] = random.uniform
    wait: Callable[[asyncio.Future[Any], float], Awaitable[bool]] = wait_attempt
    run_wait: Callable[[asyncio.Future[Any], float], Awaitable[bool]] = wait_attempt
    running: bool = field(default=False, init=False)
    started: float = field(init=False)
    deadline: float = field(init=False)
    cancelled: bool = False
    expired: bool = False
    stages: int = 0
    attempts: int = 0
    retries: int = 0
    backoff: float = 0
    completed_tools: int = 0
    successful_tools: int = 0
    schema_completed: bool = False
    game_data_completed: bool = False

    def __post_init__(self) -> None:
        self.started = self.clock()
        self.deadline = self.started + self.seconds

    def timeout_error(self) -> AppError:
        return AppError(
            "execution_limit" if self.path == "analytical" else "request_timeout",
            "The application execution budget ended or was insufficient.",
            504,
            False,
        )

    def remaining(self) -> float:
        if self.cancelled:
            raise asyncio.CancelledError
        remaining = self.deadline - self.clock()
        if self.expired or remaining <= 0:
            self.expired = True
            raise self.timeout_error()
        return remaining

    def cancel(self) -> None:
        self.cancelled = True

    async def run(self, work: Callable[[], Awaitable[T]]) -> T:
        """Own the outer timer; mark expiry before cancellation and join cleanup."""
        remaining = self.remaining()
        if self.running:
            return await work()
        self.running = True
        task = asyncio.ensure_future(work())
        try:
            if not await self.run_wait(task, remaining):
                self.expired = True
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                self.event("run_deadline", "run_deadline")
                raise self.timeout_error()
            result = await task
            self.remaining()
            return result
        except asyncio.CancelledError:
            if not self.expired:
                self.cancel()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise
        finally:
            self.running = False

    def event(
        self,
        outcome: str,
        kind: str,
        *,
        attempt: int = 0,
        started: float | None = None,
        failure: Failure | None = None,
        stop: StopReason | None = None,
        delay: float = 0,
    ) -> None:
        now = self.clock()
        fields: dict[str, object] = {
            "event": "model_execution",
            "path": self.path,
            "outcome": outcome,
            "failure_kind": kind,
            "model_call_index": self.stages,
            "attempt": attempt,
            "run_attempts": self.attempts,
            "elapsed_ms": max(
                0, (now - (started if started is not None else now)) * 1000
            ),
            "run_elapsed_ms": max(0, (now - self.started) * 1000),
            "backoff_ms": delay * 1000,
            "completed_tools": self.completed_tools,
            "successful_tools": self.successful_tools,
            "schema_completed": self.schema_completed,
            "game_data_completed": self.game_data_completed,
        }
        if self.request_id is not None:
            fields["request_id"] = self.request_id
        if failure and failure.provider_status is not None:
            fields["provider_status"] = failure.provider_status
        if stop is not None:
            fields["retry_stop_reason"] = stop
        logger.info(
            "model_execution %s", json.dumps(fields), extra={"model_execution": fields}
        )

    async def pause(self, failure: Failure, attempt: int) -> None:
        delay, stop = self.retry_delay(failure, attempt)
        if stop:
            self.event(
                "retry_skipped",
                failure.kind,
                attempt=attempt,
                failure=failure,
                stop=stop,
            )
            raise public_error(failure) from None
        self.backoff += delay
        self.event(
            "retry_scheduled",
            failure.kind,
            attempt=attempt,
            failure=failure,
            delay=delay,
        )
        try:
            await self.sleep(delay)
            if self.remaining() < MIN_RETRY_TIMEOUT + DEADLINE_RESERVE:
                self.event(
                    "retry_skipped",
                    failure.kind,
                    attempt=attempt,
                    failure=failure,
                    stop="insufficient_budget",
                    delay=delay,
                )
                raise public_error(failure) from None
        except asyncio.CancelledError:
            if not self.expired:
                self.cancel()
            self.event("cancelled", "cancellation", attempt=attempt, delay=delay)
            raise
        except AppError:
            if self.expired:
                self.event("run_deadline", "run_deadline", attempt=attempt, delay=delay)
            raise

    def retry_delay(
        self, failure: Failure, attempt: int
    ) -> tuple[float, StopReason | None]:
        remaining = self.remaining()
        if attempt >= MAX_STAGE_ATTEMPTS:
            return 0, "attempts_exhausted"
        if self.retries >= MAX_RUN_RETRIES:
            return 0, "retry_budget_exhausted"
        if failure.blocked_hint:
            return 0, "provider_delay"
        cap = min(4, 2 * 2 ** (attempt - 1))
        delay = max(self.jitter(cap / 2, cap), failure.retry_after)
        if self.backoff + delay > MAX_BACKOFF_SECONDS:
            return 0, "backoff_budget_exhausted"
        if remaining < delay + MIN_RETRY_TIMEOUT + DEADLINE_RESERVE:
            return 0, "insufficient_budget"
        return delay, None


async def one_attempt(
    control: ExecutionControl,
    invoke: Callable[[int], Awaitable[T]],
    timeout: int,
) -> tuple[T | None, Failure | None]:
    task = asyncio.ensure_future(invoke(timeout))
    try:
        if not await control.wait(task, timeout + ATTEMPT_GRACE):
            # Invalidate first, then join even a provider which suppresses cancellation.
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            control.remaining()
            return None, Failure("attempt_deadline")
        result = await task
        control.remaining()
        return result, None
    except asyncio.CancelledError:
        if not control.expired:
            control.cancel()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise
    except AppError:
        raise
    except Exception as error:
        control.remaining()
        return None, classify(error)


def attempt_timeout(control: ExecutionControl, last_failure: Failure | None) -> int:
    timeout = math.floor(
        min(MAX_ATTEMPT_SECONDS, control.remaining() - DEADLINE_RESERVE)
    )
    if timeout < (1 if last_failure is None else MIN_RETRY_TIMEOUT):
        if last_failure is not None:
            control.event(
                "retry_skipped",
                last_failure.kind,
                failure=last_failure,
                stop="insufficient_budget",
            )
            raise public_error(last_failure) from None
        raise control.timeout_error()
    return timeout


async def invoke_model(
    control: ExecutionControl,
    invoke: Callable[[int], Awaitable[T]],
) -> T:
    """Retry one frozen model stage. Never append messages or dispatch tools here."""
    control.remaining()
    if control.stages >= control.model_limit:
        raise AppError(
            "execution_limit", "The model call limit was reached.", 502, False
        )
    control.stages += 1
    last_failure: Failure | None = None
    for attempt in range(1, MAX_STAGE_ATTEMPTS + 1):
        timeout = attempt_timeout(control, last_failure)

        # All counters are reserved synchronously before provider I/O.
        if control.attempts >= control.model_limit + MAX_RUN_RETRIES:
            raise AppError(
                "execution_limit", "The model call limit was reached.", 502, False
            )
        control.attempts += 1
        if attempt > 1:
            control.retries += 1
        started = control.clock()
        try:
            result, failure = await one_attempt(control, invoke, timeout)
        except asyncio.CancelledError:
            control.event("cancelled", "cancellation", attempt=attempt, started=started)
            raise
        except AppError:
            control.event(
                "run_deadline" if control.expired else "failure",
                "run_deadline" if control.expired else "unknown",
                attempt=attempt,
                started=started,
            )
            raise
        control.event(
            "failure" if failure else "success",
            failure.kind if failure else "success",
            attempt=attempt,
            started=started,
            failure=failure,
        )
        if failure is None:
            return cast(T, result)
        if not failure.retryable:
            raise public_error(failure) from None
        last_failure = failure
        await control.pause(failure, attempt)
    raise AssertionError("Unreachable attempt state")
