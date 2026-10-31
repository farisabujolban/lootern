"""Model-call retries with real LangChain paths and deterministic provider failures."""

import asyncio
import json
import logging
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest
from app.agent import ChatService
from app.analytical_agent import AnalyticalTurn
from app.contracts import AppError, ChatResponse, ConversationTurn, SchemaResult, Table
from app.conversations import Conversations
from app.factory import create_app
from app.model_execution import ModelRetries, classify, invoke_model, public_error
from app.table_attachments import TableAttachment
from fastapi.testclient import TestClient
from google.genai.errors import APIError, ClientError, ServerError
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_google_genai.chat_models import (
    ChatGoogleGenerativeAIError,
    GoogleAPIError,
    GoogleAuthenticationError,
)
from pydantic import Field, SecretStr

from tests.fakes import SchemaModel
from tests.test_analytical_agent import config, tool_call
from tests.test_conversations import answer, start, submit
from tests.test_table_attachments import source

PRIVATE_MARKER = "credential-prompt-SQL-schema-result-private-marker"


class FakeTime:
    def __init__(self):
        self.now = 100.0
        self.delays = []

    def monotonic(self):
        return self.now

    async def sleep(self, seconds):
        self.delays.append(seconds)
        self.now += seconds
        await asyncio.sleep(0)

    def budget(self, seconds=60):
        deadline = self.now + seconds
        error = AppError(
            "execution_limit", "The execution deadline was reached.", 504, False
        )

        def remaining():
            if self.now >= deadline:
                raise error
            return deadline - self.now

        return ModelRetries(remaining, error)


@pytest.fixture
def clock(monkeypatch):
    clock = FakeTime()
    # Keep request deadlines and cumulative conversation budgets on one clock.
    # Replace module references, leaving the event loop's real clock untouched.
    fake_time = SimpleNamespace(monotonic=clock.monotonic)
    monkeypatch.setattr("app.conversations.time", fake_time)
    monkeypatch.setattr("app.tool_limits.time", fake_time)
    monkeypatch.setattr("app.model_execution.sleep", clock.sleep)
    monkeypatch.setattr("app.model_execution.time", fake_time, raising=False)
    monkeypatch.setattr(
        "app.model_execution.random.SystemRandom.uniform", lambda self, low, high: high
    )
    return clock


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
        if callable(item):
            item = item(messages)
        return ChatResult(generations=[ChatGeneration(message=item)])


@pytest.mark.parametrize("path", ["analytical", "schema"])
@pytest.mark.parametrize("stage", [1, 2])
@pytest.mark.parametrize("status", [503, 504])
async def test_real_agent_recovers_transient_failure_without_repeating_tool(
    monkeypatch, clock, path, stage, status
):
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
    result, _, activity = await service.answer_with_activity(PRIVATE_MARKER)
    assert result == "Grounded answer" and len(activity) == 1
    assert calls == ["get_database_schema" if path == "analytical" else "schema"]
    assert model.calls == 3 and clock.delays == [2]
    assert model.transcripts[stage - 1] == model.transcripts[stage]
    assert (
        model.options[stage - 1]["tool_choice"] == model.options[stage]["tool_choice"]
    )
    assert all(o["max_retries"] == 0 and 1 <= o["timeout"] <= 25 for o in model.options)
    assert len([m for m in model.transcripts[-1] if m["type"] == "tool"]) == 1


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504])
async def test_retry_exhaustion_is_safe_and_bounded(clock, status, caplog):
    budget = clock.budget()
    seen = []

    async def fail(timeout):
        seen.append(timeout)
        raise provider(status)

    caplog.set_level(logging.INFO)
    with pytest.raises(AppError) as caught:
        await invoke_model(budget, fail)
    assert caught.value.status == {408: 504, 500: 502}.get(status, status)
    assert caught.value.provider_status == status
    assert caught.value.retryable and len(seen) == 3
    assert clock.delays == [2, 4] and budget.retries == 2
    assert PRIVATE_MARKER not in caplog.text and PRIVATE_MARKER not in str(caught.value)


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 409, 413, 422, 499, 501])
async def test_nonretryable_provider_failure_gets_one_attempt(clock, status):
    seen = []

    async def fail(timeout):
        seen.append(timeout)
        raise provider(status)

    with pytest.raises(AppError) as caught:
        await invoke_model(clock.budget(), fail)
    assert len(seen) == 1 and not clock.delays and not caught.value.retryable
    assert caught.value.status == (503 if status in {401, 402, 403, 404} else 502)
    assert caught.value.provider_status == status
    assert PRIVATE_MARKER not in str(caught.value)


@pytest.mark.parametrize(
    "error,retryable",
    [
        (httpx.ConnectError(PRIVATE_MARKER), True),
        (httpx.ConnectTimeout(PRIVATE_MARKER), True),
        (httpx.ReadTimeout(PRIVATE_MARKER), True),
        (httpx.WriteTimeout(PRIVATE_MARKER), True),
        (httpx.PoolTimeout(PRIVATE_MARKER), False),
        (httpx.ReadError(PRIVATE_MARKER), False),
        (TimeoutError(PRIVATE_MARKER), False),
        (ValueError(PRIVATE_MARKER), False),
    ],
)
async def test_transport_and_unknown_failures(clock, error, retryable):
    attempts = []

    async def fail(timeout):
        attempts.append(timeout)
        raise error

    with pytest.raises(AppError) as caught:
        await invoke_model(clock.budget(), fail)
    assert len(attempts) == (3 if retryable else 1)
    assert caught.value.provider_status is None
    assert caught.value.retryable == retryable and PRIVATE_MARKER not in str(
        caught.value
    )


