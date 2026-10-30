"""Real LangGraph interrupts with deterministic model and validated tool fixtures."""

import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, TypedDict, cast
from uuid import uuid4

import httpx
import pytest
from app import factory
from app.admission import AdmissionSettings
from app.agent import ChatService
from app.analytical_agent import AnalyticalState, AnalyticalTurn, prepare_context
from app.clarification import CancelClarification, QuestionAnswer, SubmitClarification
from app.contracts import AppError, SchemaResult
from app.factory import create_app
from app.model_execution import ExecutionDeadline
from app.query_tools import DATA_LIMITATIONS
from app.table_attachments import ResultRegistry
from app.tool_contracts import Game, Metadata, SearchData, Success
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableConfig
from pydantic import Field
from starlette.requests import Request

from tests.fakes import SchemaModel
from tests.test_analytical_agent import config as analytical_config


def config(*, clarification_enabled=True, **values):
    # Lifecycle coverage must explicitly opt in despite the deployment default.
    return analytical_config(clarification_enabled=clarification_enabled, **values)


class InterruptFixtureState(TypedDict, total=False):
    value: Any


QUESTIONS = [{"id": "platform", "prompt": "Which platform?", "kind": "freeform"}]


def call(name, args=None, identity=None):
    return {"name": name, "args": args or {}, "id": identity or str(uuid4())}


def ask():
    return AIMessage(
        content="", tool_calls=[call("ask_clarification", {"questions": QUESTIONS})]
    )


class GraphModel(SchemaModel):
    script: list = Field(default_factory=list)
    transcripts: list = Field(default_factory=list)
    tool_names: list = Field(default_factory=list)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.transcripts.append(list(messages))
        self.tool_names.append([tool["function"]["name"] for tool in kwargs["tools"]])
        self.calls += 1
        step = self.script[min(self.calls - 1, len(self.script) - 1)]
        if isinstance(step, Exception):
            raise step
        if isinstance(step, str) and step in {"mixed", "mixed_sql"}:
            source = next(
                json.loads(m.text)
                for m in reversed(messages)
                if isinstance(m, ToolMessage)
            )
            reference = source["metadata"]["table_result"]
            step = AIMessage(
                content="",
                tool_calls=[
                    call(
                        "display_table",
                        {
                            "result_id": reference["result_id"],
                            "column_keys": [
                                "title"
                                if any(
                                    c["key"] == "title" for c in reference["columns"]
                                )
                                else reference["columns"][0]["key"]
                            ],
                        },
                        "display",
                    ),
                    call("ask_clarification", {"questions": QUESTIONS}, "clarify"),
                    call(
                        "execute_sql",
                        {"query": "SELECT appid FROM public.game WHERE appid = 100"},
                        "after",
                    )
                    if step == "mixed_sql"
                    else call("get_database_schema", {}, "after"),
                ],
            )
        if step == "two_interrupts":
            step = AIMessage(
                content="",
                tool_calls=[
                    call("get_database_schema", {}, "before"),
                    call("ask_clarification", {"questions": QUESTIONS}, "first"),
                    call("search_games", {}, "between"),
                    call("ask_clarification", {"questions": QUESTIONS}, "second"),
                    call("get_database_schema", {}, "last"),
                ],
            )
        return ChatResult(generations=[ChatGeneration(message=step)])


@pytest.fixture
def tools(monkeypatch):
    counts = {"schema": 0, "query": 0, "attachment": 0}

    async def schema(_settings):
        counts["schema"] += 1
        return SchemaResult(tables=[])

    async def retrieve(*args, **kwargs):
        counts["query"] += 1
        return Success(
            data=SearchData(
                games=[
                    Game(
                        appid=100,
                        title="Fixture",
                        release_date=None,
                        windows=True,
                        mac=None,
                        linux=None,
                    )
                ]
            ),
            metadata=Metadata(returned_rows=1, limitations=list(DATA_LIMITATIONS)),
        )

    original = ResultRegistry.attach

    def attach(self, *args, **kwargs):
        counts["attachment"] += 1
        return original(self, *args, **kwargs)

    monkeypatch.setattr("app.query_tools.get_database_schema", schema)
    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    monkeypatch.setattr(ResultRegistry, "attach", attach)
    return counts


async def session(model, *, clarification_enabled=True, **kwargs):
    app = create_app(
        service=ChatService(
            config(clarification_enabled=clarification_enabled), model=model
        ),
        memory_enabled=True,
        **kwargs,
    )
    store = app.state.conversations
    created = await store.create()
    identifier = created["conversation_id"]
    headers = {"Authorization": "Bearer " + created["capability"]}
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers
    )
    return app, store, identifier, client


async def send(client, identifier, message="Compare games on my platform", revision=0):
    return await client.post(
        "/api/chat",
        json={
            "conversation_id": identifier,
            "submission_id": str(uuid4()),
            "expected_revision": revision,
            "message": message,
            "supports_clarification": True,
        },
    )


