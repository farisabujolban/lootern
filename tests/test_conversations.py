"""Conversation publication, access, replay, bounds, and cleanup without providers."""

import asyncio
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest
from app.contracts import AppError, ChatResponse
from app.conversations import DEFAULT_LIMITS, Conversations
from app.factory import create_app
from fastapi.testclient import TestClient
from starlette.requests import Request


async def answer(message, history):
    return ChatResponse(
        request_id="original",
        answer=f"{len(history)} prior turns: {message}",
        limitations=[],
    )


async def start(store):
    created = await store.create()
    identifier = created["conversation_id"]
    entry = await store.authorize(identifier, "Bearer " + created["capability"])
    return identifier, entry


async def submit(
    store, identifier, entry, message="hello", runner=answer, submission=None
):
    submission = submission or str(uuid4())
    result = store.reserve(entry, submission, message, entry.revision)
    if result is not None:
        return result
    try:
        return await store.execute(
            identifier, entry, submission, message, entry.revision, "request", runner
        )
    finally:
        entry.busy = False


async def test_success_followup_replay_and_deleted_versions():
    store = Conversations()
    identifier, entry = await start(store)
    first = await submit(store, identifier, entry)
    old = entry.thread
    assert first.revision == 1
    assert store.reserve(entry, first.submission_id, "hello", 0) == first
    with pytest.raises(AppError, match="reused"):
        store.reserve(entry, first.submission_id, "changed", 0)
    second = await submit(store, identifier, entry, "that one")
    assert second.answer == "1 prior turns: that one"
    assert old not in store.saver.storage
    assert all(k[0] != old for k in store.saver.writes)
    assert all(k[0] != old for k in store.saver.blobs)
    state = await store.graph.aget_state({"configurable": {"thread_id": entry.thread}})
    assert not state.next and not state.interrupts
    assert not any(
        "tool_calls" in turn and turn["tool_calls"] for turn in state.values["turns"]
    )
    await store.close()
    assert not store.saver.storage and not store.saver.writes and not store.saver.blobs
    assert store.saver.stored_bytes == 0


@pytest.mark.parametrize("failure", ["node", "checkpoint", "writes", "capacity"])
async def test_failure_preserves_committed_state(monkeypatch, failure):
    store = Conversations()
    identifier, entry = await start(store)
    await submit(store, identifier, entry)
    original = entry.thread
    original_turns = list(entry.turns)

    async def failing(message, history):
        raise AppError("agent_unavailable", "Synthetic failure.", 502)

    runner = failing if failure == "node" else answer
    if failure in {"checkpoint", "writes"}:
        method = "put" if failure == "checkpoint" else "put_writes"
        real = getattr(store.saver, method)

        def fail(config, *args):
            real(config, *args)
            raise RuntimeError("write failed after partial storage")

        monkeypatch.setattr(store.saver, method, fail)
    if failure == "capacity":
        store.saver.max_bytes = store.saver.stored_bytes + 100
    submission = str(uuid4())
    with pytest.raises(AppError):
        await submit(store, identifier, entry, runner=runner, submission=submission)
    assert (
        entry.revision == 1
        and entry.thread == original
        and entry.turns == original_turns
    )
    assert not entry.busy
    assert set(store.saver.storage) == {original}
    assert all(k[0] == original for k in store.saver.writes)
    assert all(k[0] == original for k in store.saver.blobs)
    with pytest.raises(AppError):
        store.reserve(entry, submission, "hello", 1)


