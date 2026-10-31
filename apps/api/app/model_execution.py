"""Request deadlines, cancellation joins, and retries of failed model calls."""

import asyncio
import logging
import math
import random
import time
from asyncio import sleep, wait_for
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import Lock
from typing import Literal, TypeVar
from uuid import uuid4

import httpx
from google.genai.errors import APIError
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError
from langgraph.errors import GraphBubbleUp, NodeCancelledError

from .contracts import AppError

logger = logging.getLogger(__name__)
LogValue = str | int | float | bool | None


def execution_event(event: str, **fields: LogValue) -> None:
    """Emit only caller-selected safe scalars in the application's key/value format."""
    try:
        logger.info(
            "%s %s",
            event,
            " ".join(f"{key}={value}" for key, value in fields.items()),
            extra={"event": event, **fields},
        )
    except Exception:
        # Observability must not replace an outcome or interrupt cancellation cleanup.
        return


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
AVAILABILITY_STATUSES = {408, 500, 502, 503, 504}
CIRCUIT_FAILURE_THRESHOLD = 5
CIRCUIT_COOLDOWN_SECONDS = 30
CIRCUIT_COOLDOWN_JITTER_SECONDS = 6


@dataclass(frozen=True)
class CircuitPermit:
    generation: int
    probe: bool = False


class ModelCircuitBreaker:
    """Process-local physical-attempt accounting, shared by both agent paths.

    Every state operation is synchronous under a thread lock, including when
    multiple event loops use this process. Generations discard late completions
    and prevent old retry loops from joining a recovered circuit.
    """

    def __init__(
        self,
        *,
        clock: Callable[[], float] | None = None,
        random_uniform: Callable[[float, float], float] | None = None,
    ) -> None:
        self.clock = clock or (lambda: time.monotonic())
        self.random_uniform = random_uniform or random.SystemRandom().uniform
        self.state: Literal["closed", "open", "half_open"] = "closed"
        self.failures = 0
        self.generation = 0
        self.opened_at = 0.0
        self.cooldown_seconds = float(CIRCUIT_COOLDOWN_SECONDS)
        self.lock = Lock()

    def transition(
        self, state: Literal["closed", "open", "half_open"], reason: str
    ) -> None:
        previous = self.state
        self.state = state
        self.generation += 1
        if state == "open":
            self.opened_at = self.clock()
            # Sample once per opening, independently of previous probe outcomes.
            self.cooldown_seconds = self.random_uniform(
                CIRCUIT_COOLDOWN_SECONDS - CIRCUIT_COOLDOWN_JITTER_SECONDS,
                CIRCUIT_COOLDOWN_SECONDS + CIRCUIT_COOLDOWN_JITTER_SECONDS,
            )
        execution_event(
            "model_circuit_transition",
            previous_state=previous,
            state=state,
            reason=reason,
            qualifying_failures=self.failures,
        )

    def reject(self, reason: str) -> None:
        execution_event("model_circuit_rejected", state=self.state, reason=reason)
        raise AppError(
            "model_temporarily_unavailable",
            "AI chat is temporarily unavailable. Please try again shortly.",
            503,
            True,
        )

    def acquire(self, generation: int | None = None) -> CircuitPermit:
        with self.lock:
            if generation is not None and generation != self.generation:
                self.reject("stale_retry")
            if self.state == "open":
                if self.clock() - self.opened_at < self.cooldown_seconds:
                    self.reject("cooldown")
                self.transition("half_open", "cooldown_elapsed")
                return CircuitPermit(self.generation, probe=True)
            if self.state == "half_open":
                self.reject("probe_in_flight")
            return CircuitPermit(self.generation)

    def check_retry(self, permit: CircuitPermit) -> None:
        """Refuse before scheduling backoff as well as before the next attempt."""
        with self.lock:
            if self.state != "closed" or permit.generation != self.generation:
                self.reject("retry_blocked")

    def complete(
        self,
        permit: CircuitPermit,
        outcome: Literal["success", "failure", "excluded"],
    ) -> None:
        with self.lock:
            if permit.generation != self.generation:
                return
            if permit.probe:
                if outcome == "success":
                    self.failures = 0
                    self.transition("closed", "probe_succeeded")
                else:
                    # Cancellation/excluded outcomes release the single reservation
                    # and wait a fresh cooldown without counting an outage failure.
                    self.transition("open", "probe_" + outcome)
            elif outcome == "success":
                self.failures = 0
            elif outcome == "failure":
                self.failures += 1
                if self.failures >= CIRCUIT_FAILURE_THRESHOLD:
                    self.transition("open", "failure_threshold")