def answers(identifier, snapshot, text="Linux"):
    return SubmitClarification(
        conversation_id=identifier,
        clarification_id=snapshot["attempt"]["clarification"]["id"],
        submission_id=str(uuid4()),
        expected_revision=snapshot["revision"],
        answers=[QuestionAnswer(question_id="platform", text=text)],
    )


async def respond(client, identifier, body):
    return await client.post(
        f"/api/conversations/{identifier}/clarification/answers", json=body.model_dump()
    )


@pytest.mark.parametrize("max_runs", [1, 3])
async def test_concurrent_answer_replays_before_continuation_starts(
    tools, monkeypatch, max_runs
):
    model = GraphModel(
        script=[
            ask(),
            AIMessage(content="", tool_calls=[call("get_database_schema")]),
            AIMessage(content="Done."),
        ]
    )
    app, store, identifier, client = await session(
        model, admission_settings=AdmissionSettings(max_runs=max_runs, requests=100)
    )
    entered, release = asyncio.Event(), asyncio.Event()
    connected = factory.connected

    async def delayed_connected(request, work):
        entered.set()
        try:
            await release.wait()
            return await connected(request, work)
        finally:
            if not release.is_set():
                work.close()

    owner = None
    try:
        first = await send(client, identifier)
        body = answers(identifier, first.json()["snapshot"])
        monkeypatch.setattr(factory, "connected", delayed_connected)
        owner = asyncio.create_task(respond(client, identifier, body))
        await asyncio.wait_for(entered.wait(), 5)
        duplicate = await asyncio.wait_for(respond(client, identifier, body), 5)
        assert duplicate.status_code == 200, duplicate.text
        snapshot = duplicate.json()["snapshot"]
        assert snapshot["attempt"]["status"] == "running"
        assert snapshot["attempt"]["continuation_status"] == "active"
        assert snapshot["revision"] == body.expected_revision + 1
        assert snapshot["turns"] == []
        assert model.calls == 1 and app.state.admission.active_runs == 1
        release.set()
        completed = await asyncio.wait_for(owner, 5)
        assert completed.status_code == 200, completed.text
        final = completed.json()["snapshot"]
        assert final["attempt"]["status"] == "completed"
        assert final["revision"] == body.expected_revision + 2
        assert len(final["turns"]) == 1 and model.calls == 3
        replay = await respond(client, identifier, body)
        assert replay.status_code == 200 and replay.json()["snapshot"] == final
        assert not store.entries[identifier].busy
        assert not store.tasks and app.state.admission.active_runs == 0
    finally:
        release.set()
        if owner:
            await asyncio.gather(owner, return_exceptions=True)
        await client.aclose()
        await store.close()


async def test_continuation_reservation_survives_disconnect_watcher_cleanup(
    tools, monkeypatch
):
    model = GraphModel(
        script=[
            ask(),
            ask(),
            AIMessage(content="", tool_calls=[call("get_database_schema")]),
            AIMessage(content="Done."),
        ]
    )
    app, store, identifier, client = await session(model)
    watching, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def is_disconnected(request):
        watching.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await release.wait()

    owner = None
    try:
        first = await send(client, identifier)
        body = answers(identifier, first.json()["snapshot"])
        monkeypatch.setattr(Request, "is_disconnected", is_disconnected)
        owner = asyncio.create_task(respond(client, identifier, body))
        await asyncio.wait_for(cleaning.wait(), 5)
        entry = store.entries[identifier]
        assert not owner.done() and watching.is_set()
        assert entry.attempt.view.status == "awaiting_clarification"
        assert entry.busy and app.state.admission.active_runs == 1
        next_body = answers(
            identifier, store.snapshot(identifier, entry).model_dump(mode="json")
        )
        accepted = await asyncio.wait_for(respond(client, identifier, next_body), 5)
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["snapshot"]["attempt"]["status"] == "running"
        duplicate = await respond(client, identifier, next_body)
        assert duplicate.status_code == 200, duplicate.text
        assert model.calls == 2 and app.state.admission.active_runs == 1
        release.set()
        assert (await asyncio.wait_for(owner, 5)).status_code == 200
        assert not entry.busy and app.state.admission.active_runs == 0
        completed = await respond(client, identifier, next_body)
        assert completed.status_code == 200, completed.text
        assert completed.json()["snapshot"]["attempt"]["status"] == "completed"
        assert model.calls == 4 and len(entry.turns) == 1
        assert not entry.busy and not store.tasks
        assert app.state.admission.active_runs == 0
    finally:
        release.set()
        if owner:
            await asyncio.gather(owner, return_exceptions=True)
        await client.aclose()
        await store.close()


