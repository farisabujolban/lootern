"""Provider-free contracts, request isolation, publication, and display retention."""

import asyncio
import json
from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest
from app.agent import ChatService
from app.contracts import AppError, ChatResponse
from app.conversations import DEFAULT_LIMITS, Conversations
from app.factory import create_app
from app.query_tools import dispatch, retain_table_result
from app.table_attachments import ResultRegistry, TableAttachment, TableColumn
from app.tool_contracts import Metadata, SqlColumn, SqlData, Success
from app.tool_limits import ToolBudget
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from tests.test_analytical_agent import ScriptedModel, config, tool_call
from tests.test_conversations import start, submit


def registry(**kwargs):
    return ResultRegistry(
        max_results=8, max_rows=50, max_bytes=kwargs.get("max_bytes", 65536)
    )


def source(rows=None, truncated=False):
    rows = (
        [[2, None, "<script>alert(1)</script>", False, 1.25, "12.30"]]
        if rows is None
        else rows
    )
    return Success(
        data=SqlData(
            columns=[SqlColumn(name="Repeated", data_type="text") for _ in range(6)],
            rows=rows,
        ),
        metadata=Metadata(returned_rows=len(rows), truncated=truncated),
    )


def attached(rows=None, truncated=False):
    budget = ToolBudget(config())
    result = source(rows, truncated)
    identifier = retain_table_result(result, budget)
    assert identifier is not None
    table = budget.results.stage(
        identifier, [column.key for column in result.metadata.table_result.columns]
    )
    return budget, result, identifier, table


def test_exact_values_duplicate_labels_stable_ids_and_selected_order():
    budget, result, identifier, table = attached(truncated=True)
    assert list(table.rows[0].values()) == result.data.rows[0]
    assert [type(value) for value in table.rows[0].values()] == [
        type(value) for value in result.data.rows[0]
    ]
    assert len({column.label for column in table.columns}) == 1
    assert len({column.key for column in table.columns}) == 6
    assert table.metadata.query_truncated
    selection = [table.columns[4], table.columns[0]]
    selected = budget.results.attach(identifier, selection)
    assert list(selected.rows[0].values()) == [1.25, 2]
    assert selected.id == budget.results.attach(identifier, selection).id
    result.data.rows[0][0] = 999
    selected.rows[0]["c0"] = 500
    assert budget.results.attach(identifier, selection).rows[0]["c0"] == 2


def test_unknown_foreign_and_invalid_columns():
    budget, _, identifier, table = attached()
    for owner, key in [(budget.results, "missing"), (registry(), identifier)]:
        with pytest.raises(ValueError, match="Unknown result ID"):
            owner.attach(key, table.columns)
    for columns in [
        [],
        [TableColumn(key="missing", label="Missing")],
        [table.columns[0]] * 2,
    ]:
        with pytest.raises(ValueError):
            budget.results.attach(identifier, columns)


def test_empty_multiple_and_text_only_responses():
    budget, _, _, table = attached([])
    assert table.rows == [] and len(table.columns) == 6
    second = retain_table_result(source(), budget)
    budget.results.stage(second, [column.key for column in table.columns])
    tables = budget.results.attachments()
    response = ChatResponse(
        request_id="test", answer="Explanation", limitations=[], tables=tables
    )
    assert len(response.tables) == 2
    assert ChatResponse(request_id="test", answer="Text", limitations=[]).tables == []


@pytest.mark.parametrize(
    "changes",
    [
        {"rows": [{"c0": []}]},
        {"rows": [{f"c{i}": 9007199254740992 for i in range(6)}]},
        {"rows": [{f"c{i}": float("nan") for i in range(6)}]},
        {"rows": [{f"c{i}": "x" * 20000 for i in range(6)}]},
        {"rows": [], "columns": []},
        {"rows": [{f"c{i}": None for i in range(6)}] * 51},
        {"columns": [{"key": "x", "label": "X", "format": "javascript"}]},
    ],
)
def test_invalid_or_oversized_contract(changes):
    _, _, _, table = attached()
    with pytest.raises(ValidationError):
        TableAttachment.model_validate({**table.model_dump(), **changes})


