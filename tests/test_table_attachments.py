"""Provider-free contracts, request isolation, publication, and display retention."""

from dataclasses import replace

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
    return budget, result, identifier, budget.results.attachments()[0]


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
    retain_table_result(source(), budget)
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
    for _ in range(2):
        store.retain(columns, [{"value": "x" * 33000}], truncated=False)
    with pytest.raises(ValueError, match="byte limit"):
        store.attachments()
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
        script=[tool_call("search_games", {}), AIMessage(content="Explanation")]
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
    assert all("result_id" not in item.text for item in model.observed)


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
    assert len(budget.results.attachments()) == 1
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
