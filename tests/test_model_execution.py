"""Deterministic retries at real LangChain boundaries, with no provider/database I/O."""

import asyncio
import json
import logging
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest
from app.agent import ChatService
from app.contracts import AppError, ChatResponse, SchemaResult, Table, ToolActivity
from app.conversations import Conversations
from app.factory import connected, create_app
from app.model_execution import (
    ExecutionControl,
    classify,
    invoke_model,
    public_error,
    wait_attempt,
)
from app.table_attachments import TableAttachment
from fastapi.testclient import TestClient
from google.genai.errors import APIError, ClientError, ServerError
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_google_genai.chat_models import (
    ChatGoogleGenerativeAIError,
    GoogleAPIError,
    GoogleAuthenticationError,
)
from pydantic import Field
from starlette.requests import Request

from tests.fakes import SchemaModel
from tests.test_analytical_agent import config, tool_call
from tests.test_table_attachments import source

PRIVATE_MARKER = "credential-prompt-SQL-schema-result-private-marker"


class FakeTime:
    def __init__(self):
        self.now = 100.0
        self.delays = []
        self.ranges = []

    def clock(self):
        return self.now

    async def sleep(self, seconds):
        self.delays.append(seconds)
        self.now += seconds
        await asyncio.sleep(0)

    def jitter(self, low, high):
        self.ranges.append((low, high))
        return high

    def control(self, path="analytical", seconds=60, limit=10, **kwargs):
        return ExecutionControl(
            path,
            seconds,
            limit,
            clock=self.clock,
            sleep=self.sleep,
            jitter=self.jitter,
            **kwargs,
        )


def provider(status, hint=None):
    response = httpx.Response(
        status, headers={} if hint is None else {"Retry-After": hint}
    )
    return GoogleAPIError(status, {"message": PRIVATE_MARKER}, response=response)


class AsyncModel(SchemaModel):
    script: list[Any] = Field(default_factory=list)
    transcripts: list = Field(default_factory=list)
    options: list = Field(default_factory=list)

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        self.transcripts.append([item.model_dump() for item in messages])
        self.options.append(kwargs)
        item = self.script[self.calls]
        self.calls += 1
        if isinstance(item, Exception):
            raise item
        return ChatResult(generations=[ChatGeneration(message=item)])


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504])
async def test_retryable_status_exhaustion_is_safe_and_bounded(status, caplog):
    clock = FakeTime()
    control = clock.control()
    count = 0

    async def fail(timeout):
        nonlocal count
        count += 1
        assert timeout == 25
        raise provider(status)

    caplog.set_level(logging.INFO)
    with pytest.raises(AppError) as caught:
        await invoke_model(control, fail)
    error = caught.value
    assert error.provider_status == status and error.retryable
    assert count == control.attempts == 3 and control.retries == 2
    assert clock.delays == [2, 4] and control.backoff == 6
    assert clock.ranges == [(1, 2), (2, 4)]
    assert PRIVATE_MARKER not in caplog.text and PRIVATE_MARKER not in str(error)
    events = [
        r.model_execution for r in caplog.records if hasattr(r, "model_execution")
    ]
    assert [e["outcome"] for e in events if e["outcome"] != "retry_scheduled"] == [
        "failure"
    ] * 3 + ["retry_skipped"]
    assert events[-1]["retry_stop_reason"] == "attempts_exhausted"
    assert all(r.exc_info is None for r in caplog.records)


@pytest.mark.parametrize(
    "status", [400, 401, 402, 403, 404, 409, 413, 416, 422, 499, 501, 599]
)
async def test_nonretryable_provider_codes(status):
    control = FakeTime().control()

    async def fail(timeout):
        raise provider(status)

    with pytest.raises(AppError) as caught:
        await invoke_model(control, fail)
    assert control.attempts == 1 and control.backoff == 0
    assert not caught.value.retryable
    assert caught.value.provider_status == (status if status != 599 else None)
    assert caught.value.status != 401 and caught.value.status != 403
    expected = (
        "provider_configuration_error"
        if status in {401, 402, 403, 404}
        else "provider_request_failed"
    )
    assert caught.value.code == (expected if status != 599 else "agent_unavailable")