async def test_mixed_batch_replay_pairing_tables_and_atomic_publication(tools):
    model = GraphModel(
        script=[
            AIMessage(content="", tool_calls=[call("search_games")]),
            "mixed",
            AIMessage(
                content="The selected loaded game is available on your platform."
            ),
        ]
    )
    app, store, identifier, client = await session(model)
    try:
        first = await send(client, identifier)
        assert first.status_code == 200, first.text
        snapshot = first.json()["snapshot"]
        entry = store.entries[identifier]
        thread = entry.pending_thread
        assert snapshot["attempt"]["status"] == "awaiting_clarification"
        assert snapshot["turns"] == [] and entry.thread is None
        assert (
            not entry.busy and not store.tasks and app.state.admission.active_runs == 0
        )
        assert tools == {"schema": 0, "query": 1, "attachment": 1} and model.calls == 2
        turn = AnalyticalTurn(config(), model, ExecutionDeadline())
        state = await turn.graph(store.saver).aget_state(
            {"configurable": {"thread_id": thread}}
        )
        pending = snapshot["attempt"]["clarification"]
        assert state.next == ("clarification",) and state.interrupts[0].value == pending
        assert state.values["pending"] == pending and state.values["cursor"] == 1
        assert [
            m.tool_call_id
            for m in state.values["messages"]
            if isinstance(m, ToolMessage)
        ][-1] == "display"
        assert state.values["registry"]["selections"][0]["table"]["rows"] == [
            {"title": "Fixture"}
        ]
        assert "registry" not in first.text and "checkpoint_reference" not in first.text
        body = answers(identifier, snapshot)
        second = await respond(client, identifier, body)
        assert second.status_code == 200, second.text
        final = second.json()["snapshot"]
        assert final["attempt"]["status"] == "completed" and final["revision"] == 3
        assert final["turns"][0]["message"] == "Compare games on my platform"
        assert final["turns"][0]["tables"][0]["rows"] == [{"title": "Fixture"}]
        assert model.calls == 3 and tools == {"schema": 1, "query": 1, "attachment": 1}
        transcript = model.transcripts[-1]
        results = [m for m in transcript if isinstance(m, ToolMessage)]
        assert [m.tool_call_id for m in results][-3:] == ["display", "clarify", "after"]
        value = json.loads(results[-2].text)
        assert value["data"]["answers"][0]["text"] == "Linux"
        assert value["data"]["source"] == "user_clarification"
        assert len([m for m in transcript if isinstance(m, HumanMessage)]) == 1
        assert not entry.pending_thread and thread not in store.saver.storage
        assert set(store.saver.storage) == {entry.thread}
        duplicate = await respond(client, identifier, body)
        assert duplicate.json()["snapshot"] == final and model.calls == 3
    finally:
        await client.aclose()
        await store.close()


async def test_context_is_bounded_idempotent_and_keeps_unfinished_evidence(tools):
    model = GraphModel(script=["two_interrupts", AIMessage(content="Done.")])
    _app, store, identifier, client = await session(model)
    try:
        response = await send(client, identifier)
        assert response.status_code == 200, response.text
        for round_number in [1, 2]:
            entry = store.entries[identifier]
            graph = AnalyticalTurn(config(), model, ExecutionDeadline()).graph(
                store.saver
            )
            state = await graph.aget_state(
                {"configurable": {"thread_id": entry.pending_thread}}
            )
            before = cast(AnalyticalState, state.values)
            # Repeated preparation replaces derived context; it never appends transcript or answers.
            prepared = prepare_context(before)
            assert prepare_context({**before, **prepared}) == prepared
            assert (
                prepared["context"]["original_request"]
                == "Compare games on my platform"
            )
            assert (
                len(prepared["context"]["accepted_clarifications"]) == round_number - 1
            )
            assert len(prepared["context"]["evidence_calls"]) == round_number
            assert model.calls == 1
            snapshot = response.json()["snapshot"]
            response = await respond(client, identifier, answers(identifier, snapshot))
            assert response.status_code == 200, response.text
        assert response.json()["snapshot"]["attempt"]["status"] == "completed"
        assert model.calls == 2 and tools == {"schema": 2, "query": 1, "attachment": 0}
        results = [
            m.tool_call_id for m in model.transcripts[-1] if isinstance(m, ToolMessage)
        ]
        assert results == ["before", "first", "between", "second", "last"]
        turn = AnalyticalTurn(config(), model, ExecutionDeadline())
        initial = turn.initial("original", [("old", "x" * 19999), ("new", "answer")])
        context = prepare_context(initial)["context"]
        assert context["committed_history"] == [("new", "answer")]
        assert initial["messages"] == [HumanMessage("original")]
    finally:
        await client.aclose()
        await store.close()