def test_aggregate_and_lowered_registry_limits():
    columns = [TableColumn(key="value", label="Value")]
    store = registry()
    ids = [
        store.retain(columns, [{"value": "x" * 33000}], truncated=False)
        for _ in range(2)
    ]
    store.stage(ids[0], ["value"])
    with pytest.raises(ValueError, match="response limits"):
        store.stage(ids[1], ["value"])
    assert len(store.attachments()) == 1
    with pytest.raises(ValueError):
        registry(max_bytes=1024).retain(
            columns, [{"value": "x" * 1024}], truncated=False
        )
    store = ResultRegistry(max_results=1, max_rows=1, max_bytes=65536)
    with pytest.raises(ValueError):
        store.retain(columns, [{"value": 1}] * 2, truncated=False)
    store.retain(columns, [], truncated=False)
    with pytest.raises(ValueError):
        store.retain(columns, [], truncated=False)
    with pytest.raises(ValidationError):
        ChatResponse(
            request_id="x", answer="Text", limitations=[], tables=[attached()[3]] * 2
        )


@pytest.mark.parametrize("fail", [False, True])
def test_http_dispatch_publication_and_failed_attempt(monkeypatch, fail):
    result = source(truncated=True)

    async def retrieve(*args, **kwargs):
        return result

    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    model = ScriptedModel(
        script=[tool_call("search_games", {}), {}, AIMessage(content="Explanation")]
    )
    if fail:
        model.script[-1] = AIMessage(content="")
    with TestClient(create_app(service=ChatService(config(), model=model))) as client:
        response = client.post("/api/chat", json={"message": "Show data"})
    if fail:
        assert response.status_code == 502 and "tables" not in response.json()
    else:
        assert response.status_code == 200
        assert (
            list(response.json()["tables"][0]["rows"][0].values())
            == result.data.rows[0]
        )
        assert response.json()["answer"] == "Explanation"
    assert "result_id" in model.observed[0].text
    assert json.loads(model.observed[1].text)["data"].keys() == {"attachment_id"}


async def test_dispatch_captures_result_once_and_failures_capture_nothing(monkeypatch):
    calls = 0

    async def retrieve(*args, **kwargs):
        nonlocal calls
        calls += 1
        return source()

    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    budget = ToolBudget(config())
    output = await dispatch("search_games", {}, budget)
    assert output["ok"] and calls == 1
    assert budget.results.attachments() == []
    reference = output["metadata"]["table_result"]
    ack = await dispatch(
        "display_table",
        {"result_id": reference["result_id"], "column_keys": ["c0"]},
        budget,
    )
    assert ack["ok"] and calls == 1
    assert len(budget.results._results) == 1
    assert not (await dispatch("search_games", {"bad": 1}, budget))["ok"]
    assert len(budget.results.attachments()) == 1


async def test_snapshot_retention_failure_and_memory_eviction():
    table = attached()[3]
    store = Conversations(limits=replace(DEFAULT_LIMITS, max_turns=2))
    identifier, entry = await start(store)

    async def answer(message, history):
        return ChatResponse(
            request_id="request", answer="Explanation", limitations=[], tables=[table]
        )

    await submit(store, identifier, entry, runner=answer)
    snapshot = store.snapshot(identifier, entry)
    assert snapshot.turns[0].tables == [table]
    original = entry.thread

    async def failing(message, history):
        await answer(message, history)
        raise AppError("agent_unavailable", "Failure", 502)

    with pytest.raises(AppError):
        await submit(store, identifier, entry, runner=failing)
    assert entry.thread == original and len(entry.turns) == 1
    for _ in range(3):
        await submit(store, identifier, entry, runner=answer)
    assert len(entry.turns) == 2 and entry.turns[0].revision == 3
    assert all(turn.tables == [table] for turn in entry.turns)
    assert store.saver.stored_bytes <= store.limits.checkpoint_bytes
    # Display trimming includes the serialized table payload, not just answer text.
    store.limits = replace(store.limits, display_bytes=100)
    assert store.trim(entry.turns) == []
    await store.close()


