"""Process-local conversations with private, atomic turn publication."""

import asyncio
import hashlib
import hmac
import logging
import secrets
import time
from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from threading import RLock
from typing import Any, TypedDict
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import ChannelVersions, Checkpoint, CheckpointMetadata
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from .contracts import (
    AppError,
    ChatResponse,
    ConversationSnapshot,
    ConversationTurn,
    ProviderStatus,
)
from .model_execution import ExecutionControl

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


DEFAULT_LIMITS = MemoryLimits()


@dataclass
class Entry:
    digest: bytes
    created: float
    touched: float
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    revision: int = 0
    thread: str | None = None
    turns: list[ConversationTurn] = field(default_factory=list)
    busy: bool = False
    latest: tuple[str, str, int, ChatResponse] | None = None
    failures: dict[
        str, tuple[str, int, str, str, int, bool, str, ProviderStatus | None]
    ] = field(default_factory=dict)


class TurnState(TypedDict):
    turns: list[dict[str, Any]]
    message: str
    response: dict[str, Any]


TurnRunner = Callable[[str, list[tuple[str, str]]], Awaitable[ChatResponse]]


def check_execution(control: ExecutionControl | None) -> None:
    if control is not None:
        control.remaining()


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
        self.controls: dict[asyncio.Task[Any], ExecutionControl] = {}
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
            if not entry.busy and self.expired(entry):
                await self.remove(identifier, entry)

    async def remove(self, identifier: str, entry: Entry) -> None:
        # Invalidate before cleanup, retaining failed deletion in the backlog.
        self.entries.pop(identifier, None)
        if entry.thread:
            await self._delete_thread(entry.thread)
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
        entry = Entry(hashlib.sha256(capability.encode()).digest(), now, now)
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
        return entry

    def snapshot(self, identifier: str, entry: Entry) -> ConversationSnapshot:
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
            context_truncated=first > 1,
            retained_from_revision=first,
        )

    def trim(self, turns: list[ConversationTurn]) -> list[ConversationTurn]:
        turns = list(turns)
        while turns:
            turns[-1].context_truncated = turns[0].revision > 1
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
        return turns

    def reserve(
        self, entry: Entry, submission: str, message: str, revision: int
    ) -> ChatResponse | None:
        if entry.latest and entry.latest[0] == submission:
            _, old_message, old_revision, response = entry.latest
            if (message, revision) != (old_message, old_revision):
                raise AppError(
                    "submission_conflict", "Submission identity was reused.", 409, False
                )
            return response
        if submission in entry.failures:
            (
                old_message,
                old_revision,
                code,
                detail,
                status,
                retryable,
                request_id,
                provider_status,
            ) = entry.failures[submission]
            if (message, revision) != (old_message, old_revision):
                raise AppError(
                    "submission_conflict", "Submission identity was reused.", 409, False
                )
            error = AppError(
                code, detail, status, retryable, provider_status=provider_status
            )
            error.request_id = request_id
            raise error
        if entry.busy:
            raise AppError("conversation_busy", "This conversation is busy.", 409)
        if revision != entry.revision:
            error = AppError(
                "revision_conflict",
                "Refresh the conversation before submitting.",
                409,
                False,
            )
            error.current_revision = entry.revision
            raise error
        if len(entry.failures) >= 16 or self.cleanup_backlog or self.closed:
            raise capacity()
        entry.busy = True
        return None

    def remember_failure(
        self,
        entry: Entry,
        submission: str,
        message: str,
        revision: int,
        error: AppError,
        request_id: str,
    ) -> None:
        # Keep only safe scalar data. Exception tracebacks can retain entire tool runs.
        entry.failures[submission] = (
            message,
            revision,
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
        control: ExecutionControl | None = None,
    ) -> ChatResponse:
        """Run a reserved turn; the caller releases it after request cleanup."""
        thread = str(uuid4())
        task = asyncio.current_task()
        self.track(task, control)
        published = False
        question_at = datetime.now(timezone.utc).isoformat()

        async def turn(state: TurnState) -> dict[str, Any]:
            prior = [(t["message"], t["answer"]) for t in state["turns"]]
            result = await runner(state["message"], prior)
            completed = ConversationTurn(
                **result.model_dump(exclude_none=True),
                conversation_id=identifier,
                submission_id=submission,
                revision=revision + 1,
                message=message,
                question_at=question_at,
                answer_at=datetime.now(timezone.utc).isoformat(),
            )
            retained = self.trim([*entry.turns, completed])
            if not retained:
                raise capacity()
            completed.context_truncated = retained[0].revision > 1
            completed.retained_from_revision = retained[0].revision
            return {
                "message": "",
                "turns": [t.model_dump(mode="json") for t in retained],
                "response": completed.model_dump(mode="json"),
            }

        token = self._turn.set(turn)
        compiled = self.graph
        config: RunnableConfig = {"configurable": {"thread_id": thread}}
        try:
            await compiled.ainvoke(
                {
                    "turns": [t.model_dump(mode="json") for t in entry.turns],
                    "message": message,
                    "response": {},
                },
                config,
            )
            state = await compiled.aget_state(config)
            if state.next or state.interrupts or not state.values.get("response"):
                raise AppError(
                    "invalid_agent_result", "The turn did not complete.", 502
                )
            completed = ConversationTurn.model_validate(state.values["response"])
            response = ChatResponse.model_validate(completed.model_dump())
            if (
                self.closed
                or self.clock() - entry.created >= self.limits.lifetime_seconds
                or self.entries.get(identifier) is not entry
            ):
                await self.remove(identifier, entry)
                raise unavailable()
            retained_turns = [
                ConversationTurn.model_validate(t) for t in state.values["turns"]
            ]
            check_execution(control)
            previous_thread = entry.thread
            entry.thread = thread
            entry.turns = retained_turns
            entry.revision += 1
            entry.touched = self.clock()
            entry.latest = (submission, message, revision, response)
            entry.failures.clear()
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
                await self.cleanup_attempt(thread, published)
            finally:
                self._turn.reset(token)
                self.observe()
                if task:
                    self.tasks.discard(task)
                    self.controls.pop(task, None)

    def track(
        self, task: asyncio.Task[Any] | None, control: ExecutionControl | None
    ) -> None:
        if task is not None:
            self.tasks.add(task)
            if control is not None:
                self.controls[task] = control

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
        for control in self.controls.values():
            control.cancel()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for identifier, entry in list(self.entries.items()):
            await self.remove(identifier, entry)
        await self.collect()