@pytest.mark.parametrize(
    "invalid", ["empty", "foreign", "stale", "identity", "unauthorized", "conflict"]
)
async def test_rejected_answers_never_resume_graph(tools, invalid):
    model = GraphModel(
        script=[
            ask(),
            AIMessage(content="", tool_calls=[call("get_database_schema")]),
            AIMessage(content="Done."),
        ]
    )
    app, store, identifier, client = await session(model)
    try:
        first = await send(client, identifier)
        snapshot = first.json()["snapshot"]
        body = answers(identifier, snapshot)
        request = body.model_dump()
        expected = 409
        if invalid == "empty":
            request["answers"] = []
            expected = 422
        elif invalid == "foreign":
            request["answers"][0]["question_id"] = "foreign"
            expected = 422
        elif invalid == "stale":
            request["expected_revision"] = 0
        elif invalid == "identity":
            request["clarification_id"] = str(uuid4())
        elif invalid == "unauthorized":
            expected = 404
        elif invalid == "conflict":
            # Accept once while admission is unavailable, then reuse the ID with changed answers.
            with app.state.admission.run_slot(), app.state.admission.run_slot():
                accepted = await respond(client, identifier, body)
            assert accepted.status_code == 429
            request["answers"][0]["text"] = "Mac"
        response = await client.post(
            f"/api/conversations/{identifier}/clarification/answers",
            json=request,
            headers={"Authorization": "Bearer wrong"}
            if invalid == "unauthorized"
            else {},
        )
        assert response.status_code == expected, response.text
        assert model.calls == 1 and not tools["query"]
        if invalid != "conflict":
            assert (
                store.snapshot(identifier, store.entries[identifier]).model_dump(
                    mode="json", exclude_none=True
                )
                == snapshot
            )
        completed = await respond(client, identifier, body)
        assert completed.status_code == 200, completed.text
        assert completed.json()["snapshot"]["attempt"]["status"] == "completed"
    finally:
        await client.aclose()
        await store.close()


@pytest.mark.parametrize("terminal", ["cancel", "expire", "reset", "failure"])
async def test_terminal_states_clean_all_pending_checkpoints(tools, terminal):
    model = GraphModel(script=[ask(), AIMessage(content="invalid ungrounded answer")])
    now = [0.0]
    _app, store, identifier, client = await session(model, clock=lambda: now[0])
    try:
        first = await send(client, identifier)
        body = answers(identifier, first.json()["snapshot"])
        entry = store.entries[identifier]
        if terminal == "cancel":
            cancellation = CancelClarification.model_validate(
                body.model_dump(exclude={"answers"})
            )
            response = await client.post(
                f"/api/conversations/{identifier}/clarification/cancel",
                json=cancellation.model_dump(),
            )
            assert response.status_code == 200
        elif terminal == "expire":
            now[0] = 600
            await store.collect()
        elif terminal == "reset":
            assert (
                await client.delete(f"/api/conversations/{identifier}")
            ).status_code == 204
        else:
            response = await respond(client, identifier, body)
            assert response.status_code == 502
        assert not entry.turns and not entry.pending_thread
        assert not entry.attempt.accepted_answers
        assert (
            not store.saver.storage and not store.saver.writes and not store.saver.blobs
        )
        before = model.calls
        duplicate = await respond(client, identifier, body)
        assert duplicate.status_code in ({200} if terminal == "failure" else {404, 409})
        assert model.calls == before
    finally:
        await client.aclose()
        await store.close()


@pytest.mark.parametrize("budget", ["model", "tool", "round"])
async def test_cumulative_budgets_across_rounds(tools, budget):
    model = GraphModel(script=[ask()])
    settings = config(
        **(
            {"agent_model_calls": 2}
            if budget == "model"
            else {"agent_tool_calls": 2}
            if budget == "tool"
            else {}
        )
    )
    app, store, identifier, client = await session(model)
    app.state.service = ChatService(settings, model=model)
    try:
        response = await send(client, identifier)
        rounds = 0
        while response.status_code == 200:
            snapshot = response.json()["snapshot"]
            rounds += 1
            assert rounds <= 3
            response = await respond(client, identifier, answers(identifier, snapshot))
        assert response.status_code in {422, 502}, response.text
        assert response.json()["error"]["code"] in {
            "clarification_limit",
            "execution_limit",
        }
        entry = store.entries[identifier]
        assert entry.attempt.view.status == "failed" and not entry.turns
        assert not entry.pending_thread and not store.saver.storage
        assert model.calls == (2 if budget == "model" else 3 if budget == "tool" else 4)
    finally:
        await client.aclose()
        await store.close()


async def test_waiting_does_not_spend_active_time_and_admission_retry_is_safe(tools):
    model = GraphModel(
        script=[
            ask(),
            AIMessage(content="", tool_calls=[call("get_database_schema")]),
            AIMessage(content="Done."),
        ]
    )
    now = [0.0]
    app, store, identifier, client = await session(model, clock=lambda: now[0])
    try:
        first = await send(client, identifier)
        entry = store.entries[identifier]
        remaining = entry.attempt.continuation.budgets.active_seconds
        now[0] = 599
        assert (
            store.snapshot(identifier, entry).attempt.status == "awaiting_clarification"
        )
        assert entry.attempt.continuation.budgets.active_seconds == remaining
        body = answers(identifier, first.json()["snapshot"])
        with app.state.admission.run_slot(), app.state.admission.run_slot():
            response = await respond(client, identifier, body)
        assert response.status_code == 429 and entry.attempt.view.status == "running"
        assert model.calls == 1 and not entry.busy
        recovery = (await client.get(f"/api/conversations/{identifier}")).json()
        assert recovery["attempt"]["continuation_status"] == "awaiting_dispatch"
        assert recovery["outcomes"][0]["submission_id"] == body.submission_id
        assert "checkpoint" not in json.dumps(recovery)
        response = await respond(client, identifier, body)
        assert response.status_code == 200 and model.calls == 3
        assert entry.attempt.view.status == "completed"
    finally:
        await client.aclose()
        await store.close()


