"""Provider-free peak RSS probe for 64 retained chats and two concurrent attempts.

Run with PYTHONPATH=apps/api uv run --locked python scripts/measure_conversation_memory.py.
This measures checkpoint overhead and bounded synthetic tool payloads, not provider quality.
"""

import asyncio
import json
import resource
import sys
from pathlib import Path
from uuid import uuid4

from app.agent import ChatService
from app.contracts import AppError, ChatResponse, ToolActivity
from app.conversations import Conversations, Entry, TurnRunner
from app.factory import create_app
from app.settings import Settings
from pydantic import SecretStr


async def submit(
    store: Conversations,
    identifier: str,
    entry: Entry,
    runner: TurnRunner,
    message: str,
) -> ChatResponse:
    submission = str(uuid4())
    store.reserve(entry, submission, message, entry.revision)
    try:
        result = await store.execute(
            identifier, entry, submission, message, entry.revision, "probe", runner
        )
        if not isinstance(result, ChatResponse):
            raise RuntimeError("Memory probe expects completed turns.")
        return result
    finally:
        entry.busy = False


async def pressure(
    store: Conversations, entries: list[tuple[str, Entry]]
) -> tuple[int, int]:
    arrived = 0
    barrier = asyncio.Event()

    async def maximum(message: str, history: list[tuple[str, str]]) -> ChatResponse:
        nonlocal arrived
        # Emulate the eight bounded live tool messages retained by each manual loop.
        live_tool_messages = [str(index) + "x" * 65535 for index in range(8)]
        arrived += 1
        if arrived == 2:
            barrier.set()
        await asyncio.wait_for(barrier.wait(), timeout=10)
        if sum(map(len, live_tool_messages)) != 8 * 65536:
            raise RuntimeError("Synthetic tool payload was not maximum size.")
        return ChatResponse(
            request_id="probe",
            answer="🎮" * 12000,
            limitations=[],
            tool_calls=[
                ToolActivity(
                    name="execute_sql",
                    status="success",
                    summary="Synthetic bounded payload",
                    details="d" * 20000,
                )
                for _ in range(8)
            ],
        )

    accepted = 0
    rejected = 0
    # Expand pairs until the serialized ceiling rejects a write. Continue through
    # all chats to check failed-attempt cleanup and stable capacity rejection.
    for offset in range(0, len(entries), 2):
        arrived = 0
        barrier.clear()
        outcomes = await asyncio.gather(
            *(
                submit(store, identifier, entry, maximum, "🎮" * 4000)
                for identifier, entry in entries[offset : offset + 2]
            ),
            return_exceptions=True,
        )
        for outcome in outcomes:
            if (
                isinstance(outcome, AppError)
                and outcome.code == "conversation_capacity"
            ):
                rejected += 1
            elif isinstance(outcome, BaseException):
                raise outcome
            else:
                accepted += 1
        if store.cleanup_backlog or any(entry.busy for _, entry in entries):
            raise RuntimeError("Attempt cleanup was incomplete.")
    if not rejected:
        raise RuntimeError("The probe did not reach the checkpoint ceiling.")
    return accepted, rejected


async def main() -> None:
    # Initialize the production provider adapter and HTTP app, but make no provider calls.
    settings = Settings(
        reader_password=SecretStr("capacity-probe"),
        api_key=SecretStr("capacity-probe"),
        conversation_memory=True,
    )
    app = create_app(service=ChatService(settings), memory_enabled=True)
    store: Conversations = app.state.conversations
    baseline = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    entries = []
    for _ in range(store.limits.max_conversations):
        created = await store.create()
        identifier = created["conversation_id"]
        entry = await store.authorize(identifier, "Bearer " + created["capability"])
        entries.append((identifier, entry))

    async def retained(message: str, history: list[tuple[str, str]]) -> ChatResponse:
        return ChatResponse(
            request_id="probe",
            answer="a" * 1000,
            limitations=[],
            tool_calls=[
                ToolActivity(
                    name="search_games",
                    status="success",
                    summary="Synthetic bounded payload",
                    details="d" * 1000,
                )
            ],
        )

    for _ in range(10):
        for offset in range(0, len(entries), 2):
            await asyncio.gather(
                *(
                    submit(store, identifier, entry, retained, "q" * 1000)
                    for identifier, entry in entries[offset : offset + 2]
                )
            )
    if not all(len(entry.turns) == 10 for _, entry in entries):
        raise RuntimeError("Retention windows were not filled.")
    filled_bytes = store.saver.stored_bytes
    accepted, rejected = await pressure(store, entries)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_bytes = store.saver.peak_bytes
    versions = sum(
        len(checkpoints)
        for namespaces in store.saver.storage.values()
        for checkpoints in namespaces.values()
    )
    await store.close()
    if store.saver.storage or store.saver.writes or store.saver.blobs:
        raise RuntimeError("Checkpoint cleanup was incomplete.")
    scale = 1 if sys.platform == "darwin" else 1024
    print(
        json.dumps(
            {
                "live_conversations": len(entries),
                "retained_turns_before_pressure": len(entries) * 10,
                "checkpoint_bytes_before_pressure": filled_bytes,
                "maximum_turns_accepted": accepted,
                "capacity_rejections": rejected,
                "baseline_peak_rss_bytes": baseline * scale,
                "peak_rss_bytes": peak * scale,
                "peak_checkpoint_bytes": peak_bytes,
                "completed_checkpoint_versions": versions,
                "post_cleanup_checkpoint_bytes": store.saver.stored_bytes,
                "cgroup_memory": {
                    name: Path("/sys/fs/cgroup", name).read_text().strip()
                    for name in ("memory.max", "memory.peak", "memory.events")
                    if Path("/sys/fs/cgroup", name).is_file()
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