def test_column_count_table_count_and_mutated_models_are_revalidated():
    _, _, _, table = attached()
    columns = [TableColumn(key=f"x{i}", label="Same") for i in range(33)]
    with pytest.raises(ValidationError):
        TableAttachment(
            id="too-wide", columns=columns, rows=[], metadata=table.metadata
        )
    tables = [table.model_copy(update={"id": str(i)}) for i in range(9)]
    with pytest.raises(ValidationError):
        ChatResponse(request_id="request", answer="Text", limitations=[], tables=tables)
    table.rows[0]["c0"] = ["not a scalar"]
    with pytest.raises(ValidationError):
        ChatResponse(
            request_id="request", answer="Text", limitations=[], tables=[table]
        )


async def test_checkpoint_capacity_failure_keeps_only_completed_attachments():
    store = Conversations()
    identifier, entry = await start(store)

    async def answer(message, history):
        return ChatResponse(
            request_id="request", answer="Text", limitations=[], tables=[attached()[3]]
        )

    await submit(store, identifier, entry, runner=answer)
    previous = store.snapshot(identifier, entry)
    store.saver.max_bytes = store.saver.stored_bytes + 100
    with pytest.raises(AppError):
        await submit(store, identifier, entry, runner=answer)
    assert store.snapshot(identifier, entry).turns == previous.turns
    assert len(store.saver.storage) == 1
    state = await store.graph.aget_state({"configurable": {"thread_id": entry.thread}})
    assert not any(
        "data" in turn or "results" in turn for turn in state.values["turns"]
    )
    await store.close()


@pytest.mark.parametrize(
    "changes",
    [
        {"result_id": "missing"},
        {"result_id": 1},
        {"result_id": ""},
        {"column_keys": []},
        {"column_keys": ["c0", "c0"]},
        {"column_keys": ["bad-key"]},
        {"column_keys": ["unknown"]},
        {"column_keys": [f"c{i}" for i in range(33)]},
        {"column_keys": [1]},
        {"column_keys": "c0"},
        {"title": " "},
        {"title": ""},
        {"title": "é" * 201},
        {"title": 1},
        {"rows": []},
        {"labels": ["Fake"]},
        {"attachment_id": "fake"},
        {"owner": "foreign"},
    ],
)
async def test_display_rejections_are_atomic_and_charge_a_slot(changes):
    budget, _, identifier, _ = attached()
    before = budget.results.attachments()
    result = await dispatch(
        "display_table",
        {"result_id": identifier, "column_keys": ["c0"], **changes},
        budget,
    )
    assert result["error"]["code"] == "invalid_arguments"
    assert budget.results.attachments() == before and budget.calls == 1


async def test_selection_identity_and_duplicates_at_capacity():
    budget, _, identifier, _ = attached()
    args = {"result_id": identifier, "column_keys": ["c0", "c4"]}
    first = await dispatch("display_table", args, budget)
    repeated = await dispatch("display_table", {**args, "title": None}, budget)
    titled = await dispatch("display_table", {**args, "title": " Exact title "}, budget)
    reordered = await dispatch(
        "display_table", {**args, "column_keys": ["c4", "c0"]}, budget
    )
    assert first == repeated
    assert (
        len(
            {
                first["data"]["attachment_id"],
                titled["data"]["attachment_id"],
                reordered["data"]["attachment_id"],
            }
        )
        == 3
    )
    assert budget.results.attachments()[2].title == " Exact title "
    budget.results.max_results = len(budget.results.attachments())
    assert (await dispatch("display_table", args, budget)) == first
    failed = await dispatch("display_table", {**args, "title": "Extra"}, budget)
    assert failed["error"]["code"] == "result_too_large"
    assert budget.calls == 6 and len(budget.results.attachments()) == 4
    assert len(budget.results._results) == 1
    assert first["data"].keys() == {"attachment_id"}
    assert first["metadata"] == {
        "returned_rows": None,
        "truncated": False,
        "limitations": [],
    }