def test_classification_follows_only_trusted_explicit_causes():
    class UntrustedError(Exception):
        code = 503

        def __str__(self):
            raise AssertionError("Never format arbitrary exceptions")

    unrelated = UntrustedError()
    unrelated.__cause__ = provider(503)
    assert not classify(unrelated).retryable
    assert public_error(classify(unrelated)).provider_status is None
    wrapped: Exception = GoogleAuthenticationError(PRIVATE_MARKER)
    wrapped.__cause__ = ClientError(401, {})
    assert classify(wrapped).provider_status == 401
    assert public_error(classify(wrapped)).provider_status == 401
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
    assert (
        public_error(classify(ValueError(PRIVATE_MARKER))).code == "agent_unavailable"
    )


@pytest.mark.parametrize("status", [None, "503", True, 503.0, 399, 600, -1])
def test_invalid_provider_status_is_omitted(status):
    error = APIError(503, {})
    cast(Any, error).code = status
    failure = classify(error)
    assert failure.provider_status is None
    assert public_error(failure).provider_status is None


@pytest.mark.parametrize("path", ["schema", "analytical"])
@pytest.mark.parametrize(
    "status,http_status,code,retryable",
    [
        (400, 502, "provider_request_failed", False),
        (401, 503, "provider_configuration_error", False),
        (408, 504, "provider_request_timeout", True),
        (429, 429, "provider_rate_limited", True),
        (500, 502, "provider_unavailable", True),
        (502, 502, "provider_unavailable", True),
        (503, 503, "provider_busy", True),
        (504, 504, "provider_deadline_exceeded", True),
        (599, 502, "provider_request_failed", False),
    ],
)
def test_provider_status_survives_original_response_and_failure_replay(
    clock, path, status, http_status, code, retryable, caplog
):
    model = AsyncModel(script=[provider(status) for _ in range(6)])
    service = ChatService(
        config().model_copy(update={"analytical_tools": path == "analytical"}),
        model=model,
    )
    app = create_app(service=service, memory_enabled=True)
    caplog.set_level(logging.INFO)
    with TestClient(app) as client:
        created = client.post("/api/conversations", json={}).json()
        identifier = created["conversation_id"]
        headers = {"Authorization": "Bearer " + created["capability"]}
        payload = {
            "message": PRIVATE_MARKER,
            "conversation_id": identifier,
            "submission_id": str(uuid4()),
            "expected_revision": 0,
        }
        first = client.post("/api/chat", json=payload, headers=headers)
        replay = client.post("/api/chat", json=payload, headers=headers)
        assert first.status_code == replay.status_code == http_status
        assert first.json() == replay.json()
        assert first.json()["error"] == {
            "code": code,
            "message": public_error(classify(provider(status))).message,
            "retryable": retryable,
            "provider_status": status,
        }
        assert first.headers["X-Request-ID"] == replay.headers["X-Request-ID"]
        assert first.headers["X-Request-ID"] == first.json()["request_id"]
        assert (
            first.headers["Cache-Control"]
            == replay.headers["Cache-Control"]
            == "no-store"
        )
        assert (
            "Retry-After" not in first.headers and "Retry-After" not in replay.headers
        )
        assert model.calls == (3 if retryable else 1)
        entry = app.state.conversations.entries[identifier]
        assert entry.revision == 0 and not entry.turns
        assert not app.state.conversations.saver.storage
        assert not any(
            isinstance(value, BaseException)
            for value in entry.failures[payload["submission_id"]]
        )
        stateless = client.post("/api/chat", json={"message": PRIVATE_MARKER})
        if classify(provider(status)).availability_failure:
            # Both submissions share the breaker. The second opens it at physical
            # failure five; replay above adds no failures or provider attempts.
            assert stateless.status_code == 503
            assert stateless.json()["error"] == {
                "code": "model_temporarily_unavailable",
                "message": "AI chat is temporarily unavailable. Please try again shortly.",
                "retryable": True,
            }
            assert model.calls == 5
        else:
            assert stateless.status_code == http_status
            assert stateless.json()["error"] == first.json()["error"]
            assert model.calls == (6 if retryable else 2)
    assert PRIVATE_MARKER not in json.dumps(first.json())
    assert PRIVATE_MARKER not in caplog.text


@pytest.mark.parametrize(
    "error,http_status,code,retryable",
    [
        (httpx.ConnectError(PRIVATE_MARKER), 502, "provider_unreachable", True),
        (httpx.ReadTimeout(PRIVATE_MARKER), 502, "provider_unreachable", True),
        (ValueError(PRIVATE_MARKER), 502, "agent_unavailable", False),
        (
            AppError("execution_limit", "The execution limit was reached.", 502, False),
            502,
            "execution_limit",
            False,
        ),
        (
            AppError("request_timeout", "The request timed out.", 504),
            504,
            "request_timeout",
            True,
        ),
        (
            AppError("database_unavailable", "Database unavailable.", 503),
            503,
            "database_unavailable",
            True,
        ),
    ],
)
def test_non_provider_responses_and_replays_omit_provider_status(
    clock, error, http_status, code, retryable
):
    class Service:
        calls = 0

        async def answer(self, message):
            async def fail(timeout):
                self.calls += 1
                raise error

            return await invoke_model(clock.budget(), fail)

    service = Service()
    app = create_app(service=service, memory_enabled=True)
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
        replay = client.post("/api/chat", json=payload, headers=headers)
        assert first.status_code == replay.status_code == http_status
        assert first.json() == replay.json()
        assert set(first.json()["error"]) == {"code", "message", "retryable"}
        assert first.json()["error"]["code"] == code
        assert first.json()["error"]["retryable"] == retryable
        assert service.calls == (3 if isinstance(error, httpx.TransportError) else 1)
        assert PRIVATE_MARKER not in json.dumps(first.json())