async def test_retries_are_shared_across_clarification_rounds(tools, monkeypatch):
    async def no_wait(_delay):
        return None

    monkeypatch.setattr("app.model_execution.sleep", no_wait)
    model = GraphModel(
        script=[
            httpx.ReadTimeout("fixture"),
            ask(),
            httpx.ReadTimeout("fixture"),
            ask(),
            httpx.ReadTimeout("fixture"),
        ]
    )
    _app, store, identifier, client = await session(model)
    try:
        response = await send(client, identifier)
        for used in [1, 2]:
            entry = store.entries[identifier]
            graph = AnalyticalTurn(config(), model, ExecutionDeadline()).graph(
                store.saver
            )
            state = await graph.aget_state(
                {"configurable": {"thread_id": entry.pending_thread}}
            )
            assert state.values["retries"] == used
            response = await respond(
                client, identifier, answers(identifier, response.json()["snapshot"])
            )
        assert (
            response.status_code == 502
            and response.json()["error"]["code"] == "provider_unreachable"
        )
        assert model.calls == 5 and not store.saver.storage
    finally:
        await client.aclose()
        await store.close()


async def test_remaining_active_time_is_enforced_on_resume(tools):
    model = GraphModel(script=[ask(), AIMessage(content="Done.")])
    _app, store, identifier, client = await session(model)
    try:
        first = await send(client, identifier)
        store.entries[identifier].attempt.continuation.budgets.active_seconds = 0.5
        response = await respond(
            client, identifier, answers(identifier, first.json()["snapshot"])
        )
        assert response.status_code == 504, response.text
        assert response.json()["error"]["code"] == "execution_limit"
        assert model.calls == 1 and not store.saver.storage
    finally:
        await client.aclose()
        await store.close()


@pytest.mark.parametrize("layer", ["model", "tool", "service"])
async def test_interrupt_control_flow_is_not_swallowed(layer, monkeypatch):
    from app.conversations import BoundedSaver
    from app.model_execution import ModelRetries, invoke_model
    from app.query_tools import dispatch
    from app.tool_contracts import SchemaData
    from app.tool_limits import ToolBudget
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import Command, interrupt

    deadline = ExecutionDeadline(60)
    model = GraphModel()

    async def interrupting(*args, **kwargs):
        value = interrupt({"layer": layer})
        if layer == "tool":
            return Success(
                data=SchemaData(tables=[]), metadata=Metadata(returned_rows=None)
            )
        return value

    async def node(state):
        if layer == "model":
            value = await invoke_model(
                ModelRetries(
                    deadline.remaining, AppError("execution_limit", "expired", 504)
                ),
                interrupting,
            )
        elif layer == "tool":
            value = await dispatch("get_database_schema", {}, ToolBudget(config()))
        else:
            value = await ChatService(config(), model=model).answer("original")
        return {"value": value}

    monkeypatch.setattr("app.query_tools.run_tool", interrupting)
    monkeypatch.setattr("app.agent.analytical_answer", interrupting)
    saver = BoundedSaver()
    graph = (
        StateGraph(InterruptFixtureState)
        .add_node("fixture", node)
        .add_edge(START, "fixture")
        .add_edge("fixture", END)
        .compile(checkpointer=saver)
    )
    cfg: RunnableConfig = {"configurable": {"thread_id": "interrupt-fixture"}}
    paused = await graph.ainvoke({}, cfg, durability="sync")
    assert paused["__interrupt__"][0].value == {"layer": layer}
    completed = await graph.ainvoke(Command(resume="accepted"), cfg, durability="sync")
    assert completed["value"] == (
        {
            "ok": True,
            "data": {"tables": []},
            "metadata": {"returned_rows": None, "truncated": False, "limitations": []},
        }
        if layer == "tool"
        else "accepted"
    )
    await saver.adelete_thread("interrupt-fixture")


@pytest.mark.parametrize("invalidation", ["cancel", "reset"])
async def test_invalidation_during_resume_cannot_publish_late_tables(
    tools, monkeypatch, invalidation
):
    entered, release = asyncio.Event(), asyncio.Event()
    original = AnalyticalTurn.validate_response

    async def blocked_validation(self, state):
        entered.set()
        await release.wait()
        return original(self, state)

    model = GraphModel(
        script=[
            AIMessage(content="", tool_calls=[call("search_games")]),
            "mixed",
            AIMessage(content="Done."),
        ]
    )
    _app, store, identifier, client = await session(model)
    try:
        first = await send(client, identifier)
        body = answers(identifier, first.json()["snapshot"])
        monkeypatch.setattr(AnalyticalTurn, "validate_response", blocked_validation)
        task = asyncio.create_task(respond(client, identifier, body))
        await asyncio.wait_for(entered.wait(), 3)
        entry = store.entries[identifier]
        if invalidation == "reset":
            response = await client.delete(f"/api/conversations/{identifier}")
            assert response.status_code == 204
        else:
            snapshot = store.snapshot(identifier, entry).model_dump(mode="json")
            cancellation = CancelClarification.model_validate(
                answers(identifier, snapshot).model_dump(exclude={"answers"})
            )
            response = await client.post(
                f"/api/conversations/{identifier}/clarification/cancel",
                json=cancellation.model_dump(),
            )
            assert response.status_code == 200
        release.set()
        late = await task
        assert (
            late.status_code == 409
            and late.json()["error"]["code"] == "attempt_invalidated"
        )
        assert not entry.turns and not entry.busy and not store.tasks
        assert tools["attachment"] == 1
        assert (
            not store.saver.storage and not store.saver.writes and not store.saver.blobs
        )
    finally:
        release.set()
        await client.aclose()
        await store.close()