async def test_access_expiration_restart_and_busy():
    now = [0.0]
    store = Conversations(clock=lambda: now[0])
    created = await store.create()
    identifier = created["conversation_id"]
    with pytest.raises(AppError) as wrong:
        await store.authorize(identifier, "Bearer wrong")
    assert wrong.value.code == "conversation_unavailable"
    entry = await store.authorize(identifier, "Bearer " + created["capability"])
    await submit(store, identifier, entry)
    store.reserve(entry, str(uuid4()), "wait", 1)
    with pytest.raises(AppError) as busy:
        store.reserve(entry, str(uuid4()), "again", 1)
    assert busy.value.code == "conversation_busy"
    now[0] = 1801
    await store.collect()
    assert identifier in store.entries  # active runs are pinned
    entry.busy = False
    await store.collect()
    assert not store.entries and not store.saver.storage
    fresh = Conversations()
    with pytest.raises(AppError):
        await fresh.authorize(identifier, "Bearer " + created["capability"])


async def test_cancellation_keeps_reservation_through_cleanup(monkeypatch):
    store = Conversations()
    identifier, entry = await start(store)
    entered, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    real = store.saver.adelete_thread

    async def delete(thread):
        cleaning.set()
        await release.wait()
        await real(thread)

    async def blocking(message, history):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(store.saver, "adelete_thread", delete)
    task = asyncio.create_task(submit(store, identifier, entry, runner=blocking))
    await entered.wait()
    task.cancel()
    await cleaning.wait()
    assert entry.busy
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not entry.busy and not store.saver.storage


async def test_complete_pair_trimming_and_capacity():
    store = Conversations(
        limits=replace(DEFAULT_LIMITS, max_turns=2, max_conversations=1)
    )
    identifier, entry = await start(store)
    for i in range(4):
        await submit(store, identifier, entry, str(i))
    assert [t.message for t in entry.turns] == ["2", "3"]
    snapshot = store.snapshot(identifier, entry)
    assert snapshot.context_truncated and snapshot.retained_from_revision == 3
    with pytest.raises(AppError):
        await store.create()
    assert entry.revision == 4


async def test_absolute_expiration_during_run():
    now = [0.0]
    store = Conversations(clock=lambda: now[0])
    identifier, entry = await start(store)

    async def late(message, history):
        now[0] = DEFAULT_LIMITS.lifetime_seconds + 1
        return await answer(message, history)

    with pytest.raises(AppError):
        await submit(store, identifier, entry, runner=late)
    assert not store.entries and not store.saver.storage


class Service:
    calls = 0

    async def answer(self, message):
        self.calls += 1
        return "Synthetic answer"


async def test_disconnect_response_and_replay_omit_provider_status(monkeypatch):
    entered = asyncio.Event()
    calls = []

    class Blocking:
        async def answer(self, message):
            calls.append(message)
            entered.set()
            await asyncio.Event().wait()

    async def disconnected(request):
        await entered.wait()
        return True

    monkeypatch.setattr(Request, "is_disconnected", disconnected)
    app = create_app(service=Blocking(), memory_enabled=True)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = (await client.post("/api/conversations", json={})).json()
        headers = {"Authorization": "Bearer " + created["capability"]}
        payload = {
            "message": "Schema",
            "conversation_id": created["conversation_id"],
            "submission_id": str(uuid4()),
            "expected_revision": 0,
        }
        first = await client.post("/api/chat", json=payload, headers=headers)
        replay = await client.post("/api/chat", json=payload, headers=headers)
        assert first.status_code == replay.status_code == 503
        assert first.json() == replay.json()
        assert first.json()["error"] == {
            "code": "request_cancelled",
            "message": "The request was cancelled.",
            "retryable": True,
        }
        assert calls == ["Schema"]
    await app.state.conversations.close()