@pytest.mark.parametrize(
    "error,kind,retryable",
    [
        (httpx.ConnectError(PRIVATE_MARKER), "transport_connect", True),
        (httpx.ConnectTimeout(PRIVATE_MARKER), "transport_timeout", True),
        (httpx.ReadTimeout(PRIVATE_MARKER), "transport_timeout", True),
        (httpx.WriteTimeout(PRIVATE_MARKER), "transport_timeout", True),
        (httpx.PoolTimeout(PRIVATE_MARKER), "unknown", False),
        (httpx.ReadError(PRIVATE_MARKER), "unknown", False),
        (TimeoutError(PRIVATE_MARKER), "unknown", False),
        (ValueError(PRIVATE_MARKER), "unknown", False),
        (OSError(PRIVATE_MARKER), "unknown", False),
    ],
)
def test_only_allowlisted_transport_types(error, kind, retryable):
    failure = classify(error)
    assert failure.kind == kind and failure.retryable == retryable
    assert public_error(failure).provider_status is None


def test_trusted_causes_depth_cycles_and_no_arbitrary_attributes():
    class UntrustedError(Exception):
        code = 503

        def __str__(self):
            raise AssertionError("Never format arbitrary exceptions")

    assert not classify(UntrustedError()).retryable
    unrelated = UntrustedError()
    unrelated.__cause__ = provider(503)
    assert not classify(unrelated).retryable
    wrapped: Exception = GoogleAuthenticationError(PRIVATE_MARKER)
    wrapped.__cause__ = ClientError(401, {})
    assert classify(wrapped).provider_status == 401
    wrapped = ChatGoogleGenerativeAIError(PRIVATE_MARKER)
    wrapped.__cause__ = wrapped
    assert not classify(wrapped).retryable
    for depth in (4, 5):
        error = provider(503)
        for _ in range(depth):
            wrapper = ChatGoogleGenerativeAIError(PRIVATE_MARKER)
            wrapper.__cause__ = error
            error = wrapper
        assert classify(error).retryable == (depth == 4)
    bogus = APIError(503, {})
    cast(Any, bogus).code = "503"
    assert not classify(bogus).retryable
    wrapped = GoogleAPIError(503, {})
    wrapped.__cause__ = ServerError(
        503, {}, response=httpx.Response(503, headers={"Retry-After": "4"})
    )
    assert classify(wrapped).retry_after == 4


@pytest.mark.parametrize(
    "hint,delays",
    [
        (None, [2, 4]),
        ("0", [2, 4]),
        ("3", [3]),
        ("4", [4]),
        ("4.1", []),
        ("-1", []),
        ("nan", []),
        ("inf", []),
        ("bad", []),
        ("Wed, 21 Oct 2026 07:28:00 GMT", []),
    ],
)
async def test_retry_after_is_never_clamped_or_ignored(hint, delays):
    clock = FakeTime()
    control = clock.control()

    async def fail(timeout):
        raise provider(503, hint)

    with pytest.raises(AppError) as caught:
        await invoke_model(control, fail)
    assert clock.delays == delays
    assert caught.value.code == "provider_busy"


@pytest.mark.parametrize(
    "remaining,timeout", [(60, 25), (26, 25), (25, 24), (10.9, 10), (1.5, 1)]
)
async def test_whole_second_timeout_with_reserve(remaining, timeout):
    control = FakeTime().control(seconds=remaining)
    seen = []

    async def succeed(actual):
        seen.append(actual)
        return "answer"

    assert await invoke_model(control, succeed) == "answer"
    assert seen == [timeout]