@pytest.mark.parametrize(
    "hint,delays",
    [
        (None, [2, 4]),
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
async def test_retry_after_is_respected_or_stops_retries(clock, hint, delays):
    async def fail(timeout):
        raise provider(503, hint)

    with pytest.raises(AppError, match="temporarily busy"):
        await invoke_model(clock.budget(), fail)
    assert clock.delays == delays


async def test_retry_allowance_is_shared_between_stages_and_isolated_per_request(
    clock, caplog
):
    caplog.set_level(logging.INFO)
    first, second = clock.budget(), clock.budget()
    script = [provider(503), "first", provider(504), "second", provider(503)]

    async def invoke(timeout):
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    assert await invoke_model(first, invoke) == "first"
    assert await invoke_model(first, invoke) == "second"
    with pytest.raises(AppError, match="temporarily busy"):
        await invoke_model(first, invoke)
    assert first.retries == 2 and second.retries == 0 and clock.delays == [2, 2]
    exhausted = execution_logs(caplog, "model_retry_exhausted")
    assert len(exhausted) == 1
    assert exhausted[0].request_id == first.request_id
    assert (
        exhausted[0].model_stage,
        exhausted[0].physical_attempt,
        exhausted[0].shared_retry_count,
        exhausted[0].reason,
    ) == (3, 1, 2, "shared_retry_limit")


@pytest.mark.parametrize(
    "remaining,timeout", [(60, 25), (25, 24), (10.9, 10), (1.5, 1)]
)
async def test_sdk_timeout_fits_remaining_deadline(clock, remaining, timeout):
    seen = []

    async def success(actual):
        seen.append(actual)
        return "answer"

    assert await invoke_model(clock.budget(remaining), success) == "answer"
    assert seen == [timeout]


@pytest.mark.parametrize("remaining", [0, 0.49, 1.49])
async def test_insufficient_initial_budget_starts_no_call(clock, remaining):
    async def forbidden(timeout):
        raise AssertionError("Insufficient budget must prevent model I/O")

    with pytest.raises(AppError) as caught:
        await invoke_model(clock.budget(remaining), forbidden)
    assert caught.value.code == "execution_limit"


@pytest.mark.parametrize("oversleep", [False, True])
async def test_no_retry_without_enough_deadline_for_delay_and_call(
    clock, monkeypatch, oversleep, caplog
):
    caplog.set_level(logging.INFO)
    attempts = []

    async def fail(timeout):
        attempts.append(timeout)
        raise provider(504)

    async def delayed_sleep(seconds):
        clock.now += 6

    if oversleep:
        monkeypatch.setattr("app.model_execution.sleep", delayed_sleep)
    with pytest.raises(AppError) as caught:
        await invoke_model(clock.budget(10 if oversleep else 7), fail)
    assert caught.value.code == "provider_deadline_exceeded"
    assert caught.value.retryable and len(attempts) == 1
    refused = execution_logs(caplog, "model_retry_refused")
    assert len(refused) == 1
    assert refused[0].reason == (
        "remaining_budget_after_backoff" if oversleep else "remaining_budget"
    )
    assert refused[0].physical_attempt == 1 and refused[0].shared_retry_count == 0


@pytest.mark.parametrize("path", ["analytical", "schema"])
async def test_late_model_success_after_deadline_is_rejected(monkeypatch, clock, path):
    async def late(self, messages, **kwargs):
        clock.now += 61
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content="late"))]
        )

    monkeypatch.setattr(AsyncModel, "_agenerate", late)
    with pytest.raises(AppError) as caught:
        await ChatService(
            config().model_copy(update={"analytical_tools": path == "analytical"}),
            model=AsyncModel(),
        ).answer("Schema")
    assert caught.value.code == (
        "execution_limit" if path == "analytical" else "request_timeout"
    )


@pytest.mark.parametrize("phase", ["model", "tool", "backoff"])
@pytest.mark.parametrize("path", ["analytical", "schema"])
async def test_cancellation_joins_work_and_prevents_retry_or_dispatch(
    monkeypatch, phase, path, caplog
):
    caplog.set_level(logging.INFO)
    entered, cleaning, released = asyncio.Event(), asyncio.Event(), asyncio.Event()
    calls = []

    async def late(*args, **kwargs):
        calls.append(True)
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cleaning.set()
            await released.wait()
            return {"ok": True, "data": {"tables": []}, "metadata": {"limitations": []}}

    if phase == "model":

        async def model_late(self, messages, **kwargs):
            await late()
            return ChatResult(
                generations=[
                    ChatGeneration(message=tool_call("get_database_schema", {}))
                ]
            )

        monkeypatch.setattr(AsyncModel, "_agenerate", model_late)
    elif phase == "tool":
        monkeypatch.setattr(
            "app.analytical_agent.dispatch"
            if path == "analytical"
            else "app.agent.get_database_schema",
            late,
        )
    else:
        monkeypatch.setattr("app.model_execution.sleep", late)
    model = AsyncModel(
        script=[provider(503)]
        if phase == "backoff"
        else [tool_call("get_database_schema", {})]
    )
    service = ChatService(
        config().model_copy(update={"analytical_tools": path == "analytical"}),
        model=model,
    )
    task = asyncio.create_task(service.answer("Schema"))
    await entered.wait()
    task.cancel()
    await cleaning.wait()
    assert not task.done()
    released.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert calls == [True] and model.calls == (0 if phase == "model" else 1)
    records = execution_logs(caplog)
    cancelled = execution_logs(caplog, "execution_cancelled")
    assert len(cancelled) == 1 and cancelled[0].path == path
    assert len({r.request_id for r in records}) == 1
    assert not execution_logs(caplog, "execution_deadline_expired")
    assert not execution_logs(caplog, "model_retry_exhausted")
    if phase != "tool":
        stage = execution_logs(caplog, "model_stage_cancelled")
        assert len(stage) == 1
        assert (
            stage[0].model_stage,
            stage[0].physical_attempt,
            stage[0].shared_retry_count,
            stage[0].phase,
        ) == (1, 1, 0, phase)
        assert records[-1].event == "execution_cancelled"
    else:
        assert not execution_logs(caplog, "model_stage_cancelled")