async def test_reservation_survives_successful_disconnect_watcher_cleanup(monkeypatch):
    watching, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def is_disconnected(request):
        watching.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await release.wait()

    class WatchedService:
        async def answer(self, message):
            await watching.wait()
            return "Synthetic answer"

    monkeypatch.setattr(Request, "is_disconnected", is_disconnected)
    app = create_app(service=WatchedService(), memory_enabled=True)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = (await client.post("/api/conversations", json={})).json()
        identifier = created["conversation_id"]
        headers = {"Authorization": "Bearer " + created["capability"]}

        async def post(revision):
            return await client.post(
                "/api/chat",
                headers=headers,
                json={
                    "conversation_id": identifier,
                    "submission_id": str(uuid4()),
                    "expected_revision": revision,
                    "message": "hello",
                },
            )

        first = asyncio.create_task(post(0))
        contender = None
        try:
            await asyncio.wait_for(cleaning.wait(), 5)
            assert not first.done()
            assert app.state.conversations.entries[identifier].revision == 1
            contender = asyncio.create_task(post(1))
            # A contender must finish with busy while the first watcher is held.
            done, _ = await asyncio.wait({contender}, timeout=5)
            assert contender in done, "A second turn entered during watcher cleanup"
            rejected = contender.result()
            assert rejected.status_code == 409
            assert rejected.json()["error"]["code"] == "conversation_busy"
            release.set()
            assert (await first).json()["revision"] == 1
            for revision in (1, 2):
                completed = await post(revision)
                assert completed.status_code == 200
                assert completed.json()["revision"] == revision + 1
            entry = app.state.conversations.entries[identifier]
            assert not entry.busy
            snapshot = await client.get(
                f"/api/conversations/{identifier}", headers=headers
            )
            assert snapshot.status_code == 200
            assert snapshot.json()["revision"] == 3
            assert [turn["revision"] for turn in snapshot.json()["turns"]] == [1, 2, 3]
        finally:
            release.set()
            await asyncio.gather(
                first, *([contender] if contender else []), return_exceptions=True
            )
            await app.state.conversations.close()


def test_http_contract_access_replay_reset_and_disabled():
    service = Service()
    app = create_app(service=service, memory_enabled=True)
    with TestClient(app) as client:
        created = client.post("/api/conversations", json={})
        assert created.status_code == 201
        data = created.json()
        path = "/api/conversations/" + data["conversation_id"]
        headers = {"Authorization": "Bearer " + data["capability"]}
        assert client.get(path).status_code == 404
        payload = {
            "message": "hello",
            "conversation_id": data["conversation_id"],
            "submission_id": str(uuid4()),
            "expected_revision": 0,
        }
        first = client.post("/api/chat", json=payload, headers=headers)
        assert first.status_code == 200, first.text
        replay = client.post("/api/chat", json=payload, headers=headers)
        assert replay.json() == first.json() and service.calls == 1
        assert replay.headers["X-Request-ID"] == first.headers["X-Request-ID"]
        assert replay.headers["Cache-Control"] == "no-store"
        stale = client.post(
            "/api/chat",
            json={**payload, "submission_id": str(uuid4())},
            headers=headers,
        )
        assert stale.status_code == 409 and stale.json()["current_revision"] == 1
        assert (
            client.get(path, headers=headers).json()["turns"][0]["message"] == "hello"
        )
        assert client.delete(path, headers=headers).status_code == 204
        assert client.get(path, headers=headers).status_code == 404
    with TestClient(create_app(service=Service(), memory_enabled=False)) as client:
        disabled = client.post("/api/conversations", json={})
        assert disabled.json()["error"]["code"] == "conversation_memory_disabled"
        assert client.post("/api/chat", json={"message": "hello"}).status_code == 200
        assert (
            client.post(
                "/api/chat", json={"message": "hello", "conversation_id": "x"}
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/chat", json={"message": "hello", "conversation_id": None}
            ).status_code
            == 422
        )
        assert client.post("/api/chat", content=b" " * 65537).status_code == 422


async def test_failure_records_are_bounded_and_replay_safe_scalars():
    store = Conversations()
    identifier, entry = await start(store)

    async def fail(message, history):
        raise AppError("agent_unavailable", "Safe failure", 502)

    for _ in range(16):
        with pytest.raises(AppError):
            await submit(store, identifier, entry, runner=fail)
    assert len(entry.failures) == 16
    assert not any(
        isinstance(value, BaseException)
        for outcome in entry.failures.values()
        for value in outcome
    )
    with pytest.raises(AppError) as caught:
        await submit(store, identifier, entry)
    assert caught.value.code == "conversation_capacity" and entry.revision == 0