MODEL_CIRCUIT = ModelCircuitBreaker()


@dataclass
class ExecutionDeadline:
    """One monotonic budget through response validation and conversation commit."""

    seconds: float = 30
    timeout_error: AppError = field(
        default_factory=lambda: AppError(
            "request_timeout", "The request timed out.", 504
        )
    )
    request_id: str = field(default_factory=lambda: str(uuid4()))
    path: Literal["schema", "analytical"] = "schema"
    expires_at: float = field(init=False)
    started_at: float = field(init=False)
    terminal_events: set[str] = field(default_factory=set, init=False)

    def __post_init__(self) -> None:
        self.started_at = time.monotonic()
        self.expires_at = self.started_at + self.seconds

    def terminal(self, event: str) -> None:
        if event in self.terminal_events:
            return
        self.terminal_events.add(event)
        now = time.monotonic()
        execution_event(
            event,
            request_id=self.request_id,
            path=self.path,
            duration_ms=max(0, (now - self.started_at) * 1000),
            remaining_budget_ms=max(0, (self.expires_at - now) * 1000),
        )

    @contextmanager
    def observe(self) -> Iterator[None]:
        try:
            yield
        except asyncio.CancelledError:
            self.terminal("execution_cancelled")
            raise
        except AppError as error:
            if error.code == self.timeout_error.code and error.status == 504:
                self.terminal("execution_deadline_expired")
            raise

    def remaining(self) -> float:
        seconds = self.expires_at - time.monotonic()
        if seconds <= 0:
            self.terminal("execution_deadline_expired")
            raise self.timeout_error
        return seconds

    async def wait(self, work: Callable[[], Awaitable[T]]) -> T:
        timeout = self.remaining()
        try:
            result = await wait_for(joined(work()), timeout)
        except asyncio.TimeoutError as exc:
            self.terminal("execution_deadline_expired")
            raise self.timeout_error from exc
        except NodeCancelledError as exc:
            self.terminal("execution_cancelled")
            raise asyncio.CancelledError from exc
        except asyncio.CancelledError:
            self.terminal("execution_cancelled")
            raise
        self.remaining()
        return result


@dataclass(frozen=True)
class Failure:
    kind: FailureKind = "unknown"
    provider_status: int | None = None
    retry_after: float = 0
    blocked_hint: bool = False

    @property
    def availability_failure(self) -> bool:
        # 429 includes caller/model rate budgets and exhausted quota. Neither is
        # evidence of provider availability; retain its separate retry policy.
        return self.provider_status in AVAILABILITY_STATUSES or self.kind in {
            "transport_connect",
            "transport_timeout",
        }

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
    request_id: str = field(default_factory=lambda: str(uuid4()))
    path: Literal["schema", "analytical"] = "schema"
    stage: int = 0
    attempt: int = 0
    attempt_started: float = 0
    observed_expires_at: float | None = None
    phase: Literal["model", "backoff"] = "model"
    circuit: ModelCircuitBreaker = field(default_factory=lambda: MODEL_CIRCUIT)

    def budget_remaining(self) -> float:
        try:
            seconds = self.remaining()
        except AppError:
            self.observed_expires_at = time.monotonic()
            raise
        self.observed_expires_at = time.monotonic() + seconds
        return seconds

    def event(self, event: str, **fields: LogValue) -> None:
        now = time.monotonic()
        execution_event(
            event,
            request_id=self.request_id,
            path=self.path,
            model_stage=self.stage,
            physical_attempt=self.attempt,
            shared_retry_count=self.retries,
            duration_ms=max(0, (now - self.attempt_started) * 1000),
            remaining_budget_ms=(
                max(0, (self.observed_expires_at - now) * 1000)
                if self.observed_expires_at is not None
                else None
            ),
            **fields,
        )

    def retry_stop(
        self, failure: Failure, reason: str, *, exhausted: bool = False
    ) -> None:
        self.event(
            "model_retry_exhausted" if exhausted else "model_retry_refused",
            failure_kind=failure.kind,
            provider_status=failure.provider_status,
            reason=reason,
        )

    def stopped(self, failure: Failure, attempt: int) -> bool:
        if not failure.retryable:
            self.retry_stop(failure, "nonretryable")
        elif attempt == MAX_STAGE_ATTEMPTS:
            self.retry_stop(failure, "attempt_limit", exhausted=True)
        elif self.retries == MAX_RUN_RETRIES:
            self.retry_stop(failure, "shared_retry_limit", exhausted=True)
        elif failure.blocked_hint:
            self.retry_stop(failure, "retry_hint")
        else:
            return False
        return True

    def check_circuit_retry(self, permit: CircuitPermit, failure: Failure) -> None:
        if permit.probe:
            self.retry_stop(failure, "half_open_probe")
            if failure.availability_failure:
                self.circuit.check_retry(permit)
            raise public_error(failure) from None
        self.circuit.check_retry(permit)

    def start_attempt(self, attempt: int, timeout: int) -> None:
        if attempt > 1:
            self.retries += 1
        self.attempt = attempt
        self.phase = "model"
        self.attempt_started = time.monotonic()
        self.event("model_attempt_started", timeout_seconds=timeout)

    def timeout(self) -> int:
        return math.floor(
            min(MAX_ATTEMPT_SECONDS, self.budget_remaining() - DEADLINE_RESERVE)
        )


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
    retries.stage += 1
    retries.attempt = 0
    retries.phase = "model"
    retries.attempt_started = time.monotonic()
    try:
        return await run_model_stage(retries, invoke)
    except asyncio.CancelledError:
        retries.event("model_stage_cancelled", phase=retries.phase)
        raise
    except AppError as error:
        if error.code == retries.timeout_error.code and error.status == 504:
            retries.event("model_deadline_expired")
        raise