async def test_foreign_previous_turn_ids_and_configured_budget():
    old, _, identifier, _ = attached()
    for budget in [ToolBudget(config()), ToolBudget(config(agent_tool_calls=1))]:
        result = await dispatch(
            "display_table", {"result_id": identifier, "column_keys": ["c0"]}, budget
        )
        assert result["error"]["code"] == "invalid_arguments"
        assert budget.results.attachments() == []
    with pytest.raises(AppError, match="tool call limit"):
        await dispatch(
            "display_table", {"result_id": identifier, "column_keys": ["c0"]}, budget
        )
    old.results.clear()
    assert (
        await dispatch(
            "display_table", {"result_id": identifier, "column_keys": ["c0"]}, old
        )
    )["error"]["code"] == "invalid_arguments"


@pytest.mark.parametrize("display,empty", [(False, False), (True, False), (True, True)])
def test_real_search_reference_optional_table_and_activity(monkeypatch, display, empty):
    from app.tool_contracts import Game, SearchData

    calls = []

    async def retrieve(*args, **kwargs):
        calls.append(True)
        return Success(
            data=SearchData(
                games=[]
                if empty
                else [
                    Game(
                        appid=1,
                        title="<b>Game</b>",
                        release_date=None,
                        windows=False,
                        mac=None,
                        linux=True,
                    )
                ]
            ),
            metadata=Metadata(returned_rows=0 if empty else 1),
        )

    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    script: list[AIMessage | dict[str, Any]] = [tool_call("search_games", {})]
    if display:
        script.append({"column_keys": ["linux", "title", "mac"]})
    script.append(AIMessage(content="Loaded results only."))
    model = ScriptedModel(script=script)
    with TestClient(create_app(service=ChatService(config(), model=model))) as client:
        response = client.post("/api/chat", json={"message": "Games"})
    assert response.status_code == 200
    payload = response.json()
    assert calls == [True]
    reference = json.loads(model.observed[0].text)["metadata"]["table_result"]
    assert [c["key"] for c in reference["columns"]] == [
        "appid",
        "title",
        "release_date",
        "windows",
        "mac",
        "linux",
    ]
    if display:
        table = payload["tables"][0]
        assert [c["key"] for c in table["columns"]] == ["linux", "title", "mac"]
        assert table["rows"] == (
            [] if empty else [{"linux": True, "title": "<b>Game</b>", "mac": None}]
        )
        assert payload["tool_calls"][-1]["name"] == "display_table"
        assert "<b>" not in str(payload["tool_calls"])
    else:
        assert payload["tables"] == []


async def test_display_alone_never_grounds_an_answer():
    from app.analytical_agent import analytical_answer

    model = ScriptedModel(
        script=[
            tool_call("display_table", {"result_id": "missing", "column_keys": ["c0"]}),
            AIMessage(content="Invented facts"),
        ]
    )
    with pytest.raises(AppError) as caught:
        await analytical_answer(config(), model, "Guess")
    assert caught.value.code == "invalid_agent_result"
    assert model.tool_choices == ["required", "required"]