async def test_cancelled_checkpoint_cannot_publish_late_result(monkeypatch):
    store = Conversations()
    identifier, entry = await start(store)
    await submit(store, identifier, entry)
    original = entry.thread
    real = store.graph.aget_state
    entered, release = asyncio.Event(), asyncio.Event()

    async def late(config):
        state = await real(config)
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()
            return state

    monkeypatch.setattr(store.graph, "aget_state", late)
    task = asyncio.create_task(submit(store, identifier, entry, runner=answer))
    await entered.wait()
    task.cancel()
    assert entry.busy
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert entry.thread == original and entry.revision == len(entry.turns) == 1
    assert set(store.saver.storage) == {original}
    assert all(key[0] == original for key in store.saver.writes)
    assert all(key[0] == original for key in store.saver.blobs)
    await store.close()


@pytest.mark.parametrize("fail", [False, True])
@pytest.mark.parametrize("selection", ["none", "before_retry", "after_retry"])
def test_completed_sql_work_is_retained_once_and_conversation_replays(
    monkeypatch, clock, fail, selection
):
    calls = []
    budgets = []

    async def retrieve(*args, **kwargs):
        calls.append("sql")
        budgets.append(args[1])
        return source()

    async def schema(settings):
        calls.append("schema")
        return SchemaResult(tables=[Table(name="game", columns=[], constraints=[])])

    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    monkeypatch.setattr("app.query_tools.get_database_schema", schema)

    def select_table(messages):
        result = next(
            json.loads(item.text)
            for item in reversed(messages)
            if isinstance(item, ToolMessage)
            and json.loads(item.text).get("metadata", {}).get("table_result")
        )
        reference = result["metadata"]["table_result"]
        return tool_call(
            "display_table",
            {
                "result_id": reference["result_id"],
                "column_keys": [column["key"] for column in reference["columns"]],
            },
        )

    script: list[Any] = [
        tool_call("get_database_schema", {}),
        tool_call("execute_sql", {"query": "SELECT 1"}),
    ]
    if selection == "before_retry":
        script.append(select_table)
    retry_index = len(script)
    script.append(provider(503))
    if fail:
        script.extend([provider(504), provider(503)])
    else:
        if selection == "after_retry":
            script.append(select_table)
        script.append(AIMessage(content="Data explanation"))
    model = AsyncModel(script=script)
    app = create_app(service=ChatService(config(), model=model), memory_enabled=True)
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
        assert first.status_code == second.status_code == (503 if fail else 200)
        assert first.json() == second.json() and calls == ["schema", "sql"]
        assert model.calls == len(script)
        assert model.transcripts[retry_index] == model.transcripts[retry_index + 1]
        snapshot = client.get(
            "/api/conversations/" + created["conversation_id"], headers=headers
        ).json()
        assert snapshot["revision"] == (0 if fail else 1)
        if fail:
            assert not snapshot["turns"] and not app.state.conversations.saver.storage
            assert first.json()["error"]["provider_status"] == 503
            assert "tables" not in first.json()
        elif selection == "none":
            assert first.json()["tables"] == snapshot["turns"][0]["tables"] == []
        else:
            assert len(first.json()["tables"]) == 1
            assert (
                sum(
                    item["name"] == "display_table"
                    for item in first.json()["tool_calls"]
                )
                == 1
            )
            assert TableAttachment.model_validate(
                first.json()["tables"][0]
            ) == TableAttachment.model_validate(snapshot["turns"][0]["tables"][0])
    assert len(budgets) == 1
    assert budgets[0].results._results == {}
    assert budgets[0].results.attachments() == []
    assert PRIVATE_MARKER not in json.dumps(first.json())


async def test_installed_sdk_sends_one_http_request_per_attempt(clock, caplog):
    from google.genai._api_client import retry_args
    from langchain_google_genai import ChatGoogleGenerativeAI

    requests = []

    async def respond(request):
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
        client_args={"transport": httpx.MockTransport(respond)},
    )
    caplog.set_level(logging.INFO)
    try:
        prepared = model._prepare_request(
            [HumanMessage(content="test")], timeout=14, max_retries=0
        )
        options = prepared["config"].http_options
        assert options.timeout == 14000 and options.retry_options.attempts == 0
        assert retry_args(options.retry_options)["stop"].max_attempt_number == 1
        result = await invoke_model(
            clock.budget(15),
            lambda timeout: model.ainvoke(
                PRIVATE_MARKER, timeout=timeout, max_retries=0
            ),
        )
        assert result.text == "OK"
        assert [header for header, _ in requests] == ["14", "12"]
        assert all(
            set(options.values()) == {int(header)} for header, options in requests
        )
        assert PRIVATE_MARKER not in caplog.text
    finally:
        await model.async_client.aclose()
        assert model.client is not None
        model.client.close()


def deadline_service(monkeypatch, path):
    async def schema(settings):
        return SchemaResult(tables=[Table(name="game", columns=[], constraints=[])])

    async def retrieve(*args, **kwargs):
        return source()

    monkeypatch.setattr("app.agent.get_database_schema", schema)
    monkeypatch.setattr("app.query_tools.get_database_schema", schema)
    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    script = [tool_call("get_database_schema", {})]
    if path == "analytical":
        script.append(tool_call("execute_sql", {"query": "SELECT 1"}))
    script.append(AIMessage(content="Grounded answer"))
    model = AsyncModel(script=script * 3)
    return ChatService(
        config().model_copy(update={"analytical_tools": path == "analytical"}),
        model=model,
    ), model


