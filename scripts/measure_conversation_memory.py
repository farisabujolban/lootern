"""Provider-free peak RSS probe for two maximum-size conversation attempts.

Run with PYTHONPATH=apps/api uv run --locked python scripts/measure_conversation_memory.py.
This measures checkpoint overhead and bounded synthetic tool payloads, not provider quality.
"""

import asyncio
import json
import resource
import sys
from uuid import uuid4

from app.contracts import ChatResponse, ToolActivity
from app.conversations import Conversations


async def main() -> None:
    store = Conversations()
    baseline = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    entries = []
    for _ in range(2):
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
                    details="d" * 20000,
                )
            ],
        )

    async def submit(identifier, entry, runner, message):
        submission = str(uuid4())
        store.reserve(entry, submission, message, entry.revision)
        try:
            return await store.execute(
                identifier, entry, submission, message, entry.revision, "probe", runner
            )
        finally:
            entry.busy = False

    for _ in range(10):
        await asyncio.gather(
            *(
                submit(identifier, entry, retained, "q" * 1000)
                for identifier, entry in entries
            )
        )
    if not all(len(entry.turns) == 10 for _, entry in entries):
        raise RuntimeError("Retention windows were not filled.")
    arrived = 0
    barrier = asyncio.Event()

    async def maximum(message: str, history: list[tuple[str, str]]) -> ChatResponse:
        nonlocal arrived
        # Emulate the eight bounded live tool messages retained by each manual loop.
        live_tool_messages = [str(index) + "x" * 65535 for index in range(8)]
        arrived += 1
        if arrived == 2:
            barrier.set()
        await barrier.wait()
        if sum(map(len, live_tool_messages)) != 8 * 65536:
            raise RuntimeError("Synthetic tool payload was not maximum size.")
        return ChatResponse(
            request_id="probe",
            answer="a" * 12000,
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

    await asyncio.gather(
        *(
            submit(identifier, entry, maximum, "q" * 4000)
            for identifier, entry in entries
        )
    )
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
                "baseline_peak_rss_bytes": baseline * scale,
                "peak_rss_bytes": peak * scale,
                "peak_checkpoint_bytes": peak_bytes,
                "completed_checkpoint_versions": versions,
                "post_cleanup_checkpoint_bytes": store.saver.stored_bytes,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