@pytest.mark.parametrize(
    "kind",
    [
        "blank",
        "provider",
        "tool_limit",
        "model_limit",
        "deadline",
        "timeout",
        "response",
        "checkpoint",
    ],
)
def test_http_staged_failure_keeps_prior_snapshot_and_cleans_attempt(monkeypatch, kind):
    from app.query_tools import dispatch as real_dispatch

    async def retrieve(*args, **kwargs):
        return source()

    staged = []

    async def tracked(name, arguments, budget):
        result = await real_dispatch(name, arguments, budget)
        if name == "display_table" and result["ok"]:
            staged.append(True)
            if kind == "deadline":
                budget.deadline = 0
            if kind == "timeout":
                await asyncio.Event().wait()
            if kind == "checkpoint":
                app.state.conversations.saver.max_bytes = (
                    app.state.conversations.saver.stored_bytes + 100
                )
        return result

    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    service = ChatService(
        config(),
        model=ScriptedModel(
            script=[tool_call("search_games", {}), {}, AIMessage(content="Completed")]
        ),
    )
    app = create_app(service=service, memory_enabled=True)
    with TestClient(app) as client:
        handle = client.post("/api/conversations", json={}).json()
        headers = {"Authorization": "Bearer " + handle["capability"]}
        body = {
            "message": "Show",
            "conversation_id": handle["conversation_id"],
            "submission_id": str(uuid4()),
            "expected_revision": 0,
        }
        first = client.post("/api/chat", headers=headers, json=body)
        assert first.status_code == 200
        url = "/api/conversations/" + handle["conversation_id"]
        previous = client.get(url, headers=headers).json()
        entry = app.state.conversations.entries[handle["conversation_id"]]
        prior_thread = entry.thread
        script: list[AIMessage | dict[str, Any]] = [
            tool_call("search_games", {}),
            {},
            AIMessage(content="" if kind == "blank" else "Completed"),
        ]
        monkeypatch.setattr("app.analytical_agent.dispatch", tracked)
        inject_failure(monkeypatch, kind, service, script)
        service.model = ScriptedModel(script=script)
        failure = client.post(
            "/api/chat",
            headers=headers,
            json={**body, "expected_revision": 1, "submission_id": str(uuid4())},
        )
        assert failure.status_code >= 400 and "tables" not in failure.json()
        assert staged == [True]
        assert client.get(url, headers=headers).json()["turns"] == previous["turns"]
        assert entry.thread == prior_thread
        assert len(app.state.conversations.saver.storage) == 1
        assert "private-provider-details" not in failure.text
        # Replay and refresh use the stored attachment after the result registry expired.
        replay = client.post("/api/chat", headers=headers, json=body)
        assert replay.json()["tables"] == first.json()["tables"]


async def test_cancellation_after_staging_discards_every_result(monkeypatch):
    from app.analytical_agent import analytical_answer
    from app.query_tools import dispatch as real_dispatch

    budgets = []

    async def retrieve(*args, **kwargs):
        return source()

    async def cancelled(name, args, budget):
        budgets.append(budget)
        result = await real_dispatch(name, args, budget)
        if name == "display_table":
            assert budget.results.attachments()
            raise asyncio.CancelledError()
        return result

    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    monkeypatch.setattr("app.analytical_agent.dispatch", cancelled)
    attachments: list[TableAttachment] = []
    with pytest.raises(asyncio.CancelledError):
        await analytical_answer(
            config(),
            ScriptedModel(script=[tool_call("search_games", {}), {}]),
            "Show",
            attachments=attachments,
        )
    assert attachments == [] and budgets[-1].results.attachments() == []
    assert budgets[-1].results._results == {}


def inject_failure(monkeypatch, kind, service, script):
    from app.contracts import ToolActivity

    if kind == "provider":
        original = ScriptedModel._generate

        def broken(self, *args, **kwargs):
            if self.calls == 2:
                raise RuntimeError("private-provider-details")
            return original(self, *args, **kwargs)

        monkeypatch.setattr(ScriptedModel, "_generate", broken)
    if kind == "tool_limit":
        service.settings = config(agent_tool_calls=2)
        script[-1] = {"title": "Another"}
    if kind == "model_limit":
        service.settings = config(agent_model_calls=2)
    if kind == "timeout":
        # Admit the initial model stages before blocking on a staged display.
        service.settings = config(agent_timeout_seconds=2)
    if kind == "response":

        def invalid_activity(*args):
            return ToolActivity(
                name="display_table", status="success", summary="x"
            ).model_copy(update={"summary": "x" * 1000})

        monkeypatch.setattr(
            "app.analytical_agent.describe_tool_activity", invalid_activity
        )