def delay_publication(patch, store, expire, phase):
    if phase == "checkpoint_write":
        real_put = store.saver.aput

        async def late_put(config, checkpoint, *args):
            result = await real_put(config, checkpoint, *args)
            if checkpoint["channel_values"].get("response"):
                expire()
            return result

        patch.setattr(store.saver, "aput", late_put)
    elif phase == "checkpoint_read":
        real_read = store.graph.aget_state

        async def late_read(config):
            state = await real_read(config)
            expire()
            return state

        patch.setattr(store.graph, "aget_state", late_read)
    else:
        real_validate = ConversationTurn.model_validate
        response_validated = []
        real_response = ChatResponse.model_validate

        def validate_response(value, *args, **kwargs):
            response = real_response(value, *args, **kwargs)
            response_validated.append(True)
            return response

        def late_validate(value, *args, **kwargs):
            turn = real_validate(value, *args, **kwargs)
            if response_validated and turn.revision == 2:
                expire()
            return turn

        patch.setattr(ChatResponse, "model_validate", validate_response)
        patch.setattr(ConversationTurn, "model_validate", late_validate)


@pytest.mark.parametrize("path", ["schema", "analytical"])
@pytest.mark.parametrize("phase", ["checkpoint_write", "checkpoint_read", "validation"])
def test_conversation_deadline_covers_checkpoints_and_final_validation(
    monkeypatch, clock, path, phase, caplog
):
    caplog.set_level(logging.INFO)
    service, model = deadline_service(monkeypatch, path)
    app = create_app(
        service=service,
        memory_enabled=True,
    )
    store = app.state.conversations
    with TestClient(app) as client:
        created = client.post("/api/conversations", json={}).json()
        identifier = created["conversation_id"]
        headers = {"Authorization": "Bearer " + created["capability"]}
        payload = {
            "message": "Data",
            "conversation_id": identifier,
            "submission_id": str(uuid4()),
            "expected_revision": 0,
        }
        first = client.post("/api/chat", json=payload, headers=headers)
        assert first.status_code == 200
        entry = store.entries[identifier]
        original = entry.thread
        snapshot = store.snapshot(identifier, entry).model_dump()
        touched = entry.touched
        failed_payload = {
            **payload,
            "submission_id": str(uuid4()),
            "expected_revision": 1,
        }

        with monkeypatch.context() as patch:

            def expire():
                clock.now += 60 if path == "analytical" else 30

            delay_publication(patch, store, expire, phase)

            failed = client.post("/api/chat", json=failed_payload, headers=headers)

        assert failed.status_code == 504, failed.text
        expired = execution_logs(caplog, "execution_deadline_expired")
        assert len(expired) == 1
        assert expired[0].request_id == failed.json()["request_id"]
        assert expired[0].path == path and expired[0].remaining_budget_ms == 0
        assert "provider_status" not in failed.json()["error"]
        assert failed.json()["error"]["code"] == (
            "execution_limit" if path == "analytical" else "request_timeout"
        )
        assert "answer" not in failed.json() and "tables" not in failed.json()
        current = store.snapshot(identifier, entry).model_dump()
        assert current["attempt"]["status"] == "failed"
        assert current["attempt"]["request_id"] == failed.json()["request_id"]
        assert current["attempt"]["clarification"] is None
        # Failure metadata changes, while every committed-history field stays intact.
        assert {key: value for key, value in current.items() if key != "attempt"} == {
            key: value for key, value in snapshot.items() if key != "attempt"
        }
        assert entry.thread == original and entry.touched == touched and not entry.busy
        assert app.state.admission.active_runs == 0
        assert set(store.saver.storage) == {original}
        assert all(key[0] == original for key in store.saver.writes)
        assert all(key[0] == original for key in store.saver.blobs)
        calls = model.calls
        replay = client.post("/api/chat", json=failed_payload, headers=headers)
        assert replay.status_code == 504 and replay.json() == failed.json()
        committed_replay = client.post("/api/chat", json=payload, headers=headers)
        assert committed_replay.json() == first.json() and model.calls == calls
        retry = client.post(
            "/api/chat",
            json={**failed_payload, "submission_id": str(uuid4())},
            headers=headers,
        )
        assert retry.status_code == 200 and retry.json()["revision"] == 2


async def checkpoint_cancellation(entered, cleaning, release):
    entered.set()
    try:
        await release.wait()
    except asyncio.CancelledError:
        cleaning.set()
        await release.wait()