async def test_invalid_clarification_schema_is_repairable_and_not_evidence(tools):
    model = GraphModel(
        script=[
            AIMessage(
                content="", tool_calls=[call("ask_clarification", {"questions": []})]
            ),
            AIMessage(content="", tool_calls=[call("get_database_schema")]),
            AIMessage(content="Done."),
        ]
    )
    _app, store, identifier, client = await session(model)
    try:
        response = await send(client, identifier)
        assert response.status_code == 200 and response.json()["answer"] == "Done."
        result = next(m for m in model.transcripts[-1] if isinstance(m, ToolMessage))
        assert json.loads(result.text)["error"]["code"] == "invalid_arguments"
        assert not store.entries[identifier].pending_thread
        assert tools["schema"] == 1
    finally:
        await client.aclose()
        await store.close()


async def test_retained_attempt_limit_counts_tool_rows_and_checkpoints(tools):
    model = GraphModel(
        script=[AIMessage(content="", tool_calls=[call("search_games")]), ask()]
    )
    from dataclasses import replace

    from app.conversations import DEFAULT_LIMITS

    _app, store, identifier, client = await session(
        model, memory_limits=replace(DEFAULT_LIMITS, attempt_bytes=1500)
    )
    try:
        response = await send(client, identifier)
        assert (
            response.status_code == 503
            and response.json()["error"]["code"] == "conversation_capacity"
        )
        assert not store.entries[identifier].turns
        assert (
            not store.saver.storage and not store.saver.writes and not store.saver.blobs
        )
    finally:
        await client.aclose()
        await store.close()


@pytest.mark.integration
async def test_real_sql_and_attachment_are_not_replayed_after_interrupt(
    database, monkeypatch
):
    from app.query_tools import retrieve

    queries = []

    async def instrumented(*args, **kwargs):
        queries.append(args[2])
        return await retrieve(*args, **kwargs)

    monkeypatch.setattr("app.query_tools.retrieve", instrumented)
    model = GraphModel(
        script=[
            AIMessage(
                content="",
                tool_calls=[
                    call("get_database_schema", {}, "schema"),
                    call(
                        "execute_sql",
                        {"query": "SELECT title FROM public.game WHERE appid = 100"},
                        "sql",
                    ),
                ],
            ),
            "mixed_sql",
            AIMessage(content="This is the retained loaded result."),
        ]
    )
    app, store, identifier, client = await session(model)
    app.state.service = ChatService(
        database.model_copy(
            update={"analytical_tools": True, "clarification_enabled": True}
        ),
        model=model,
    )
    try:
        first = await send(client, identifier)
        assert first.status_code == 200, first.text
        snapshot = first.json()["snapshot"]
        assert snapshot["attempt"]["status"] == "awaiting_clarification"
        assert len(queries) == 1 and model.calls == 2 and not snapshot["turns"]
        response = await respond(client, identifier, answers(identifier, snapshot))
        assert response.status_code == 200, response.text
        final = response.json()["snapshot"]
        assert final["attempt"]["status"] == "completed"
        assert final["turns"][0]["tables"][0]["rows"] == [{"c0": "Test Game"}]
        assert queries == [
            "SELECT title FROM public.game WHERE appid = 100",
            "SELECT appid FROM public.game WHERE appid = 100",
        ]
        assert model.calls == 3
    finally:
        await client.aclose()
        await store.close()


@pytest.mark.parametrize("limit", ["model", "tool"])
async def test_resume_cannot_increase_original_configured_limits(tools, limit):
    step = AIMessage(
        content="", tool_calls=[call("get_database_schema"), call("search_games")]
    )
    model = GraphModel(script=[ask(), step, AIMessage(content="Done.")])
    app, store, identifier, client = await session(model)
    smaller = config(
        **({"agent_model_calls": 2} if limit == "model" else {"agent_tool_calls": 2})
    )
    app.state.service = ChatService(smaller, model=model)
    try:
        first = await send(client, identifier)
        app.state.service = ChatService(config(), model=model)
        response = await respond(
            client, identifier, answers(identifier, first.json()["snapshot"])
        )
        assert (
            response.status_code == 502
            and response.json()["error"]["code"] == "execution_limit"
        )
        assert model.calls == 2 and not store.entries[identifier].turns
        assert tools["query"] == (1 if limit == "model" else 0)
    finally:
        await client.aclose()
        await store.close()