def test_exact_staging_bytes_duplicate_at_byte_capacity_and_column_limits():
    import rfc8785

    columns = [TableColumn(key=f"c{i}", label="Same") for i in range(32)]
    store = registry()
    identifier = store.retain(
        columns, [{c.key: "é😀" for c in columns}] * 50, truncated=True
    )
    table = store.attach(identifier, columns, title="Exact")
    size = len(rfc8785.dumps([table.model_dump(mode="json")]))
    store.max_bytes = size - 1
    with pytest.raises(ValueError, match="response limits"):
        store.stage(identifier, [c.key for c in columns], title="Exact")
    assert store.attachments() == []
    store.max_bytes = size
    assert store.stage(identifier, [c.key for c in columns], title="Exact") == table
    assert store.stage(identifier, [c.key for c in columns], title="Exact") == table
    with pytest.raises(ValueError):
        store.stage(identifier, [c.key for c in columns], title="Other")
    assert len(store.attachments()) == 1
    with pytest.raises(ValueError):
        store.attach(identifier, [columns[0].model_copy(update={"label": "Forged"})])
    with pytest.raises(ValueError):
        store.attach(identifier, [columns[0].model_copy(update={"format": "number"})])


async def test_eight_distinct_tables_and_duplicate_calls_use_shared_budget():
    budget = ToolBudget(config())
    identifier = retain_table_result(source(), budget)
    assert identifier is not None
    args = {"result_id": identifier, "column_keys": ["c0"]}
    outputs = await asyncio.gather(
        *(
            dispatch("display_table", {**args, "title": str(i)}, budget)
            for i in range(8)
        )
    )
    assert all(output["ok"] for output in outputs)
    assert len(budget.results.attachments()) == 8 and budget.calls == 8
    with pytest.raises(AppError) as caught:
        await dispatch("display_table", {**args, "title": "0"}, budget)
    assert caught.value.code == "execution_limit"
    with pytest.raises(ValueError):
        budget.results.stage(identifier, ["c0"], title="9")


async def test_final_envelope_validation_failure_removes_retained_result(monkeypatch):
    from app.query_tools import serialized as original

    budget = ToolBudget(config())

    async def retrieve(*args, **kwargs):
        return source()

    def failing(result):
        if isinstance(result, Success) and budget.results._results:
            raise ValueError("Injected final validation failure")
        return original(result)

    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    monkeypatch.setattr("app.query_tools.serialized", failing)
    output = await dispatch("search_games", {}, budget)
    assert output["error"]["code"] == "result_too_large"
    assert budget.results._results == {} and budget.results.attachments() == []


async def test_cancelled_staged_conversation_keeps_previous_snapshot(monkeypatch):
    from app.analytical_agent import analytical_answer
    from app.query_tools import dispatch as real_dispatch

    store = Conversations()
    identifier, entry = await start(store)

    async def completed(message, history):
        return ChatResponse(
            request_id="first",
            answer="Completed",
            limitations=[],
            tables=[attached()[3]],
        )

    await submit(store, identifier, entry, runner=completed)
    previous = store.snapshot(identifier, entry)
    thread = entry.thread

    async def retrieve(*args, **kwargs):
        return source()

    staged = asyncio.Event()

    async def cancelled(name, args, budget):
        result = await real_dispatch(name, args, budget)
        if name == "display_table":
            assert budget.results.attachments()
            staged.set()
            await asyncio.Event().wait()
        return result

    async def attempt(message, history):
        attachments: list[TableAttachment] = []
        answer = await analytical_answer(
            config(),
            ScriptedModel(script=[tool_call("search_games", {}), {}]),
            message,
            attachments=attachments,
        )
        return ChatResponse(
            request_id="second", answer=answer, limitations=[], tables=attachments
        )

    monkeypatch.setattr("app.query_tools.retrieve", retrieve)
    monkeypatch.setattr("app.analytical_agent.dispatch", cancelled)
    task = asyncio.create_task(submit(store, identifier, entry, runner=attempt))
    await asyncio.wait_for(staged.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert store.snapshot(identifier, entry).turns == previous.turns
    assert entry.thread == thread and len(store.saver.storage) == 1
    await store.close()