async def test_two_conversations_run_independently_and_same_chat_rejects():
    store = Conversations()
    first_id, first = await start(store)
    second_id, second = await start(store)
    entered = [asyncio.Event(), asyncio.Event()]
    release = asyncio.Event()

    def runner(index):
        async def run(message, history):
            entered[index].set()
            await release.wait()
            return await answer(message, history)

        return run

    tasks = [
        asyncio.create_task(submit(store, first_id, first, runner=runner(0))),
        asyncio.create_task(submit(store, second_id, second, runner=runner(1))),
    ]
    await asyncio.gather(*(event.wait() for event in entered))
    with pytest.raises(AppError) as caught:
        await submit(store, first_id, first)
    assert caught.value.code == "conversation_busy"
    release.set()
    await asyncio.gather(*tasks)
    assert first.revision == second.revision == 1


async def test_cleanup_backlog_blocks_admission_until_reclaimed(monkeypatch):
    store = Conversations()
    identifier, entry = await start(store)
    await submit(store, identifier, entry)
    real = store.saver.adelete_thread

    async def failing_delete(thread):
        raise RuntimeError("Synthetic cleanup failure")

    monkeypatch.setattr(store.saver, "adelete_thread", failing_delete)
    await submit(store, identifier, entry, "followup")
    assert entry.revision == 2 and store.cleanup_backlog
    with pytest.raises(AppError) as creation:
        await store.create()
    assert (
        creation.value.status == 503 and creation.value.code == "conversation_capacity"
    )
    with pytest.raises(AppError) as caught:
        await submit(store, identifier, entry)
    assert caught.value.code == "conversation_capacity"
    monkeypatch.setattr(store.saver, "adelete_thread", real)
    await store.collect()
    assert not store.cleanup_backlog and len(store.saver.storage) == 1
    await submit(store, identifier, entry)
    await store.close()


async def test_reads_and_replays_do_not_extend_expiration():
    now = [0.0]
    store = Conversations(clock=lambda: now[0])
    identifier, entry = await start(store)
    now[0] = 10
    first = await submit(store, identifier, entry)
    expiry = store.snapshot(identifier, entry).expires_at
    now[0] = 100
    assert store.reserve(entry, first.submission_id, "hello", 0) == first
    assert store.snapshot(identifier, entry).expires_at == expiry
    assert entry.touched == 10
    now[0] = 1810
    await store.collect()
    assert not store.entries


@pytest.mark.parametrize("limit", ["context_chars", "display_bytes"])
async def test_oversized_turn_preserves_the_previous_revision(limit):
    store = Conversations(limits=replace(DEFAULT_LIMITS, **{limit: 1024}))
    identifier, entry = await start(store)
    await submit(store, identifier, entry)

    async def oversized(message, history):
        return ChatResponse(request_id="r", answer="x" * 2000, limitations=[])

    with pytest.raises(AppError) as caught:
        await submit(store, identifier, entry, runner=oversized)
    assert caught.value.code == "conversation_capacity" and entry.revision == 1
    assert len(entry.turns) == 1 and len(store.saver.storage) == 1


async def test_display_bound_includes_list_delimiters():
    import json

    store = Conversations()
    identifier, entry = await start(store)
    await submit(store, identifier, entry)
    size = len(
        json.dumps(
            [turn.model_dump(mode="json") for turn in entry.turns],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
    )
    store.limits = replace(DEFAULT_LIMITS, display_bytes=size)
    assert len(store.trim(list(entry.turns))) == 1
    store.limits = replace(DEFAULT_LIMITS, display_bytes=size - 1)
    assert store.trim(list(entry.turns)) == []
