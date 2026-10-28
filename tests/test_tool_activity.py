"""Completed tool activity is accurate, bounded, and isolated per request."""

import asyncio

import pytest
from app.agent import ChatService
from app.contracts import ChatResponse, SchemaResult, Table, ToolActivity
from app.factory import create_app
from app.settings import Settings
from app.tool_activity import describe_tool_activity
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from pydantic import SecretStr, ValidationError

from tests.fakes import SchemaModel
from tests.test_analytical_agent import ScriptedModel, config, tool_call


async def test_schema_activity_is_isolated_between_concurrent_requests(monkeypatch):
    async def schema(_settings):
        await asyncio.sleep(0)
        return SchemaResult(tables=[Table(name="game", columns=[], constraints=[])])

    monkeypatch.setattr("app.agent.get_database_schema", schema)
    service = ChatService(
        Settings(reader_password=SecretStr("test-reader")), model=SchemaModel()
    )
    first, second = await asyncio.gather(
        service.answer_with_activity("Schema"), service.answer_with_activity("Schema")
    )
    for _answer, _limitations, activity in [first, second]:
        assert len(activity) == 1
        assert activity[0].model_dump() == {
            "name": "get_database_schema",
            "status": "success",
            "summary": "Inspected 1 tables",
            "details": "game",
        }
    assert first[2] is not second[2]
    with TestClient(create_app(service=service)) as client:
        body = client.post("/api/chat", json={"message": "Schema"}).json()
    assert body["tool_calls"] == [first[2][0].model_dump()]


async def test_analytical_activity_tracks_order_errors_and_truncation(monkeypatch):
    async def dispatch(name, arguments, budget):
        if name == "get_database_schema":
            return {
                "ok": True,
                "data": {"tables": [{"name": "game"}]},
                "metadata": {"limitations": []},
            }
        if name == "search_games":
            return {
                "ok": False,
                "error": {"code": "invalid_arguments", "message": "Safe failure"},
            }
        return {
            "ok": True,
            "data": {"rows": [["private-row"]]},
            "metadata": {"returned_rows": 1, "truncated": True, "limitations": []},
        }

    monkeypatch.setattr("app.analytical_agent.dispatch", dispatch)
    model = ScriptedModel(
        script=[
            tool_call("get_database_schema", {}),
            tool_call("search_games", {"filters": {"bad": "private-input"}}),
            tool_call("execute_sql", {"query": "SELECT title FROM public.game"}),
            AIMessage(content="One matching row."),
        ]
    )
    with TestClient(create_app(service=ChatService(config(), model=model))) as client:
        response = client.post("/api/chat", json={"message": "Find games"})
    assert response.status_code == 200
    activity = response.json()["tool_calls"]
    assert [item["name"] for item in activity] == [
        "get_database_schema",
        "search_games",
        "execute_sql",
    ]
    assert [item["status"] for item in activity] == ["success", "error", "success"]
    assert activity[1]["details"] == "Error code: invalid_arguments"
    assert activity[2]["summary"] == "Returned 1 rows (results truncated)"
    assert activity[2]["details"] == "SELECT title FROM public.game"
    assert "private-row" not in str(activity) and "private-input" not in str(activity)


def test_search_details_use_validated_filters_and_no_raw_rows():
    activity = describe_tool_activity(
        "search_games",
        {"keywords": "Half-Life"},
        {
            "ok": True,
            "data": {"games": ["private-row"]},
            "metadata": {"returned_rows": 1, "truncated": False},
        },
    )
    assert '"keywords": "Half-Life"' in activity.details
    assert "private-row" not in activity.details


def test_activity_contract_rejects_invalid_states_and_excess_records():
    with pytest.raises(ValidationError):
        ToolActivity.model_validate(
            {"name": "search_games", "status": "running", "summary": "Searching"}
        )
    item = ToolActivity(name="search_games", status="success", summary="Done")
    with pytest.raises(ValidationError):
        ChatResponse(
            request_id="bounded", answer="Done", limitations=[], tool_calls=[item] * 9
        )