@pytest.mark.parametrize("remaining", [0, 0.49, 1.49])
async def test_insufficient_initial_budget_starts_no_call(remaining):
    control = FakeTime().control(seconds=remaining)

    async def forbidden(timeout):
        raise AssertionError("No provider call with insufficient budget")

    with pytest.raises(AppError) as caught:
        await invoke_model(control, forbidden)
    assert caught.value.code == "execution_limit" and not caught.value.retryable
    assert control.attempts == 0


async def test_provider_504_is_preserved_when_retry_cannot_fit():
    clock = FakeTime()
    control = clock.control(seconds=7)

    async def fail(timeout):
        assert timeout == 6
        raise provider(504)

    with pytest.raises(AppError) as caught:
        await invoke_model(control, fail)
    assert caught.value.code == "provider_deadline_exceeded"
    assert caught.value.status == caught.value.provider_status == 504
    assert not clock.delays and caught.value.retryable


async def test_scheduling_delay_and_elapsed_attempts_reduce_admission():
    clock = FakeTime()
    control = clock.control(seconds=10)

    async def delayed_sleep(seconds):
        clock.now += 5

    async def fail(timeout):
        raise provider(503)

    control.sleep = delayed_sleep
    with pytest.raises(AppError) as caught:
        await invoke_model(control, fail)
    assert caught.value.code == "provider_busy" and control.attempts == 1
    clock = FakeTime()
    control = clock.control()
    seen = []

    async def recover(timeout):
        seen.append(timeout)
        clock.now += 20
        if len(seen) == 1:
            raise provider(503)
        return "answer"

    assert await invoke_model(control, recover) == "answer"
    assert seen == [25, 25]
    assert control.remaining() == 18


async def test_terminal_failure_replaces_earlier_provider_metadata():
    clock = FakeTime()
    control = clock.control()
    script = [provider(503), provider(504), httpx.ReadTimeout(PRIVATE_MARKER)]

    async def fail(timeout):
        raise script.pop(0)

    with pytest.raises(AppError) as caught:
        await invoke_model(control, fail)
    assert caught.value.code == "provider_unreachable"
    assert caught.value.provider_status is None


async def test_shared_retry_allowance_and_concurrent_isolation():
    clock = FakeTime()
    first, second = clock.control(limit=2), clock.control(limit=2)
    script = [provider(503), "stage1", provider(504), "stage2"]

    async def invoke(timeout):
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    assert await invoke_model(first, invoke) == "stage1"
    assert await invoke_model(first, invoke) == "stage2"
    assert first.attempts == 4 and first.retries == first.stages == 2
    assert second.attempts == second.retries == second.stages == 0
    with pytest.raises(AppError, match="model call limit"):
        await invoke_model(first, invoke)


@pytest.mark.parametrize("path", ["analytical", "schema"])
@pytest.mark.parametrize("stage", [1, 2])
@pytest.mark.parametrize("status", [503, 504])
async def test_real_agent_stage_retry_preserves_transcript_and_schema(
    monkeypatch, caplog, path, stage, status
):
    clock = FakeTime()
    control = clock.control(
        path, 60 if path == "analytical" else 30, 10 if path == "analytical" else 2
    )
    calls = []

    async def schema(settings):
        calls.append("schema")
        return SchemaResult(tables=[Table(name="game", columns=[], constraints=[])])

    async def dispatch(name, arguments, budget):
        calls.append(name)
        budget.reserve()
        budget.schema_succeeded = True
        return {"ok": True, "data": {"tables": []}, "metadata": {"limitations": []}}

    monkeypatch.setattr("app.agent.get_database_schema", schema)
    monkeypatch.setattr("app.analytical_agent.dispatch", dispatch)
    script = [
        tool_call("get_database_schema", {}),
        AIMessage(content="Grounded answer"),
    ]
    script.insert(stage - 1, provider(status))
    model = AsyncModel(script=script)
    service = ChatService(
        config().model_copy(update={"analytical_tools": path == "analytical"}),
        model=model,
    )
    caplog.set_level(logging.INFO)
    answer, limitations, activity = await service.answer_with_activity(
        PRIVATE_MARKER, control=control
    )
    assert answer == "Grounded answer" and calls == [
        "get_database_schema" if path == "analytical" else "schema"
    ]
    assert control.stages == 2 and control.attempts == 3 and control.retries == 1
    assert model.transcripts[stage - 1] == model.transcripts[stage]
    assert model.options[stage - 1] == model.options[stage]
    assert all(o["max_retries"] == 0 and 1 <= o["timeout"] <= 25 for o in model.options)
    assert len([m for m in model.transcripts[-1] if m["type"] == "tool"]) == 1
    assert clock.delays == [2] and len(activity) == 1
    assert PRIVATE_MARKER not in caplog.text
    events = [
        r.model_execution for r in caplog.records if hasattr(r, "model_execution")
    ]
    assert [e["outcome"] for e in events].count("success") == 2
    assert any(e["completed_tools"] == 1 for e in events)