@pytest.mark.parametrize("path", ["schema", "analytical"])
@pytest.mark.parametrize("phase", ["checkpoint_write", "checkpoint_read"])
async def test_checkpoint_timeout_joins_work_before_releasing_reservations(
    monkeypatch, clock, path, phase, caplog
):
    caplog.set_level(logging.INFO)
    service, model = deadline_service(monkeypatch, path)
    app = create_app(service=service, memory_enabled=True)
    store = app.state.conversations
    entered, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    waits = []
    real_wait_for = asyncio.wait_for

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = (await client.post("/api/conversations", json={})).json()
        identifier = created["conversation_id"]
        headers = {"Authorization": "Bearer " + created["capability"]}
        payload = {
            "message": "Data",
            "conversation_id": identifier,
            "submission_id": str(uuid4()),
            "expected_revision": 0,
        }
        first = await client.post("/api/chat", json=payload, headers=headers)
        assert first.status_code == 200
        entry = store.entries[identifier]
        original = entry.thread
        failed_payload = {
            **payload,
            "submission_id": str(uuid4()),
            "expected_revision": 1,
        }
        wait_index = 1 if phase == "checkpoint_write" else 2

        async def expire_wait(work, timeout):
            waits.append(timeout)
            # Graph boundaries differ by path. Trigger at the selected checkpoint
            # operation, rather than counting unrelated deadline wrappers.
            task = asyncio.ensure_future(work)
            checkpoint_entered = asyncio.create_task(entered.wait())
            try:
                done, _ = await asyncio.wait(
                    {task, checkpoint_entered}, return_when=asyncio.FIRST_COMPLETED
                )
                if task in done:
                    return await task
                clock.now += timeout
                return await real_wait_for(task, timeout=0)
            finally:
                checkpoint_entered.cancel()
                await asyncio.gather(checkpoint_entered, return_exceptions=True)

        real_put = store.saver.aput
        real_read = store.graph.aget_state
        real_invoke = store.graph.ainvoke

        async def cancelled_graph(*args, **kwargs):
            try:
                return await real_invoke(*args, **kwargs)
            except asyncio.CancelledError:
                cleaning.set()
                raise

        async def late_put(config, checkpoint, *args):
            if checkpoint["channel_values"].get("response"):
                await checkpoint_cancellation(entered, cleaning, release)
            return await real_put(config, checkpoint, *args)

        async def late_read(config):
            state = await real_read(config)
            await checkpoint_cancellation(entered, cleaning, release)
            return state

        with monkeypatch.context() as patch:
            # Advance time only once after the answer's model work.
            real_answer = service.answer_with_activity

            async def delayed_answer(*args, **kwargs):
                result = await real_answer(*args, **kwargs)
                clock.now += 7
                return result

            real_validation = AnalyticalTurn.validate_response

            def delayed_validation(self, state):
                result = real_validation(self, state)
                clock.now += 7
                return result

            patch.setattr(AnalyticalTurn, "validate_response", delayed_validation)
            patch.setattr(service, "answer_with_activity", delayed_answer)
            patch.setattr(store.graph, "ainvoke", cancelled_graph)
            patch.setattr("app.model_execution.wait_for", expire_wait)
            patch.setattr(
                store.saver if phase == "checkpoint_write" else store.graph,
                "aput" if phase == "checkpoint_write" else "aget_state",
                late_put if phase == "checkpoint_write" else late_read,
            )
            pending = asyncio.create_task(
                client.post("/api/chat", json=failed_payload, headers=headers)
            )
            try:
                await real_wait_for(cleaning.wait(), 5)
                done, _ = await asyncio.wait({pending}, timeout=0.05)
                assert pending not in done, "Checkpoint work still owns the reservation"
                assert entry.busy
                assert app.state.admission.active_runs == 1
                assert entry.revision == 1 and entry.thread == original
                total = 30 if path == "schema" else 60
                assert waits[0] == total
                assert (
                    waits == [total]
                    if wait_index == 1
                    else waits[1:] == [total - 7] * (len(waits) - 1)
                )
                release.set()
                failed = await real_wait_for(pending, 5)
            finally:
                release.set()
                await asyncio.gather(pending, return_exceptions=True)
        assert failed.status_code == 504
        assert "provider_status" not in failed.json()["error"]
        assert "answer" not in failed.json() and "tables" not in failed.json()
        assert not entry.busy and app.state.admission.active_runs == 0
        assert entry.revision == 1 and entry.thread == original
        assert set(store.saver.storage) == {original}
        assert all(key[0] == original for key in store.saver.writes)
        assert all(key[0] == original for key in store.saver.blobs)
        calls = model.calls
        replay = await client.post("/api/chat", json=failed_payload, headers=headers)
        assert replay.status_code == 504 and replay.json() == failed.json()
        assert model.calls == calls
    await store.close()


def execution_logs(caplog, event=None):
    records = [record for record in caplog.records if hasattr(record, "event")]
    assert PRIVATE_MARKER not in caplog.text
    assert PRIVATE_MARKER not in repr([vars(record) for record in records])
    return records if event is None else [r for r in records if r.event == event]


@pytest.mark.parametrize("path", ["schema", "analytical"])
@pytest.mark.parametrize("stage", [1, 2])
async def test_execution_log_recovery_fields(monkeypatch, clock, caplog, path, stage):
    service, _ = deadline_service(monkeypatch, path)
    script = [tool_call("get_database_schema", {}), AIMessage(content=PRIVATE_MARKER)]
    script.insert(stage - 1, provider(503))
    service.model = AsyncModel(script=script)
    deadline = service.execution_deadline()
    deadline.request_id = "recovery-request"
    caplog.set_level(logging.INFO)
    await service.answer_with_activity(PRIVATE_MARKER, deadline=deadline)
    records = execution_logs(caplog)
    assert [r.event for r in records] == (
        ["model_attempt_started", "model_attempt_succeeded"] * (stage - 1)
        + [
            "model_attempt_started",
            "model_attempt_failed",
            "model_retry_scheduled",
            "model_attempt_started",
            "model_attempt_succeeded",
        ]
        + ["model_attempt_started", "model_attempt_succeeded"] * (2 - stage)
    )
    assert {r.request_id for r in records} == {"recovery-request"}
    assert {r.path for r in records} == {path}
    assert [
        (r.model_stage, r.physical_attempt, r.shared_retry_count)
        for r in execution_logs(caplog, "model_attempt_started")
    ] == (
        [(1, 1, 0), (1, 2, 1), (2, 1, 1)]
        if stage == 1
        else [(1, 1, 0), (2, 1, 0), (2, 2, 1)]
    )
    failure = execution_logs(caplog, "model_attempt_failed")[0]
    retry = execution_logs(caplog, "model_retry_scheduled")[0]
    assert failure.failure_kind == retry.failure_kind == "provider_http"
    assert failure.provider_status == retry.provider_status == 503
    assert retry.backoff_delay_ms == 2000
    total = 30000 if path == "schema" else 60000
    before_backoff = 3 if stage == 1 else 5
    assert [r.remaining_budget_ms for r in records] == (
        [total] * before_backoff + [total - 2000] * (len(records) - before_backoff)
    )
    assert all(r.duration_ms == 0 for r in records)
    assert all(
        1 <= r.timeout_seconds <= 25
        for r in execution_logs(caplog, "model_attempt_started")
    )