def propagate_interrupt(error: Exception) -> None:
    if isinstance(error, GraphBubbleUp):
        raise error


async def run_model_stage(
    retries: ModelRetries, invoke: Callable[[int], Awaitable[T]]
) -> T:
    generation: int | None = None
    for attempt in range(1, MAX_STAGE_ATTEMPTS + 1):
        timeout = retries.timeout()
        if timeout < 1:
            raise retries.timeout_error
        permit = retries.circuit.acquire(generation)
        generation = permit.generation
        outcome: Literal["success", "failure", "excluded"] = "excluded"
        retries.start_attempt(attempt, timeout)
        try:
            result = await joined(invoke(timeout))
        except AppError:
            retries.event("model_attempt_failed", failure_kind="local")
            retries.event(
                "model_retry_refused", failure_kind="local", reason="local_error"
            )
            raise
        except Exception as error:
            propagate_interrupt(error)
            failure = classify(error)
            outcome = "failure" if failure.availability_failure else "excluded"
            retries.budget_remaining()
            retries.event(
                "model_attempt_failed",
                failure_kind=failure.kind,
                provider_status=failure.provider_status,
            )
        else:
            retries.budget_remaining()
            retries.event("model_attempt_succeeded")
            outcome = "success"
            return result
        finally:
            retries.circuit.complete(permit, outcome)
        retries.check_circuit_retry(permit, failure)
        if retries.stopped(failure, attempt):
            raise public_error(failure) from None
        cap = min(4, 2 * 2 ** (attempt - 1))
        delay = max(random.SystemRandom().uniform(cap / 2, cap), failure.retry_after)
        if retries.backoff + delay > MAX_BACKOFF_SECONDS:
            retries.retry_stop(failure, "backoff_limit")
            raise public_error(failure) from None
        if retries.budget_remaining() < delay + MIN_RETRY_TIMEOUT + DEADLINE_RESERVE:
            retries.retry_stop(failure, "remaining_budget")
            raise public_error(failure) from None
        retries.backoff += delay
        retries.phase = "backoff"
        retries.event(
            "model_retry_scheduled",
            failure_kind=failure.kind,
            provider_status=failure.provider_status,
            backoff_delay_ms=delay * 1000,
        )
        await joined(sleep(delay))
        retries.circuit.check_retry(permit)
        if retries.timeout() < MIN_RETRY_TIMEOUT:
            retries.retry_stop(failure, "remaining_budget_after_backoff")
            raise public_error(failure) from None
    raise AssertionError("Unreachable attempt state")