@pytest.mark.parametrize("fail", [False, True])
async def test_retained_sql_result_is_published_once_after_recovery(monkeypatch, fail):
    from app.analytical_agent import analytical_answer
    from app.query_tools import retain_table_result

    clock = FakeTime()
    control = clock.control()
    budgets, ids, calls = [], [], []
    tables: list[TableAttachment] = []

    async def dispatch(name, arguments, budget):
        budget.reserve()
        calls.append(name)
        if name == "get_database_schema":
            budget.schema_succeeded = True
            return {
                "ok": True,
                "data": {"tables": []},
                "metadata": {"limitations": ["schema limitation"]},
            }
        result = source(truncated=True)
        ids.append(retain_table_result(result, budget))
        budgets.append(budget)
        return result.model_dump(mode="json")

    monkeypatch.setattr("app.analytical_agent.dispatch", dispatch)
    model = AsyncModel(
        script=[
            tool_call("get_database_schema", {}),
            tool_call("execute_sql", {"query": PRIVATE_MARKER}),
            provider(503),
            provider(504) if fail else AIMessage(content="Stored price 1.25."),
            provider(503),
        ]
    )
    limitations: list[str] = []
    activity: list[ToolActivity] = []
    task = analytical_answer(
        config(),
        model,
        "Current price",
        history=[("Price", "Price 1.25")],
        control=control,
        attachments=tables,
        limitations=limitations,
        activity=activity,
    )
    if fail:
        with pytest.raises(AppError) as caught:
            await task
        assert caught.value.code == "provider_busy" and not tables
    else:
        assert await task == "Stored price 1.25."
        assert ids[0] is not None
        assert len(tables) == 1 and tables[0].id.startswith(ids[0])
        assert list(tables[0].rows[0].values()) == source().data.rows[0]
        assert tables[0].metadata.query_truncated
    assert calls == ["get_database_schema", "execute_sql"]
    assert len(budgets) == 1 and budgets[0].calls == 2
    assert "schema limitation" in limitations
    assert len(activity) == 2 and control.game_data_completed
    assert model.transcripts[2] == model.transcripts[3]


async def test_attempt_timer_joins_late_result_before_retry():
    clock = FakeTime()
    started, cancelled, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    calls = []

    async def invoke(timeout):
        calls.append(timeout)
        if len(calls) > 1:
            assert release.is_set()
            return "good"
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            await release.wait()
            return "invalid late result"

    async def expire(task, timeout):
        if len(calls) == 0:
            await started.wait()
            clock.now += timeout
            return False
        return await wait_attempt(task, timeout)

    control = clock.control(wait=expire)
    task = asyncio.create_task(invoke_model(control, invoke))
    await cancelled.wait()
    assert calls == [25] and not task.done()
    release.set()
    assert await task == "good" and calls == [25, 25]
    assert control.retries == 1


@pytest.mark.parametrize("phase", ["io", "backoff"])
async def test_parent_cancellation_joins_work_and_stops_retries(phase):
    entered, stopped = asyncio.Event(), asyncio.Event()
    control = FakeTime().control()

    async def wait(seconds):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    async def invoke(timeout):
        if phase == "backoff":
            raise provider(503)
        await wait(timeout)

    control.sleep = wait
    task = asyncio.create_task(invoke_model(control, invoke))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert stopped.is_set() and control.cancelled and control.attempts == 1