@pytest.mark.parametrize("path", ["schema", "analytical"])
@pytest.mark.parametrize("status", [503, 504])
def test_execution_log_exhaustion_and_replay(clock, caplog, path, status):
    service = ChatService(
        config().model_copy(update={"analytical_tools": path == "analytical"}),
        model=AsyncModel(script=[provider(status)] * 3),
    )
    app = create_app(service=service, memory_enabled=True)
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
        original_id = first.json()["request_id"]
        before_replay = len(execution_logs(caplog))
        replay = client.post("/api/chat", json=payload, headers=headers)
        assert first.json() == replay.json()
        records = execution_logs(caplog)
        assert len(records) == before_replay + 1
        assert {r.request_id for r in records} == {original_id}
        replay_log = records[-1]
        assert (
            replay_log.event == "execution_replayed" and replay_log.outcome == "failure"
        )
        assert replay_log.attempt_id != original_id
        exhausted = execution_logs(caplog, "model_retry_exhausted")
        assert len(exhausted) == 1
        assert (
            exhausted[0].model_stage,
            exhausted[0].physical_attempt,
            exhausted[0].shared_retry_count,
            exhausted[0].reason,
        ) == (1, 3, 2, "attempt_limit")
        assert exhausted[0].provider_status == status
        assert [
            r.backoff_delay_ms for r in execution_logs(caplog, "model_retry_scheduled")
        ] == [2000, 4000]
        assert [
            r.remaining_budget_ms
            for r in execution_logs(caplog, "model_attempt_started")
        ] == ([30000, 28000, 24000] if path == "schema" else [60000, 58000, 54000])
        assert created["capability"] not in caplog.text
        assert created["conversation_id"] not in repr([vars(r) for r in records])
        assert payload["submission_id"] not in caplog.text


@pytest.mark.parametrize("path", ["schema", "analytical"])
async def test_execution_log_deadline_after_model(monkeypatch, clock, caplog, path):
    async def late(self, messages, **kwargs):
        clock.now += 61
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content=PRIVATE_MARKER))]
        )

    monkeypatch.setattr(AsyncModel, "_agenerate", late)
    service = ChatService(
        config().model_copy(update={"analytical_tools": path == "analytical"}),
        model=AsyncModel(),
    )
    caplog.set_level(logging.INFO)
    with pytest.raises(AppError):
        await service.answer(PRIVATE_MARKER)
    records = execution_logs(caplog)
    assert len(execution_logs(caplog, "execution_deadline_expired")) == 1
    assert len(execution_logs(caplog, "model_deadline_expired")) == 1
    assert not execution_logs(caplog, "model_attempt_succeeded")
    assert not execution_logs(caplog, "model_retry_scheduled")
    assert len({r.request_id for r in records}) == 1
    for record in records[1:]:
        assert record.remaining_budget_ms == 0
        assert record.duration_ms == 61000


@pytest.mark.parametrize("path", ["schema", "analytical"])
async def test_execution_log_concurrent_http_requests(monkeypatch, clock, caplog, path):
    entered = {marker: asyncio.Event() for marker in ("first", "second")}
    counts = {marker: 0 for marker in entered}

    async def generate(self, messages, **kwargs):
        marker = next(m.content for m in messages if isinstance(m, HumanMessage))
        assert isinstance(marker, str)
        marker = marker.split(":")[0]
        counts[marker] += 1
        count = counts[marker]
        if count == 1:
            entered[marker].set()
            await entered["second" if marker == "first" else "first"].wait()
            raise provider(503 if marker == "first" else 504)
        result = (
            tool_call("get_database_schema", {})
            if count == 2
            else AIMessage(content="Done")
        )
        return ChatResult(generations=[ChatGeneration(message=result)])

    service, _ = deadline_service(monkeypatch, path)
    monkeypatch.setattr(AsyncModel, "_agenerate", generate)
    app = create_app(service=service)
    caplog.set_level(logging.INFO)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        responses = await asyncio.gather(
            *(
                client.post(
                    "/api/chat", json={"message": marker + ":" + PRIVATE_MARKER}
                )
                for marker in entered
            )
        )
        assert [r.status_code for r in responses] == [200, 200]
        ids = [r.json()["request_id"] for r in responses]
        assert len(set(ids)) == 2
        for identifier, status in zip(ids, (503, 504), strict=True):
            records = [r for r in execution_logs(caplog) if r.request_id == identifier]
            assert [r.event for r in records] == [
                "model_attempt_started",
                "model_attempt_failed",
                "model_retry_scheduled",
                "model_attempt_started",
                "model_attempt_succeeded",
                "model_attempt_started",
                "model_attempt_succeeded",
            ]
            assert [
                r.provider_status for r in records if hasattr(r, "provider_status")
            ] == [status, status]
            assert [
                (r.model_stage, r.physical_attempt, r.shared_retry_count)
                for r in records
                if r.event == "model_attempt_started"
            ] == [(1, 1, 0), (1, 2, 1), (2, 1, 1)]
            assert {r.path for r in records} == {path}
        caplog.clear()
        following = await client.post(
            "/api/chat", json={"message": "first:" + PRIVATE_MARKER}
        )
        # The fake is already at the final-answer stage; the new request fails grounding.
        assert following.status_code == 502
        assert not set(ids) & {r.request_id for r in execution_logs(caplog)}


@pytest.mark.parametrize(
    "status,hint,seconds,reason",
    [
        (401, None, 60, "nonretryable"),
        (503, "bad", 60, "retry_hint"),
        (503, "3", 60, "backoff_limit"),
        (503, None, 7, "remaining_budget"),
    ],
)
async def test_execution_log_retry_refusal(
    clock, caplog, status, hint, seconds, reason
):
    caplog.set_level(logging.INFO)

    async def fail(timeout):
        raise provider(status, hint)

    with pytest.raises(AppError):
        await invoke_model(clock.budget(seconds), fail)
    refused = execution_logs(caplog, "model_retry_refused")
    assert len(refused) == 1
    assert refused[0].reason == reason and refused[0].provider_status == status
    assert refused[0].failure_kind == "provider_http"
    assert not execution_logs(caplog, "model_retry_exhausted")


