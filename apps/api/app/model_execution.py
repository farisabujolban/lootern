"""Request deadlines, cancellation joins, and retries of failed model calls."""

import asyncio
import math
import random
import time
from asyncio import sleep, wait_for
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal, TypeVar

import httpx
from google.genai.errors import APIError
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError

from .contracts import AppError

T = TypeVar("T")
FailureKind = Literal[
    "provider_http",
    "transport_connect",
    "transport_timeout",
    "unknown",
]
MAX_STAGE_ATTEMPTS = 3
MAX_RUN_RETRIES = 2
MAX_BACKOFF_SECONDS = 6
MAX_ATTEMPT_SECONDS = 25
DEADLINE_RESERVE = 0.5
MIN_RETRY_TIMEOUT = 5
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}


@dataclass
class ExecutionDeadline:
    """One monotonic budget through response validation and conversation commit."""

    seconds: float = 30
    timeout_error: AppError = field(
        default_factory=lambda: AppError(
            "request_timeout", "The request timed out.", 504
        )
    )
    expires_at: float = field(init=False)

    def __post_init__(self) -> None:
        self.expires_at = time.monotonic() + self.seconds

    def remaining(self) -> float:
        seconds = self.expires_at - time.monotonic()
        if seconds <= 0:
            raise self.timeout_error
        return seconds

    async def wait(self, work: Callable[[], Awaitable[T]]) -> T:
        timeout = self.remaining()
        try:
            result = await wait_for(joined(work()), timeout)
        except asyncio.TimeoutError as exc:
            raise self.timeout_error from exc
        self.remaining()
        return result


@dataclass(frozen=True)
class Failure:
    kind: FailureKind = "unknown"
    provider_status: int | None = None
    retry_after: float = 0
    blocked_hint: bool = False

    @property
    def retryable(self) -> bool:
        return self.provider_status in RETRY_STATUSES or self.kind in {
            "transport_connect",
            "transport_timeout",
        }


def provider_failure(error: APIError) -> Failure:
    status = error.code
    if type(status) is not int or not 400 <= status <= 599:
        return Failure()
    # Only inspect the retry header, never provider bodies or arbitrary responses.
    response = error.response
    hint = (
        response.headers.get("Retry-After")
        if isinstance(response, httpx.Response)
        else None
    )
    delay, blocked = retry_hint(hint)
    return Failure("provider_http", status, delay, blocked)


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
        if not isinstance(current, ChatGoogleGenerativeAIError):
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
        http_status, code, message = ERRORS[status]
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


@dataclass
class ModelRetries:
    # Shared by the model stages of one request, never by tools or submissions.
    remaining: Callable[[], float]
    timeout_error: AppError
    retries: int = 0
    backoff: float = 0

    def timeout(self) -> int:
        return math.floor(min(MAX_ATTEMPT_SECONDS, self.remaining() - DEADLINE_RESERVE))


async def joined(work: Awaitable[T]) -> T:
    """Join cancelled work, but never accept a result that swallowed cancellation."""
    task = asyncio.ensure_future(work)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise


async def invoke_model(
    retries: ModelRetries, invoke: Callable[[int], Awaitable[T]]
) -> T:
    """Retry only this invocation; the caller retains its transcript and tool work."""
    for attempt in range(1, MAX_STAGE_ATTEMPTS + 1):
        timeout = retries.timeout()
        if timeout < 1:
            raise retries.timeout_error
        try:
            result = await joined(invoke(timeout))
        except AppError:
            raise
        except Exception as error:
            retries.remaining()
            failure = classify(error)
        else:
            retries.remaining()
            return result
        if (
            not failure.retryable
            or attempt == MAX_STAGE_ATTEMPTS
            or retries.retries == MAX_RUN_RETRIES
            or failure.blocked_hint
        ):
            raise public_error(failure) from None
        cap = min(4, 2 * 2 ** (attempt - 1))
        delay = max(random.SystemRandom().uniform(cap / 2, cap), failure.retry_after)
        if (
            retries.backoff + delay > MAX_BACKOFF_SECONDS
            or retries.remaining() < delay + MIN_RETRY_TIMEOUT + DEADLINE_RESERVE
        ):
            raise public_error(failure) from None
        retries.backoff += delay
        await joined(sleep(delay))
        if retries.timeout() < MIN_RETRY_TIMEOUT:
            raise public_error(failure) from None
        retries.retries += 1
    raise AssertionError("Unreachable attempt state")