async def test_outer_timer_marks_expiry_before_cancelling_and_discards_late_success():
    clock = FakeTime()
    entered, stopped = asyncio.Event(), asyncio.Event()
    control = clock.control()

    async def work():
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            assert control.expired and not control.cancelled
            stopped.set()
            return "late"

    async def expire(task, seconds):
        await entered.wait()
        clock.now += seconds
        return False

    control.run_wait = expire
    with pytest.raises(AppError) as caught:
        await control.run(work)
    assert caught.value.code == "execution_limit" and stopped.is_set()
    assert caught.value.provider_status is None and not caught.value.retryable


async def test_disconnect_marks_flag_before_cancellation_and_holds_ownership():
    clock = FakeTime()
    control = clock.control()
    entered, released = asyncio.Event(), asyncio.Event()

    class Disconnected:
        async def is_disconnected(self):
            await entered.wait()
            return True

    async def work():
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            assert control.cancelled
            await released.wait()
            control.remaining()
        return ChatResponse(request_id="r", answer="bad", limitations=[])

    task = asyncio.create_task(
        connected(cast(Request, Disconnected()), work(), control=control)
    )
    await entered.wait()
    await asyncio.sleep(0)
    assert not task.done()
    released.set()
    with pytest.raises(AppError) as caught:
        await task
    assert caught.value.code == "request_cancelled"


@pytest.mark.parametrize("stop", ["deadline", "cancel"])
async def test_conversation_guard_preserves_committed_turn_and_cleans_attempt(
    stop, monkeypatch
):
    store = Conversations()
    created = await store.create()
    identifier = created["conversation_id"]
    entry = await store.authorize(identifier, "Bearer " + created["capability"])

    async def answer(message, history):
        return ChatResponse(request_id="r", answer="Good", limitations=[])

    first = str(uuid4())
    store.reserve(entry, first, "first", 0)
    await store.execute(identifier, entry, first, "first", 0, "r", answer)
    entry.busy = False
    original = entry.thread
    clock = FakeTime()
    control = clock.control()
    original_read = store.graph.aget_state

    async def late(config):
        state = await original_read(config)
        if stop == "deadline":
            clock.now = control.deadline
        else:
            control.cancel()
        return state

    monkeypatch.setattr(store.graph, "aget_state", late)
    second = str(uuid4())
    store.reserve(entry, second, "second", 1)
    with pytest.raises(AppError if stop == "deadline" else asyncio.CancelledError):
        await store.execute(
            identifier, entry, second, "second", 1, "r2", answer, control=control
        )
    entry.busy = False
    assert entry.thread == original and entry.revision == len(entry.turns) == 1
    assert set(store.saver.storage) == {original}
    assert all(key[0] == original for key in store.saver.writes)
    assert all(key[0] == original for key in store.saver.blobs)
    await store.close()