@pytest.mark.parametrize("status", [None, "503", True, 503.0, 399, 600])
async def test_execution_logs_validate_provider_status(clock, caplog, status):
    error = APIError(503, {"message": PRIVATE_MARKER})
    cast(Any, error).code = status
    caplog.set_level(logging.INFO)

    async def fail(timeout):
        raise error

    with pytest.raises(AppError):
        await invoke_model(clock.budget(), fail)
    failed = execution_logs(caplog, "model_attempt_failed")
    assert len(failed) == 1
    assert failed[0].failure_kind == "unknown" and failed[0].provider_status is None


async def test_execution_logs_measure_attempt_duration(clock, caplog):
    caplog.set_level(logging.INFO)

    async def succeed(timeout):
        clock.now += 0.125
        return PRIVATE_MARKER

    assert await invoke_model(clock.budget(), succeed) == PRIVATE_MARKER
    records = execution_logs(caplog)
    assert [r.duration_ms for r in records] == [0, 125]
    assert [r.remaining_budget_ms for r in records] == [60000, 59875]


async def test_execution_logging_failure_preserves_outcomes(monkeypatch, clock):
    def broken_logger(*args, **kwargs):
        raise RuntimeError(PRIVATE_MARKER)

    monkeypatch.setattr("app.model_execution.logger.info", broken_logger)
    count = 0

    async def recover(timeout):
        nonlocal count
        count += 1
        if count == 1:
            raise provider(503)
        return PRIVATE_MARKER

    assert await invoke_model(clock.budget(), recover) == PRIVATE_MARKER
    assert count == 2 and clock.delays == [2]

    async def fail(timeout):
        raise provider(504)

    with pytest.raises(AppError) as caught:
        await invoke_model(clock.budget(), fail)
    assert caught.value.provider_status == 504
    entered, joined = asyncio.Event(), asyncio.Event()

    async def pending(timeout):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            joined.set()

    task = asyncio.create_task(invoke_model(clock.budget(), pending))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert joined.is_set()
    with pytest.raises(AppError) as caught:
        await invoke_model(clock.budget(0), recover)
    assert caught.value.code == "execution_limit" and count == 2


@pytest.mark.parametrize("path", ["schema", "analytical"])
async def test_execution_logs_exclude_sensitive_inputs(
    monkeypatch, clock, caplog, path
):
    markers = {
        name: "private-" + name + "-marker"
        for name in (
            "prompt",
            "conversation",
            "schema",
            "sql",
            "results",
            "credential",
            "provider-payload",
        )
    }

    async def schema(settings):
        return SchemaResult(
            tables=[Table(name=markers["schema"], columns=[], constraints=[])]
        )

    async def dispatch(name, arguments, budget):
        budget.reserve()
        return {
            "ok": True,
            "data": {
                "tables": [{"name": markers["schema"]}],
                "rows": [[markers["results"]]],
            },
            "metadata": {"limitations": [], "returned_rows": 1, "truncated": False},
        }

    monkeypatch.setattr("app.agent.get_database_schema", schema)
    monkeypatch.setattr("app.analytical_agent.dispatch", dispatch)
    script = [
        APIError(503, {"message": markers["provider-payload"]}),
        tool_call("get_database_schema", {}),
    ]
    if path == "analytical":
        script.append(tool_call("execute_sql", {"query": markers["sql"]}))
    script.append(AIMessage(content=markers["results"]))
    service = ChatService(
        config().model_copy(
            update={
                "analytical_tools": path == "analytical",
                "api_key": SecretStr(markers["credential"]),
            }
        ),
        model=AsyncModel(script=script),
    )
    caplog.set_level(logging.INFO)
    await service.answer_with_activity(
        markers["prompt"], history=[(markers["conversation"], markers["credential"])]
    )
    records = execution_logs(caplog)
    assert records
    captured = caplog.text + repr([vars(r) for r in caplog.records])
    assert not any(marker in captured for marker in markers.values())


async def test_external_cancellation_remains_cancellation_after_slow_cleanup(
    monkeypatch, clock, caplog
):
    from app.model_execution import ExecutionDeadline

    deadline = ExecutionDeadline()
    entered = asyncio.Event()

    async def pending():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            clock.now += 31

    caplog.set_level(logging.INFO)
    task = asyncio.create_task(deadline.wait(pending))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    cancelled = execution_logs(caplog, "execution_cancelled")
    assert len(cancelled) == 1 and cancelled[0].remaining_budget_ms == 0
    assert cancelled[0].duration_ms == 31000
    assert not execution_logs(caplog, "execution_deadline_expired")


@pytest.mark.parametrize("path", ["schema", "analytical"])
def test_execution_log_successful_replay_links_original_request(
    monkeypatch, clock, caplog, path
):
    service, model = deadline_service(monkeypatch, path)
    app = create_app(service=service, memory_enabled=True)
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
        assert first.status_code == 200
        calls = model.calls
        count = len(execution_logs(caplog))
        replay = client.post("/api/chat", json=payload, headers=headers)
        assert replay.json() == first.json() and calls == model.calls
        records = execution_logs(caplog)
        assert len(records) == count + 1
        assert {r.request_id for r in records} == {first.json()["request_id"]}
        assert (
            records[-1].event == "execution_replayed"
            and records[-1].outcome == "success"
        )
        assert records[-1].attempt_id != records[-1].request_id
        assert created["capability"] not in caplog.text
