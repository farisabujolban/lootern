"""Process-local conversations with private, atomic turn publication."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from threading import RLock
from typing import TYPE_CHECKING, Any, Literal, TypedDict, cast
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import ChannelVersions, Checkpoint, CheckpointMetadata
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from pydantic import Field

from .clarification import (
    AttemptStatus,
    AttemptView,
    CancelClarification,
    ClarificationPause,
    Continuation,
    PendingClarification,
    QuestionAnswer,
    RemainingBudgets,
    StrictModel,
    SubmissionOutcome,
    SubmitClarification,
    validate_answers,
)
from .contracts import (
    DEFAULT_THINKING_LEVEL,
    AppError,
    ChatResponse,
    ClarificationResponse,
    ConversationSnapshot,
    ConversationTurn,
    ThinkingLevel,
)
from .model_execution import ExecutionDeadline
from .tool_contracts import ClarificationInput

if TYPE_CHECKING:
    from .analytical_agent import AnalyticalState, AnalyticalTurn

logger = logging.getLogger(__name__)


def capacity() -> AppError:
    return AppError("conversation_capacity", "Conversation memory is at capacity.", 503)


def unavailable() -> AppError:
    return AppError(
        "conversation_unavailable",
        "This conversation is no longer available.",
        404,
        False,
    )


def serialized_bytes(value: Any) -> int:
    if isinstance(value, bytes):
        return len(value)
    if isinstance(value, str):
        return len(value.encode("utf-8"))
    if isinstance(value, dict):
        return sum(serialized_bytes(k) + serialized_bytes(v) for k, v in value.items())
    if isinstance(value, (tuple, list)):
        return sum(map(serialized_bytes, value))
    return len(str(value).encode("utf-8"))


class BoundedSaver(InMemorySaver):
    """Stage every write before admitting its serialized storage delta."""

    def __init__(self, max_bytes: int = 32 * 1024 * 1024) -> None:
        super().__init__()
        self.max_bytes = max_bytes
        self.stored_bytes = 0
        self.peak_bytes = 0
        self._mutex = RLock()

    def _size(self) -> int:
        return serialized_bytes((self.storage, self.writes, self.blobs))

    def _write(self, method: str, config: RunnableConfig, *args: Any) -> Any:
        with self._mutex:
            # Stage in a separate saver so even partial writes cannot alter live state.
            staged = InMemorySaver(serde=self.serde)
            thread = config["configurable"]["thread_id"]
            staged.storage[thread] = deepcopy(self.storage[thread])
            staged.writes.update(
                {k: deepcopy(v) for k, v in self.writes.items() if k[0] == thread}
            )
            staged.blobs.update({k: v for k, v in self.blobs.items() if k[0] == thread})
            before = serialized_bytes((staged.storage, staged.writes, staged.blobs))
            result = getattr(staged, method)(config, *args)
            after = serialized_bytes((staged.storage, staged.writes, staged.blobs))
            if self._size() + after - before > self.max_bytes:
                raise capacity()
            self.storage[thread] = staged.storage[thread]
            self.writes.update(staged.writes)
            self.blobs.update(staged.blobs)
            self.stored_bytes = self._size()
            self.peak_bytes = max(self.peak_bytes, self.stored_bytes)
            return result

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return self._write("put", config, checkpoint, metadata, new_versions)  # type: ignore[no-any-return]

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self._write("put_writes", config, writes, task_id, task_path)

    def delete_thread(self, thread_id: str) -> None:
        with self._mutex:
            super().delete_thread(thread_id)
            self.stored_bytes = self._size()


@dataclass(frozen=True)
class MemoryLimits:
    idle_seconds: float = 1800
    lifetime_seconds: float = 28800
    max_conversations: int = 64
    max_turns: int = 10
    context_chars: int = 20000
    display_bytes: int = 256 * 1024
    checkpoint_bytes: int = 32 * 1024 * 1024
    sweep_seconds: float = 60
    waiting_seconds: float = 600
    max_rounds: int = 3
    attempt_bytes: int = 64 * 1024
    outcome_seconds: float = 1800
    max_outcomes: int = 32


DEFAULT_LIMITS = MemoryLimits()


class Attempt(StrictModel):
    """Private, serializable logical request and graph continuation metadata."""

    view: AttemptView
    supports_clarification: bool = False
    thinking_level: ThinkingLevel = DEFAULT_THINKING_LEVEL
    original_revision: int = Field(ge=0)
    question_at: str
    continuation: Continuation = Field(default_factory=Continuation)
    accepted_answers: dict[str, list[QuestionAnswer]] = Field(
        default_factory=dict, max_length=3
    )
    rounds: int = Field(default=0, ge=0, le=3)
    waiting_until: float | None = None
    # A lease fences publication even if a cancelled runner suppresses cancellation.
    lease: str = Field(default_factory=lambda: str(uuid4()))


@dataclass
class Receipt:
    fingerprint: str
    outcome: SubmissionOutcome
    created: float


ACTIVE = {"running", "awaiting_clarification"}


@dataclass
class Entry:
    identifier: str
    digest: bytes
    created: float
    touched: float
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    revision: int = 0
    thread: str | None = None
    pending_thread: str | None = None
    retained_bytes: int = 0
    turns: list[ConversationTurn] = field(default_factory=list)
    busy: bool = False
    attempt: Attempt | None = None
    receipts: dict[str, Receipt] = field(default_factory=dict)
    latest: tuple[str, str, int, ThinkingLevel, ChatResponse] | None = None
    failures: dict[
        str, tuple[str, int, ThinkingLevel, str, str, int, bool, str, int | None]
    ] = field(default_factory=dict)


class TurnState(TypedDict):
    turns: list[dict[str, Any]]
    message: str
    response: dict[str, Any]
    pause: dict[str, Any]


TurnRunner = Callable[
    [str, list[tuple[str, str]]], Awaitable[ChatResponse | ClarificationPause]
]


class Conversations:
    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        limits: MemoryLimits = DEFAULT_LIMITS,
        saver: BoundedSaver | None = None,
    ) -> None:
        self.clock = clock
        self.limits = limits
        self.saver = saver or BoundedSaver(limits.checkpoint_bytes)
        self.entries: dict[str, Entry] = {}
        self.cleanup_backlog: set[str] = set()
        self.tasks: set[asyncio.Task[Any]] = set()
        self.closed = False
        self._turn: ContextVar[Callable[[TurnState], Awaitable[dict[str, Any]]]] = (
            ContextVar("conversation_turn")
        )

        async def invoke_turn(state: TurnState) -> dict[str, Any]:
            return await self._turn.get()(state)

        graph = StateGraph(TurnState)
        graph.add_node("turn", invoke_turn)
        graph.add_edge(START, "turn")
        graph.add_edge("turn", END)
        self.graph = graph.compile(checkpointer=self.saver)

    async def _delete_thread(self, thread: str) -> None:
        self.cleanup_backlog.add(thread)
        await self.saver.adelete_thread(thread)
        self.cleanup_backlog.discard(thread)

    def expired(self, entry: Entry) -> bool:
        now = self.clock()
        return (
            now - entry.touched >= self.limits.idle_seconds
            or now - entry.created >= self.limits.lifetime_seconds
        )

    async def collect(self) -> None:
        for thread in list(self.cleanup_backlog):
            await self._delete_thread(thread)
        for identifier, entry in list(self.entries.items()):
            self.expire_pending(entry)
            self.prune_receipts(entry)
            if not entry.busy and self.expired(entry):
                await self.remove(identifier, entry)
        for thread in list(self.cleanup_backlog):
            await self._delete_thread(thread)

    async def remove(self, identifier: str, entry: Entry) -> None:
        # Invalidate before cleanup, retaining failed deletion in the backlog.
        if self.entries.get(identifier) is entry:
            self.entries.pop(identifier, None)
        if entry.attempt and entry.attempt.view.status in ACTIVE:
            self.finish(entry, "cancelled")
        entry.receipts.clear()
        if entry.thread:
            await self._delete_thread(entry.thread)
        for thread in list(self.cleanup_backlog):
            await self._delete_thread(thread)
        self.observe()

    async def create(self) -> dict[str, Any]:
        try:
            await self.collect()
        except Exception:
            logger.warning(
                "conversation_cleanup_failed backlog=%d", len(self.cleanup_backlog)
            )
            raise capacity() from None
        if (
            self.closed
            or self.cleanup_backlog
            or len(self.entries) >= self.limits.max_conversations
        ):
            raise capacity()
        identifier, capability = str(uuid4()), secrets.token_urlsafe(32)
        now = self.clock()
        entry = Entry(
            identifier, hashlib.sha256(capability.encode()).digest(), now, now
        )
        self.entries[identifier] = entry
        self.observe()
        return {
            **self.snapshot(identifier, entry).model_dump(mode="json"),
            "capability": capability,
        }

    async def authorize(self, identifier: str, authorization: str | None) -> Entry:
        entry = self.entries.get(identifier)
        token = (authorization or "").removeprefix("Bearer ")
        if (
            entry is None
            or not authorization
            or not authorization.startswith("Bearer ")
            or not hmac.compare_digest(
                entry.digest, hashlib.sha256(token.encode()).digest()
            )
        ):
            raise unavailable()
        if self.expired(entry):
            if not entry.busy:
                await self.remove(identifier, entry)
            raise unavailable()
        self.expire_pending(entry)
        return entry

    def snapshot(self, identifier: str, entry: Entry) -> ConversationSnapshot:
        self.expire_pending(entry)
        self.prune_receipts(entry)
        view = entry.attempt.view.model_copy(deep=True) if entry.attempt else None
        if (
            view
            and entry.attempt
            and view.status == "running"
            and entry.attempt.accepted_answers
        ):
            view.continuation_status = "active" if entry.busy else "awaiting_dispatch"
        expires = entry.created_at + timedelta(
            seconds=min(
                entry.touched - entry.created + self.limits.idle_seconds,
                self.limits.lifetime_seconds,
            )
        )
        first = entry.turns[0].revision if entry.turns else entry.revision + 1
        return ConversationSnapshot(
            conversation_id=identifier,
            revision=entry.revision,
            expires_at=expires.isoformat(),
            turns=entry.turns,
            attempt=view,
            outcomes=[receipt.outcome for receipt in entry.receipts.values()],
            context_truncated=any(t.context_truncated for t in entry.turns),
            retained_from_revision=first,
        )

    def trim(self, turns: list[ConversationTurn]) -> list[ConversationTurn]:
        turns = list(turns)
        while turns:
            turns[-1].context_truncated = any(t.context_truncated for t in turns)
            turns[-1].retained_from_revision = turns[0].revision
            display_size = (
                sum(len(t.model_dump_json().encode()) for t in turns) + len(turns) + 1
            )
            if (
                len(turns) <= self.limits.max_turns
                and sum(len(t.message) + len(t.answer) for t in turns)
                <= self.limits.context_chars
                and display_size <= self.limits.display_bytes
            ):
                return turns
            turns.pop(0)
            if turns:
                turns[-1].context_truncated = True
        return turns

    def replay_pending(
        self,
        entry: Entry,
        submission: str,
        message: str,
        revision: int,
        thinking_level: ThinkingLevel,
    ) -> ClarificationResponse | None:
        self.expire_pending(entry)
        if entry.attempt and entry.attempt.view.submission_id == submission:
            attempt = entry.attempt
            if (message, revision, thinking_level) != (
                attempt.view.message,
                attempt.original_revision,
                attempt.thinking_level,
            ):
                raise AppError(
                    "submission_conflict", "Submission identity was reused.", 409, False
                )
            if attempt.view.status in ACTIVE and attempt.rounds:
                return self.lifecycle_response_for_entry(
                    entry, submission, attempt.view.request_id
                )
        if submission in entry.receipts:
            raise AppError(
                "submission_conflict", "Submission identity was reused.", 409, False
            )
        return None

    def reserve(
        self,
        entry: Entry,
        submission: str,
        message: str,
        revision: int,
        *,
        supports_clarification: bool = False,
        thinking_level: ThinkingLevel = DEFAULT_THINKING_LEVEL,
    ) -> ChatResponse | ClarificationResponse | None:
        pending = self.replay_pending(
            entry, submission, message, revision, thinking_level
        )
        if pending is not None:
            return pending
        if entry.latest and entry.latest[0] == submission:
            _, old_message, old_revision, old_level, response = entry.latest
            if (message, revision, thinking_level) != (
                old_message,
                old_revision,
                old_level,
            ):
                raise AppError(
                    "submission_conflict", "Submission identity was reused.", 409, False
                )
            return response
        if submission in entry.failures:
            (
                old_message,
                old_revision,
                old_level,
                code,
                detail,
                status,
                retryable,
                request_id,
                provider_status,
            ) = entry.failures[submission]
            if (message, revision, thinking_level) != (
                old_message,
                old_revision,
                old_level,
            ):
                raise AppError(
                    "submission_conflict", "Submission identity was reused.", 409, False
                )
            error = AppError(
                code, detail, status, retryable, provider_status=provider_status
            )
            error.request_id = request_id
            raise error
        if entry.busy:
            raise AppError(
                "conversation_busy",
                "This conversation is busy. Refresh its snapshot.",
                409,
            )
        if entry.attempt and entry.attempt.view.status in ACTIVE:
            raise AppError(
                "clarification_pending",
                "Answer or cancel the pending clarification before submitting.",
                409,
            )
        self.check_revision(entry, revision)
        if len(entry.failures) >= 16 or self.cleanup_backlog or self.closed:
            raise capacity()
        entry.busy = True
        entry.attempt = Attempt(
            supports_clarification=supports_clarification,
            thinking_level=thinking_level,
            view=AttemptView(
                attempt_id=str(uuid4()),
                submission_id=submission,
                request_id="reserved",
                status="running",
                message=message,
            ),
            original_revision=revision,
            question_at=datetime.now(timezone.utc).isoformat(),
        )
        return None

    def transition(self, entry: Entry, status: AttemptStatus) -> None:
        attempt = entry.attempt
        if attempt:
            attempt.view.status = status
            for receipt in entry.receipts.values():
                if receipt.outcome.attempt_id == attempt.view.attempt_id:
                    receipt.outcome.status = status
            try:
                logger.info(
                    "conversation_transition request_id=%s state=%s revision=%d round=%d",
                    attempt.view.request_id,
                    status,
                    entry.revision,
                    attempt.rounds,
                    extra={
                        "event": "conversation_transition",
                        "request_id": attempt.view.request_id,
                        "state": status,
                        "revision": entry.revision,
                        "round": attempt.rounds,
                    },
                )
            except Exception:
                return  # Logging must not change an accepted transition.

    def finish(
        self, entry: Entry, status: AttemptStatus, code: str | None = None
    ) -> None:
        attempt = entry.attempt
        if not attempt or attempt.view.status not in ACTIVE:
            return
        # Legacy turns keep their original completion/failure revision semantics.
        if attempt.rounds or status in {"cancelled", "expired"}:
            entry.revision += 1
        if entry.pending_thread:
            self.cleanup_backlog.add(entry.pending_thread)
            entry.pending_thread = None
        entry.retained_bytes = 0
        attempt.lease = str(uuid4())
        attempt.view.clarification = None
        attempt.view.error_code = code
        attempt.continuation = Continuation()
        attempt.accepted_answers.clear()
        attempt.waiting_until = None
        self.transition(entry, status)

    def expire_pending(self, entry: Entry) -> None:
        attempt = entry.attempt
        if (
            attempt
            and attempt.view.status == "awaiting_clarification"
            and attempt.waiting_until is not None
            and self.clock() >= attempt.waiting_until
        ):
            self.finish(entry, "expired", "clarification_expired")

    def prune_receipts(self, entry: Entry) -> None:
        for identifier, receipt in list(entry.receipts.items()):
            active = (
                entry.attempt
                and entry.attempt.view.status in ACTIVE
                and receipt.outcome.attempt_id == entry.attempt.view.attempt_id
            )
            if (
                not active
                and self.clock() - receipt.created >= self.limits.outcome_seconds
            ):
                del entry.receipts[identifier]

    def lifecycle_response_for_entry(
        self, entry: Entry, submission: str, request_id: str
    ) -> ClarificationResponse:
        identifier = entry.identifier
        return ClarificationResponse(
            request_id=request_id,
            conversation_id=identifier,
            submission_id=submission,
            revision=entry.revision,
            snapshot=self.snapshot(identifier, entry),
        )

    def check_revision(self, entry: Entry, revision: int) -> None:
        if revision != entry.revision:
            error = AppError(
                "revision_conflict",
                "Refresh the conversation before submitting.",
                409,
                False,
            )
            error.current_revision = entry.revision
            raise error

    def check_control_entry(self, entry: Entry, identifier: str) -> None:
        if (
            identifier != entry.identifier
            or self.entries.get(entry.identifier) is not entry
        ):
            raise AppError(
                "clarification_conflict",
                "Request conversation does not match.",
                409,
                False,
            )

    def control(
        self,
        entry: Entry,
        body: SubmitClarification | CancelClarification,
        request_id: str,
    ) -> ClarificationResponse:
        """An atomic, no-await compare/validate/accept operation on the API event loop."""
        self.check_control_entry(entry, body.conversation_id)
        self.expire_pending(entry)
        self.prune_receipts(entry)
        operation: Literal["answer", "cancel"] = (
            "answer" if isinstance(body, SubmitClarification) else "cancel"
        )
        fingerprint = hashlib.sha256(
            json.dumps(
                {"operation": operation, **body.model_dump(mode="json")},
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        receipt = entry.receipts.get(body.submission_id)
        if receipt:
            if receipt.fingerprint != fingerprint:
                raise AppError(
                    "submission_conflict", "Submission identity was reused.", 409, False
                )
            return self.lifecycle_response_for_entry(
                entry, body.submission_id, request_id
            )
        if (
            (entry.latest and entry.latest[0] == body.submission_id)
            or body.submission_id in entry.failures
            or (
                entry.attempt and entry.attempt.view.submission_id == body.submission_id
            )
        ):
            raise AppError(
                "submission_conflict", "Submission identity was reused.", 409, False
            )
        self.check_revision(entry, body.expected_revision)
        attempt = entry.attempt
        pending = attempt.view.clarification if attempt else None
        if (
            not attempt
            or not pending
            or pending.id != body.clarification_id
            or attempt.view.status not in ACTIVE
        ):
            raise AppError(
                "clarification_conflict",
                "Refresh the conversation; this clarification is no longer pending.",
                409,
                False,
            )
        if isinstance(body, SubmitClarification):
            if attempt.view.status != "awaiting_clarification":
                raise AppError(
                    "clarification_conflict",
                    "Answers were already accepted. Refresh the conversation.",
                    409,
                    False,
                )
            try:
                validate_answers(pending, body.answers)
                candidate = attempt.model_copy(deep=True)
                candidate.accepted_answers[pending.id] = body.answers
                self.check_attempt_size(candidate, entry.retained_bytes)
            except ValueError as exc:
                raise AppError(
                    "invalid_clarification_answers", str(exc), 422, False
                ) from None
        if (
            self.closed
            or self.cleanup_backlog
            or len(entry.receipts) >= min(32, self.limits.max_outcomes)
        ):
            raise capacity()
        if isinstance(body, SubmitClarification):
            attempt.accepted_answers[pending.id] = [
                a.model_copy(deep=True) for a in body.answers
            ]
            attempt.waiting_until = None
            attempt.lease = str(uuid4())
            entry.revision += 1
            self.transition(entry, "running")
        else:
            self.finish(entry, "cancelled")
        entry.receipts[body.submission_id] = Receipt(
            fingerprint,
            SubmissionOutcome(
                submission_id=body.submission_id,
                original_submission_id=attempt.view.submission_id,
                attempt_id=attempt.view.attempt_id,
                operation=operation,
                accepted_revision=entry.revision,
                status=attempt.view.status,
            ),
            self.clock(),
        )
        return self.lifecycle_response_for_entry(entry, body.submission_id, request_id)

    def check_attempt_size(self, attempt: Attempt, retained_bytes: int = 0) -> None:
        if (
            len(attempt.model_dump_json().encode()) + retained_bytes
            > self.limits.attempt_bytes
        ):
            raise ValueError("Pending attempt exceeds the retained data limit.")

    def suspend(self, entry: Entry, pause: ClarificationPause, elapsed: float) -> None:
        attempt = entry.attempt
        if attempt is None:
            raise AppError(
                "attempt_invalidated", "Attempt is no longer available.", 409, False
            )
        pause = ClarificationPause.model_validate(pause.model_dump())
        if attempt.rounds >= min(3, self.limits.max_rounds):
            raise AppError(
                "clarification_limit", "Clarification round limit reached.", 422, False
            )
        graph_pause = pause.continuation.checkpoint_reference is not None
        if (
            graph_pause
            and pause.continuation.checkpoint_reference != entry.pending_thread
        ):
            raise AppError(
                "invalid_continuation",
                "Checkpoint continuation does not belong to this attempt.",
                422,
                False,
            )
        old_budget = attempt.continuation.budgets
        budget = pause.continuation.budgets
        if any(
            getattr(budget, key) > getattr(old_budget, key)
            for key in ("active_seconds", "model_calls", "tool_calls", "work_units")
        ):
            raise AppError(
                "invalid_continuation",
                "Continuation cannot increase a budget.",
                422,
                False,
            )
        if not graph_pause:
            budget.model_calls = min(budget.model_calls, old_budget.model_calls - 10)
            budget.tool_calls = min(budget.tool_calls, old_budget.tool_calls - 8)
            budget.work_units = min(budget.work_units, old_budget.work_units - 1)
        budget.active_seconds = max(
            0, min(budget.active_seconds, old_budget.active_seconds - elapsed)
        )
        if (
            budget.active_seconds <= 0
            or budget.work_units <= 0
            or budget.model_calls < (1 if graph_pause else 10)
            or budget.tool_calls < (0 if graph_pause else 8)
        ):
            raise AppError(
                "clarification_limit", "Execution work limit reached.", 422, False
            )
        pending = pause.pending or PendingClarification(
            id=str(uuid4()),
            questions=pause.questions,
            round=attempt.rounds + 1,
            expires_at=(
                entry.created_at
                + timedelta(
                    seconds=self.clock() - entry.created + self.limits.waiting_seconds
                )
            ).isoformat(),
        )
        if pending.questions != pause.questions or pending.round != attempt.rounds + 1:
            raise AppError(
                "invalid_continuation", "Questionnaire identity changed.", 422, False
            )
        candidate = deepcopy(attempt)
        candidate.view.clarification = pending
        candidate.continuation = pause.continuation
        candidate.rounds += 1
        pending_deadline = (
            entry.created
            + (
                datetime.fromisoformat(pending.expires_at) - entry.created_at
            ).total_seconds()
        )
        candidate.waiting_until = pending_deadline
        try:
            self.check_attempt_size(candidate, entry.retained_bytes)
        except ValueError:
            raise capacity() from None
        attempt.view.clarification = pending
        attempt.continuation = pause.continuation
        attempt.rounds += 1
        attempt.waiting_until = pending_deadline
        entry.revision += 1
        self.transition(entry, "awaiting_clarification")

    async def continue_attempt(
        self,
        identifier: str,
        entry: Entry,
        request_id: str,
        runner: Callable[
            [Attempt, list[tuple[str, str]]],
            Awaitable[ChatResponse | ClarificationPause],
        ],
        *,
        deadline: ExecutionDeadline | None = None,
        analytical: AnalyticalTurn | None = None,
        reserved: bool = False,
    ) -> ChatResponse | ClarificationResponse:
        """Internal dispatcher seam. Caller supplies a fresh execution slot/resources.

        No runner or request is retained. Acceptance alone never starts a background task.
        With reserved=True, the caller owns entry.busy through request cleanup.
        """
        attempt = entry.attempt
        if (
            not attempt
            or attempt.view.status != "running"
            or not attempt.accepted_answers
            or (entry.busy and not reserved)
            or self.entries.get(identifier) is not entry
        ):
            raise AppError(
                "conversation_busy",
                "This attempt cannot be continued. Refresh its snapshot.",
                409,
            )
        if self.expired(entry):
            await self.remove(identifier, entry)
            raise unavailable()
        if self.closed or self.cleanup_backlog:
            raise capacity()
        entry.busy = True
        private = deepcopy(attempt)

        async def run(
            _message: str, history: list[tuple[str, str]]
        ) -> ChatResponse | ClarificationPause:
            return await runner(private, history)

        try:
            return await self.execute(
                identifier,
                entry,
                attempt.view.submission_id,
                attempt.view.message,
                attempt.original_revision,
                request_id,
                run,
                deadline=deadline,
                analytical=analytical,
            )
        finally:
            if not reserved:
                entry.busy = False

    def remember_failure(
        self,
        entry: Entry,
        submission: str,
        message: str,
        revision: int,
        error: AppError,
        request_id: str,
    ) -> None:
        if not entry.attempt or entry.attempt.view.status not in ACTIVE:
            return
        if entry.attempt.view.request_id == "reserved":
            entry.attempt.view.request_id = request_id
        self.finish(entry, "failed", error.code)
        # Keep only safe scalar data. Exception tracebacks can retain entire tool runs.
        entry.failures[submission] = (
            message,
            revision,
            entry.attempt.thinking_level,
            error.code,
            error.message,
            error.status,
            error.retryable,
            request_id,
            error.provider_status,
        )

    def observe(self) -> None:
        logger.info(
            "conversation_memory live=%d stored_bytes=%d cleanup_backlog=%d",
            len(self.entries),
            self.saver.stored_bytes,
            len(self.cleanup_backlog),
        )

    async def validate_execution(
        self, identifier: str, entry: Entry, attempt: Attempt, lease: str
    ) -> None:
        if (
            self.closed
            or self.entries.get(identifier) is not entry
            or entry.attempt is not attempt
            or attempt.lease != lease
            or attempt.view.status != "running"
        ):
            raise AppError(
                "attempt_invalidated",
                "This attempt was invalidated. Refresh the conversation.",
                409,
                False,
            )
        if self.clock() - entry.created >= self.limits.lifetime_seconds:
            await self.remove(identifier, entry)
            raise unavailable()

    def publish_completed(
        self,
        entry: Entry,
        attempt: Attempt,
        thread: str,
        values: dict[str, Any],
        deadline: ExecutionDeadline,
        submission: str,
        message: str,
        revision: int,
    ) -> tuple[ChatResponse, str | None]:
        if not values.get("response"):
            raise AppError("invalid_agent_result", "The turn did not complete.", 502)
        completed = ConversationTurn.model_validate(values["response"])
        response = ChatResponse.model_validate(completed.model_dump())
        retained_turns = [ConversationTurn.model_validate(t) for t in values["turns"]]
        previous_thread = entry.thread
        deadline.remaining()
        entry.thread = thread
        entry.turns = retained_turns
        entry.revision += 1
        entry.touched = self.clock()
        entry.latest = (submission, message, revision, attempt.thinking_level, response)
        # Completion revision was already advanced at the existing publication boundary.
        attempt.view.clarification = None
        attempt.continuation = Continuation()
        attempt.accepted_answers.clear()
        self.transition(entry, "completed")
        entry.failures.clear()
        return response, previous_thread

    def begin_execution(
        self, entry: Entry, request_id: str, deadline: ExecutionDeadline, started: float
    ) -> Attempt:
        attempt = entry.attempt
        if attempt is None or attempt.view.status != "running":
            raise AppError(
                "clarification_conflict", "Attempt is no longer running.", 409, False
            )
        if attempt.view.request_id == "reserved":
            attempt.view.request_id = request_id
            self.transition(entry, "running")
        if attempt.continuation.budgets.work_units <= 0:
            raise AppError(
                "clarification_limit", "Execution work limit reached.", 422, False
            )
        deadline.expires_at = min(
            deadline.expires_at, started + attempt.continuation.budgets.active_seconds
        )
        return attempt

    def check_graph_finished(
        self, pending: Sequence[Any], interrupts: Sequence[Any]
    ) -> None:
        if pending or interrupts:
            raise AppError("invalid_agent_result", "The turn did not complete.", 502)

    def questionnaire(
        self,
        entry: Entry,
        attempt: Attempt,
        lease: str,
        arguments: ClarificationInput,
    ) -> PendingClarification:
        if (
            self.entries.get(entry.identifier) is not entry
            or entry.attempt is not attempt
            or attempt.lease != lease
            or attempt.view.status != "running"
        ):
            raise AppError(
                "attempt_invalidated", "Attempt was invalidated.", 409, False
            )
        if attempt.rounds >= min(3, self.limits.max_rounds):
            raise AppError(
                "clarification_limit", "Clarification round limit reached.", 422, False
            )
        return PendingClarification(
            id=str(uuid4()),
            questions=arguments.questions,
            round=attempt.rounds + 1,
            expires_at=(
                entry.created_at
                + timedelta(
                    seconds=self.clock() - entry.created + self.limits.waiting_seconds
                )
            ).isoformat(),
        )

    async def run_analytical(
        self,
        entry: Entry,
        attempt: Attempt,
        turn: AnalyticalTurn,
        config: RunnableConfig,
        deadline: ExecutionDeadline,
        lease: str,
    ) -> tuple[dict[str, Any], ClarificationPause | None]:
        turn.pending_factory = lambda arguments: self.questionnaire(
            entry, attempt, lease, arguments
        )
        turn.budget.deadline = deadline.expires_at
        graph = turn.graph(self.saver)
        reference = attempt.continuation.checkpoint_reference
        if reference:
            if reference != entry.pending_thread:
                raise AppError(
                    "invalid_continuation", "Checkpoint ownership changed.", 409, False
                )
            previous = await deadline.wait(lambda: graph.aget_state(config))
            pending = attempt.view.clarification
            if (
                not pending
                or previous.next != ("clarification",)
                or previous.values.get("pending") != pending.model_dump(mode="json")
                or pending.id not in attempt.accepted_answers
            ):
                raise AppError(
                    "clarification_conflict",
                    "Checkpoint is no longer eligible.",
                    409,
                    False,
                )
            turn.restore(cast("AnalyticalState", previous.values))
            graph_input: AnalyticalState | Command[Any] = Command(
                resume={
                    "clarification_id": pending.id,
                    "answers": [
                        a.model_dump(mode="json")
                        for a in attempt.accepted_answers[pending.id]
                    ],
                }
            )
        else:
            graph_input = turn.initial(
                attempt.view.message, [(t.message, t.answer) for t in entry.turns]
            )
        await self.validate_execution(entry.identifier, entry, attempt, lease)
        await deadline.wait(
            lambda: graph.ainvoke(graph_input, config, durability="sync")
        )
        state = await deadline.wait(lambda: graph.aget_state(config))
        if state.interrupts:
            if len(state.interrupts) != 1 or state.next != ("clarification",):
                raise AppError(
                    "invalid_agent_result", "Unexpected graph interrupt.", 502, False
                )
            pending = PendingClarification.model_validate(state.values["pending"])
            if state.interrupts[0].value != pending.model_dump(mode="json"):
                raise AppError(
                    "invalid_agent_result",
                    "Interrupt questionnaire changed.",
                    502,
                    False,
                )
            entry.retained_bytes = serialized_bytes(
                self.saver.serde.dumps_typed(state.values)
            )
            return state.values, ClarificationPause(
                questions=pending.questions,
                pending=pending,
                continuation=Continuation(
                    checkpoint_reference=entry.pending_thread,
                    evidence=[
                        {"tool_call_id": key} for key in state.values["evidence_calls"]
                    ],
                    pending_attachment_references=[
                        selection["table"]["id"]
                        for selection in state.values["registry"]["selections"]
                    ],
                    progress={
                        "cursor": state.values["cursor"],
                        "retries": state.values["retries"],
                    },
                    budgets=RemainingBudgets(
                        active_seconds=attempt.continuation.budgets.active_seconds,
                        model_calls=turn.model_limit - state.values["model_calls"],
                        tool_calls=turn.tool_limit - state.values["tool_calls"],
                        work_units=64 - state.values["work_units"],
                    ),
                ),
            )
        self.check_graph_finished(state.next, state.interrupts)
        return state.values, None

    async def stage_execution(
        self,
        entry: Entry,
        attempt: Attempt,
        analytical: AnalyticalTurn | None,
        config: RunnableConfig,
        deadline: ExecutionDeadline,
        lease: str,
        completed_values: Callable[[ChatResponse], dict[str, Any]],
    ) -> tuple[dict[str, Any], ClarificationPause | None, str | None]:
        if analytical is None:
            await deadline.wait(
                lambda: self.graph.ainvoke(
                    {
                        "turns": [t.model_dump(mode="json") for t in entry.turns],
                        "message": attempt.view.message,
                        "response": {},
                        "pause": {},
                    },
                    config,
                    durability="sync",
                )
            )
            state = await deadline.wait(lambda: self.graph.aget_state(config))
            self.check_graph_finished(state.next, state.interrupts)
            pause = (
                ClarificationPause.model_validate(state.values["pause"])
                if state.values.get("pause")
                else None
            )
            return state.values, pause, None
        values, pause = await self.run_analytical(
            entry, attempt, analytical, config, deadline, lease
        )
        if pause is not None:
            return values, pause, None
        values = completed_values(ChatResponse.model_validate(values["response"]))
        # A separate checkpoint contains only the completed public candidate.
        commit_thread = str(uuid4())
        try:
            await deadline.wait(
                lambda: self.graph.aupdate_state(
                    {"configurable": {"thread_id": commit_thread}},
                    values,
                    as_node="turn",
                )
            )
            committed = await deadline.wait(
                lambda: self.graph.aget_state(
                    {"configurable": {"thread_id": commit_thread}}
                )
            )
            self.check_graph_finished(committed.next, committed.interrupts)
            values = committed.values
        except BaseException:
            await self.cleanup_attempt(commit_thread, False)
            raise
        return values, None, commit_thread

    async def cleanup_execution(
        self,
        entry: Entry,
        thread: str,
        commit_thread: str | None,
        analytical: AnalyticalTurn | None,
        retained: bool,
        published: bool,
    ) -> None:
        if analytical is None:
            await self.cleanup_attempt(thread, published)
            return
        analytical.budget.clear()
        if retained:
            return
        if entry.pending_thread == thread:
            entry.pending_thread = None
            entry.retained_bytes = 0
        await self.cleanup_attempt(thread, False)
        if commit_thread and not published:
            await self.cleanup_attempt(commit_thread, False)

    def completed_values(
        self,
        entry: Entry,
        result: ChatResponse,
        identifier: str,
        submission: str,
        message: str,
        question_at: str,
    ) -> dict[str, Any]:
        completed = ConversationTurn(
            **result.model_dump(exclude_none=True),
            conversation_id=identifier,
            submission_id=submission,
            revision=entry.revision + 1,
            message=message,
            question_at=question_at,
            answer_at=datetime.now(timezone.utc).isoformat(),
        )
        retained = self.trim([*entry.turns, completed])
        if not retained:
            raise capacity()
        completed.context_truncated = retained[-1].context_truncated
        completed.retained_from_revision = retained[0].revision
        return {
            "message": "",
            "turns": [t.model_dump(mode="json") for t in retained],
            "response": completed.model_dump(mode="json"),
            "pause": {},
        }

    @staticmethod
    def turn_runner(
        runner: TurnRunner,
        completed_values: Callable[[ChatResponse], dict[str, Any]],
    ) -> Callable[[TurnState], Awaitable[dict[str, Any]]]:
        async def turn(state: TurnState) -> dict[str, Any]:
            prior = [(t["message"], t["answer"]) for t in state["turns"]]
            result = await runner(state["message"], prior)
            if isinstance(result, ClarificationPause):
                return {"pause": result.model_dump(mode="json"), "response": {}}
            return completed_values(result)

        return turn

    async def execute(
        self,
        identifier: str,
        entry: Entry,
        submission: str,
        message: str,
        revision: int,
        request_id: str,
        runner: TurnRunner,
        *,
        deadline: ExecutionDeadline | None = None,
        analytical: AnalyticalTurn | None = None,
    ) -> ChatResponse | ClarificationResponse:
        """Run a reserved turn; the caller releases it after request cleanup."""
        deadline = deadline or ExecutionDeadline()
        started = time.monotonic()
        attempt = self.begin_execution(entry, request_id, deadline, started)
        lease = attempt.lease
        thread = entry.pending_thread or str(uuid4())
        if analytical is not None:
            entry.pending_thread = thread
        commit_thread: str | None = None
        retained = False
        task = asyncio.current_task()
        if task:
            self.tasks.add(task)
        published = False
        question_at = attempt.question_at

        def completed_values(result: ChatResponse) -> dict[str, Any]:
            return self.completed_values(
                entry, result, identifier, submission, message, question_at
            )

        turn = self.turn_runner(runner, completed_values)

        token = self._turn.set(turn)
        config: RunnableConfig = {
            "configurable": {"thread_id": thread},
            "recursion_limit": 128,
        }
        try:
            values, pause, commit_thread = await self.stage_execution(
                entry,
                attempt,
                analytical,
                config,
                deadline,
                lease,
                completed_values,
            )
            await self.validate_execution(identifier, entry, attempt, lease)
            if pause is not None:
                self.suspend(entry, pause, time.monotonic() - started)
                retained = analytical is not None
                return self.lifecycle_response_for_entry(entry, submission, request_id)
            response, previous_thread = self.publish_completed(
                entry,
                attempt,
                commit_thread or thread,
                values,
                deadline,
                submission,
                message,
                revision,
            )
            published = True
            await self.cleanup_previous(previous_thread)
            return response
        except asyncio.CancelledError:
            self.remember_failure(
                entry,
                submission,
                message,
                revision,
                AppError("request_cancelled", "The request was cancelled.", 503),
                request_id,
            )
            raise
        except AppError as error:
            self.remember_failure(
                entry, submission, message, revision, error, request_id
            )
            raise
        except GraphBubbleUp:
            raise
        except Exception as exc:
            write_error = AppError(
                "conversation_write_failed",
                "The conversation turn could not be saved.",
                503,
            )
            self.remember_failure(
                entry, submission, message, revision, write_error, request_id
            )
            raise write_error from exc
        finally:
            try:
                await self.cleanup_execution(
                    entry, thread, commit_thread, analytical, retained, published
                )
            finally:
                self._turn.reset(token)
                self.observe()
                if task:
                    self.tasks.discard(task)

    async def cleanup_previous(self, thread: str | None) -> None:
        if thread:
            try:
                await self._delete_thread(thread)
            except Exception:
                logger.warning(
                    "conversation_cleanup_failed backlog=%d", len(self.cleanup_backlog)
                )

    async def cleanup_attempt(self, thread: str, published: bool) -> None:
        if published:
            return
        cleanup = asyncio.create_task(self._delete_thread(thread))
        try:
            await asyncio.shield(cleanup)
        except asyncio.CancelledError:
            await cleanup
            raise

    async def sweep(self) -> None:
        while True:
            await asyncio.sleep(self.limits.sweep_seconds)
            try:
                await self.collect()
            except Exception:
                logger.warning(
                    "conversation_cleanup_failed backlog=%d", len(self.cleanup_backlog)
                )

    async def close(self) -> None:
        self.closed = True
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for identifier, entry in list(self.entries.items()):
            await self.remove(identifier, entry)
        await self.collect()