@pytest.mark.parametrize("status", [503, 504, 429, 401])
def test_http_failure_replays_identical_safe_body_without_execution(
    monkeypatch, status, caplog
):
    clocks = []

    def make_control(service, request_id):
        clock = FakeTime()
        clocks.append(clock)
        return clock.control(request_id=request_id)

    monkeypatch.setattr("app.factory.execution_control", make_control)
    model = AsyncModel(script=[provider(status)] * 3)
    app = create_app(service=ChatService(config(), model=model), memory_enabled=True)
    caplog.set_level(logging.INFO)
    with TestClient(app) as client:
        created = client.post("/api/conversations", json={}).json()
        headers = {"Authorization": "Bearer " + created["capability"]}
        payload = {
            "message": PRIVATE_MARKER,
            "conversation_id": created["conversation_id"],
            "submission_id": str(uuid4()),
            "expected_revision": 0,
        }
        first = client.post("/api/chat", json=payload, headers=headers)
        count = model.calls
        second = client.post("/api/chat", json=payload, headers=headers)
        assert (
            first.status_code
            == second.status_code
            == (503 if status in {503, 401} else status)
        )
        assert first.json() == second.json() and model.calls == count
        assert len(clocks) == 1
        assert first.json()["error"]["provider_status"] == status
        assert first.headers["x-request-id"] == second.headers["x-request-id"]
        assert (
            first.headers["cache-control"] == "no-store"
            and "retry-after" not in first.headers
        )
        assert "answer" not in first.json()
        state = client.get(
            "/api/conversations/" + created["conversation_id"], headers=headers
        ).json()
        assert state["revision"] == 0 and not state["turns"]
        assert not app.state.conversations.saver.storage
    assert PRIVATE_MARKER not in caplog.text and PRIVATE_MARKER not in json.dumps(
        first.json()
    )


async def test_installed_adapter_and_sdk_send_one_http_request_per_attempt(caplog):
    from google.genai._api_client import retry_args
    from langchain_google_genai import ChatGoogleGenerativeAI

    requests = []

    async def respond(request):
        # Record only safe timeout options, never headers/bodies/URLs wholesale.
        requests.append(
            (request.headers.get("X-Server-Timeout"), request.extensions["timeout"])
        )
        if len(requests) == 1:
            return httpx.Response(
                503, json={"error": {"code": 503, "message": PRIVATE_MARKER}}
            )
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"role": "model", "parts": [{"text": "OK"}]},
                        "finishReason": "STOP",
                    }
                ]
            },
        )

    model = ChatGoogleGenerativeAI(
        model="gemini-3.5-flash-lite",
        google_api_key=PRIVATE_MARKER,
        max_retries=0,
        timeout=25,
        reasoning_effort="low",
        max_output_tokens=1024,
        client_args={"transport": httpx.MockTransport(respond)},
    )
    clock = FakeTime()
    control = clock.control(seconds=15)
    caplog.set_level(logging.INFO)
    try:
        prepared = model._prepare_request(
            [HumanMessage(content="test")], timeout=14, max_retries=0
        )
        options = prepared["config"].http_options
        assert options.timeout == 14000
        assert options.retry_options.attempts == 0
        assert retry_args(options.retry_options)["stop"].max_attempt_number == 1
        answer = await invoke_model(
            control,
            lambda timeout: model.ainvoke(
                PRIVATE_MARKER, timeout=timeout, max_retries=0
            ),
        )
        assert answer.text == "OK"
        assert [header for header, _ in requests] == ["14", "12"]
        assert all(
            set(options.values()) == {int(header)} for header, options in requests
        )
        assert control.attempts == len(requests) == 2
        assert PRIVATE_MARKER not in caplog.text
        assert all(r.exc_info is None for r in caplog.records)
    finally:
        await model.async_client.aclose()
        assert model.client is not None
        model.client.close()


@pytest.mark.parametrize("path", ["analytical", "schema"])
async def test_allowance_shared_between_real_agent_stages(monkeypatch, path):
    calls = []

    async def schema(settings):
        calls.append("schema")
        return SchemaResult(tables=[Table(name="game", columns=[], constraints=[])])

    async def dispatch(name, arguments, budget):
        calls.append(name)
        budget.reserve()
        return {"ok": True, "data": {"tables": []}, "metadata": {"limitations": []}}

    monkeypatch.setattr("app.agent.get_database_schema", schema)
    monkeypatch.setattr("app.analytical_agent.dispatch", dispatch)
    model = AsyncModel(
        script=[
            provider(503),
            tool_call("get_database_schema", {}),
            provider(504),
            provider(503),
        ]
    )
    clock = FakeTime()
    control = clock.control(path, 30, 2)
    tables: list[TableAttachment] = []
    with pytest.raises(AppError) as caught:
        await ChatService(
            config().model_copy(update={"analytical_tools": path == "analytical"}),
            model=model,
        ).answer_with_activity("Schema", control=control, attachments=tables)
    assert caught.value.code == "provider_busy" and caught.value.provider_status == 503
    assert len(calls) == 1 and model.calls == control.attempts == 4
    assert control.stages == control.retries == 2 and not tables
    assert clock.delays == [2, 2]