async def test_binding_failure_is_inside_the_execution_cleanup_boundary(monkeypatch):
    model = GraphModel(script=[ask()])
    _app, store, identifier, client = await session(model)

    def broken_binding(*args, **kwargs):
        raise RuntimeError("fixture binding failure")

    monkeypatch.setattr(GraphModel, "bind_tools", broken_binding)
    try:
        response = await send(client, identifier)
        assert response.status_code == 503
        entry = store.entries[identifier]
        assert entry.attempt.view.status == "failed" and not entry.busy
        assert not entry.turns and not entry.pending_thread and not store.tasks
        assert (
            not store.saver.storage and not store.saver.writes and not store.saver.blobs
        )
    finally:
        await client.aclose()
        await store.close()


@pytest.mark.parametrize("enabled", [False, True])
async def test_rollout_with_real_http_shapes_and_current_web_parser(tools, enabled):
    model = GraphModel(
        script=[
            AIMessage(content="", tool_calls=[call("search_games")]),
            "mixed",
            AIMessage(content="Done with stated assumptions."),
            AIMessage(content="", tool_calls=[call("get_database_schema")]),
            AIMessage(content="Here is the explanation."),
        ]
    )
    _app, store, identifier, client = await session(
        model, clarification_enabled=enabled
    )
    try:
        response = await send(client, identifier)
        assert response.status_code == 200, response.text
        snapshot = await client.get(f"/api/conversations/{identifier}")
        entry = store.entries[identifier]
        for names in model.tool_names:
            assert ("ask_clarification" in names) == enabled
            assert {
                "get_database_schema",
                "search_games",
                "execute_sql",
                "display_table",
            } <= set(names)
        if enabled:
            assert (
                response.json()["snapshot"]["attempt"]["status"]
                == "awaiting_clarification"
            )
            assert not entry.turns and entry.pending_thread
        else:
            # The production graph executes search, display, the rejected call,
            # and the queued schema call before publishing one completed turn.
            assert response.json()["answer"] == "Done with stated assumptions."
            assert response.json()["tables"][0]["rows"] == [{"title": "Fixture"}]
            assert entry.attempt.view.status == "completed"
            assert entry.attempt.view.clarification is None
            assert not entry.pending_thread and not entry.attempt.accepted_answers
            assert tools == {"schema": 1, "query": 1, "attachment": 1}
            rejected = next(
                m
                for m in model.transcripts[-1]
                if isinstance(m, ToolMessage) and m.tool_call_id == "clarify"
            )
            result = json.loads(rejected.text)
            assert not result["ok"] and result["error"]["code"] == "invalid_arguments"
            assert "disabled" in result["error"]["message"]
            assert "Ask for clarification" not in model.transcripts[-1][0].text

        node = shutil.which("node")
        assert node is not None, "Client contract regression requires Node.js >=22.19"
        parsed = subprocess.run(  # noqa: S603
            [
                node,
                "--experimental-strip-types",
                "apps/web/tests/clarification-contract.mjs",
            ],
            cwd=Path(__file__).resolve().parents[1],
            input=json.dumps(
                {
                    "response": response.json(),
                    "snapshot": snapshot.json(),
                    "handle": {"conversation_id": identifier, "capability": "fixture"},
                    "pending": json.loads(response.request.content),
                }
            ),
            text=True,
            capture_output=True,
            check=True,
            timeout=15,
        )
        browser = json.loads(parsed.stdout)
        if enabled:
            assert (
                browser["chat"]["snapshot"]["attempt"]["status"]
                == "awaiting_clarification"
            )
            assert (
                browser["snapshot"]["attempt"]["clarification"]
                == snapshot.json()["attempt"]["clarification"]
            )
        else:
            assert browser["chat"]["answer"] == response.json()["answer"]
            assert browser["chat"]["tables"] == response.json()["tables"]
            assert (
                browser["snapshot"]["turns"][0]["tables"]
                == snapshot.json()["turns"][0]["tables"]
            )
            # Memory and the graph remain available for ordinary follow-ups.
            followup = await send(client, identifier, "Explain that result", revision=1)
            assert followup.status_code == 200 and followup.json()["revision"] == 2
            assert any(
                isinstance(m, HumanMessage) and m.text == "Compare games on my platform"
                for m in model.transcripts[-1]
            )
    finally:
        await client.aclose()
        await store.close()


@pytest.mark.parametrize("limit", ["model", "tool"])
async def test_disabled_forced_calls_still_consume_budgets(tools, limit):
    model = GraphModel(script=[ask()])
    app, store, identifier, client = await session(model, clarification_enabled=False)
    app.state.service = ChatService(
        config(
            clarification_enabled=False,
            **{"agent_model_calls" if limit == "model" else "agent_tool_calls": 2},
        ),
        model=model,
    )
    try:
        response = await send(client, identifier)
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "execution_limit"
        assert model.calls == (2 if limit == "model" else 3)
        entry = store.entries[identifier]
        assert entry.attempt.view.status == "failed" and entry.attempt.rounds == 0
        assert entry.attempt.view.clarification is None and not entry.pending_thread
        assert (
            not store.saver.storage and not store.saver.writes and not store.saver.blobs
        )
    finally:
        await client.aclose()
        await store.close()