async def test_retry_hints_share_total_backoff_allowance_across_stages():
    clock = FakeTime()
    control = clock.control()
    script = [provider(503, "4"), "answer1", provider(503, "3")]

    async def invoke(timeout):
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    assert await invoke_model(control, invoke) == "answer1"
    with pytest.raises(AppError) as caught:
        await invoke_model(control, invoke)
    assert caught.value.code == "provider_busy"
    assert clock.delays == [4] and control.retries == 1


@pytest.mark.parametrize("phase", ["backoff", "tool", "publication"])
async def test_deadline_during_local_work_never_publishes(monkeypatch, phase):
    from app.analytical_agent import analytical_answer
    from app.query_tools import retain_table_result
    from app.table_attachments import ResultRegistry

    clock = FakeTime()
    control = clock.control()
    tables: list[TableAttachment] = []

    async def retrieve(name, arguments, budget):
        budget.reserve()
        retain_table_result(source(), budget)
        if phase == "tool":
            clock.now = control.deadline
        return source().model_dump(mode="json")

    async def expired_sleep(seconds):
        clock.now = control.deadline

    real_attachments = ResultRegistry.attachments

    def late_attachments(registry):
        result = real_attachments(registry)
        if phase == "publication":
            clock.now = control.deadline
        return result

    monkeypatch.setattr("app.analytical_agent.dispatch", retrieve)
    monkeypatch.setattr(ResultRegistry, "attachments", late_attachments)
    if phase == "backoff":
        control.sleep = expired_sleep
    model = AsyncModel(
        script=[provider(503)]
        if phase == "backoff"
        else [tool_call("search_games", {}), AIMessage(content="Answer")]
    )
    with pytest.raises(AppError) as caught:
        await analytical_answer(
            config(), model, "Data", control=control, attachments=tables
        )
    assert caught.value.code == "execution_limit" and not caught.value.retryable
    assert caught.value.provider_status is None and not tables


@pytest.mark.parametrize("fail_publication", [False, True])
def test_recovered_http_turn_atomicity_and_success_replay(
    monkeypatch, fail_publication
):
    from app.table_attachments import ResultRegistry

    async def retrieve(*args, **kwargs):
        return source()

    def control(service, request_id):
        return FakeTime().control(request_id=request_id)

    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    monkeypatch.setattr("app.factory.execution_control", control)
    model = AsyncModel(
        script=[
            tool_call("search_games", {}),
            provider(503),
            AIMessage(content="Data explanation"),
        ]
    )
    app = create_app(service=ChatService(config(), model=model), memory_enabled=True)
    publications = []
    real_publish = ResultRegistry.attachments

    def publish(registry):
        publications.append(True)
        if fail_publication:
            raise ValueError(PRIVATE_MARKER)
        return real_publish(registry)

    monkeypatch.setattr(ResultRegistry, "attachments", publish)
    with TestClient(app) as client:
        created = client.post("/api/conversations", json={}).json()
        headers = {"Authorization": "Bearer " + created["capability"]}
        payload = {
            "message": "Data",
            "conversation_id": created["conversation_id"],
            "submission_id": str(uuid4()),
            "expected_revision": 0,
        }
        first = client.post("/api/chat", json=payload, headers=headers)
        second = client.post("/api/chat", json=payload, headers=headers)
        assert (
            first.status_code
            == second.status_code
            == (502 if fail_publication else 200)
        )
        assert first.json() == second.json() and model.calls == 3
        assert len(publications) == 1
        snapshot = client.get(
            "/api/conversations/" + created["conversation_id"], headers=headers
        ).json()
        assert snapshot["revision"] == (0 if fail_publication else 1)
        if fail_publication:
            assert not snapshot["turns"] and not app.state.conversations.saver.storage
            assert "tables" not in first.json()
        else:
            assert len(snapshot["turns"]) == 1
            assert TableAttachment.model_validate(
                first.json()["tables"][0]
            ) == TableAttachment.model_validate(snapshot["turns"][0]["tables"][0])
            assert len(first.json()["tables"]) == 1
    assert PRIVATE_MARKER not in json.dumps(first.json())


async def test_shutdown_marks_control_before_cancelling_provider():
    store = Conversations()
    created = await store.create()
    entry = await store.authorize(
        created["conversation_id"], "Bearer " + created["capability"]
    )
    clock = FakeTime()
    control = clock.control()
    entered, stopped = asyncio.Event(), asyncio.Event()

    async def provider_call(timeout):
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            assert control.cancelled
            stopped.set()
            return "late"

    async def run(message, history):
        answer = await invoke_model(control, provider_call)
        return ChatResponse(request_id="r", answer=answer, limitations=[])

    submission = str(uuid4())
    store.reserve(entry, submission, "question", 0)
    task = asyncio.create_task(
        store.execute(
            created["conversation_id"],
            entry,
            submission,
            "question",
            0,
            "r",
            run,
            control=control,
        )
    )
    await entered.wait()
    await store.close()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert stopped.is_set() and control.attempts == 1
    assert entry.revision == 0 and not entry.turns
    assert not store.tasks and not store.controls
    assert not store.saver.storage and not store.saver.writes and not store.saver.blobs


async def test_concurrent_runs_have_separate_retry_counters():
    first, second = FakeTime().control(), FakeTime().control()

    async def execute(control):
        count = 0

        async def invocation(timeout):
            nonlocal count
            count += 1
            await asyncio.sleep(0)
            if count == 1:
                raise provider(503)
            return "answer"

        return await invoke_model(control, invocation)

    assert await asyncio.gather(execute(first), execute(second)) == ["answer", "answer"]
    assert first.attempts == second.attempts == 2
    assert first.retries == second.retries == 1
    assert first.stages == second.stages == 1


async def test_low_jitter_endpoint_and_multiple_fast_stages_obey_physical_cap():
    clock = FakeTime()
    control = clock.control()
    control.jitter = lambda low, high: low
    failures = 2

    async def invocation(timeout):
        nonlocal failures
        if failures:
            failures -= 1
            raise provider(503)
        return "answer"

    for _ in range(10):
        assert await invoke_model(control, invocation) == "answer"
    assert clock.delays == [1, 2]
    assert control.attempts == 12 and control.stages == 10 and control.retries == 2
    with pytest.raises(AppError, match="model call limit"):
        await invoke_model(control, invocation)
    assert control.attempts == 12


async def test_run_deadline_during_model_io_cannot_recover_late_output():
    clock = FakeTime()
    control = clock.control()
    entered, stopped = asyncio.Event(), asyncio.Event()

    async def invocation(timeout):
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            assert control.expired and not control.cancelled
            stopped.set()
            return "late result"

    async def expire(task, seconds):
        await entered.wait()
        clock.now = control.deadline
        return False

    control.run_wait = expire
    with pytest.raises(AppError) as caught:
        await control.run(lambda: invoke_model(control, invocation))
    assert caught.value.code == "execution_limit" and not caught.value.retryable
    assert control.attempts == 1 and stopped.is_set()


async def test_terminal_attempt_timer_has_no_provider_status():
    clock = FakeTime()
    control = clock.control(seconds=10)

    async def invocation(timeout):
        await asyncio.Event().wait()

    async def expire(task, seconds):
        await asyncio.sleep(0)
        clock.now += seconds
        return False

    control.wait = expire
    with pytest.raises(AppError) as caught:
        await invoke_model(control, invocation)
    assert caught.value.code == "provider_unreachable" and caught.value.retryable
    assert caught.value.provider_status is None and control.attempts == 1