@pytest.mark.parametrize("operation", ["answer", "cancel"])
async def test_disabling_gate_keeps_pending_controls_and_blocks_later_rounds(
    tools, operation
):
    model = GraphModel(script=["two_interrupts", AIMessage(content="Done.")])
    app, store, identifier, client = await session(model)
    try:
        first = await send(client, identifier)
        body = answers(identifier, first.json()["snapshot"])
        # Settings are immutable and deployment changes normally restart the
        # process. Replace the service to check an existing in-memory attempt too.
        app.state.service = ChatService(
            config(clarification_enabled=False), model=model
        )
        if operation == "cancel":
            response = await client.post(
                f"/api/conversations/{identifier}/clarification/cancel",
                json=body.model_dump(exclude={"answers"}),
            )
        else:
            response = await respond(client, identifier, body)
            assert (
                response.json()["snapshot"]["turns"][0]["message"]
                == "Compare games on my platform"
            )
            results = [
                json.loads(m.text)
                for m in model.transcripts[-1]
                if isinstance(m, ToolMessage)
            ]
            assert results[1]["data"]["source"] == "user_clarification"
            assert results[1]["data"]["answers"][0]["text"] == "Linux"
            assert results[3]["error"]["code"] == "invalid_arguments"
            assert "ask_clarification" not in model.tool_names[-1]
        assert response.status_code == 200, response.text
        expected = "completed" if operation == "answer" else "cancelled"
        assert response.json()["snapshot"]["attempt"]["status"] == expected
        entry = store.entries[identifier]
        assert entry.attempt.rounds == 1 and not entry.pending_thread
        calls = model.calls
        duplicate = await (
            respond(client, identifier, body)
            if operation == "answer"
            else client.post(
                f"/api/conversations/{identifier}/clarification/cancel",
                json=body.model_dump(exclude={"answers"}),
            )
        )
        assert duplicate.json()["snapshot"] == response.json()["snapshot"]
        assert model.calls == calls
        assert set(store.saver.storage) == (
            {entry.thread} if operation == "answer" else set()
        )
    finally:
        await client.aclose()
        await store.close()


@pytest.mark.parametrize("enabled", [False, True])
async def test_stateless_clarification_is_recoverable_with_either_rollout_value(
    tools, enabled
):
    model = GraphModel(
        script=[
            ask(),
            AIMessage(content="", tool_calls=[call("get_database_schema")]),
            AIMessage(content="Done."),
        ]
    )
    app = create_app(
        service=ChatService(config(clarification_enabled=enabled), model=model)
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/chat", json={"message": "Analyze games", "history": []}
        )
    assert response.status_code == 200 and response.json()["answer"] == "Done."
    result = json.loads(
        next(m.text for m in model.transcripts[-1] if isinstance(m, ToolMessage))
    )
    assert result["error"]["code"] == "invalid_arguments"
    assert ("server-owned conversation" if enabled else "disabled") in result["error"][
        "message"
    ]
    assert (
        not app.state.conversations.entries
        and not app.state.conversations.saver.storage
    )


@pytest.mark.parametrize("enabled", [False, True])
async def test_schema_only_conversations_ignore_clarification_rollout(
    monkeypatch, enabled
):
    async def schema(_settings):
        return SchemaResult(tables=[])

    monkeypatch.setattr("app.agent.get_database_schema", schema)
    app = create_app(
        service=ChatService(
            config(clarification_enabled=enabled).model_copy(
                update={"analytical_tools": False}
            ),
            model=SchemaModel(),
        ),
        memory_enabled=True,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = (await client.post("/api/conversations", json={})).json()
        client.headers["Authorization"] = "Bearer " + created["capability"]
        response = await send(client, created["conversation_id"], "Describe the schema")
        assert response.status_code == 200, response.text
        assert response.json()["answer"].startswith("Available tables:")
        assert response.json()["revision"] == 1
        assert not response.json()["tables"]
    await app.state.conversations.close()


@pytest.mark.parametrize("supported", [False, None])
async def test_unsupported_clients_cannot_pause_even_when_deployment_enables_clarification(
    tools, supported
):
    model = GraphModel(
        script=[
            ask(),
            AIMessage(content="", tool_calls=[call("get_database_schema")]),
            AIMessage(content="Done with stated assumptions."),
        ]
    )
    _app, store, identifier, client = await session(model)
    try:
        body = {
            "conversation_id": identifier,
            "submission_id": str(uuid4()),
            "expected_revision": 0,
            "message": "Describe the schema",
        }
        if supported is not None:
            body["supports_clarification"] = supported
        response = await client.post("/api/chat", json=body)
        assert response.status_code == 200, response.text
        assert response.json()["answer"] == "Done with stated assumptions."
        assert all("ask_clarification" not in names for names in model.tool_names)
        assert (
            store.snapshot(identifier, store.entries[identifier]).attempt.status
            == "completed"
        )
    finally:
        await client.aclose()
        await store.close()
