"""Deterministic orchestration checks without live provider requests."""

import asyncio
import json
from typing import Any

import pytest
from app.agent import ChatService
from app.analytical_agent import analytical_answer
from app.contracts import AppError
from app.settings import Settings
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field, SecretStr

from tests.fakes import SchemaModel


class ScriptedModel(SchemaModel):
    script: list[AIMessage] = Field(default_factory=list)
    observed: list[ToolMessage] = Field(default_factory=list)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.observed = [
            message for message in messages if isinstance(message, ToolMessage)
        ]
        self.calls += 1
        assert {tool["function"]["name"] for tool in kwargs["tools"]} == {
            "get_database_schema",
            "search_games",
            "execute_sql",
        }
        return ChatResult(
            generations=[
                ChatGeneration(
                    message=self.script[min(self.calls - 1, len(self.script) - 1)]
                )
            ]
        )


def tool_call(name: str, arguments: dict[str, Any], count: int = 1) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": name, "args": arguments, "id": f"call-{i}"} for i in range(count)
        ],
    )


def config(**values: Any) -> Settings:
    return Settings(
        reader_password=SecretStr("test-reader"), analytical_tools=True, **values
    )


async def test_invalid_arguments_can_be_explained_without_fabricated_success() -> None:
    model = ScriptedModel(
        script=[
            tool_call("search_games", {"filters": {"bad": 1}}),
            AIMessage(content="That filter is unsupported."),
        ]
    )
    assert (
        await analytical_answer(config(), model, "Try that filter")
        == "That filter is unsupported."
    )
    result = json.loads(model.observed[0].text)
    assert not result["ok"] and result["error"]["code"] == "invalid_arguments"


@pytest.mark.parametrize("count", [1, 9])
async def test_repeated_or_batched_calls_stop_at_eight(count: int) -> None:
    model = ScriptedModel(
        script=[tool_call("search_games", {"filters": {"bad": 1}}, count)]
    )
    with pytest.raises(AppError) as caught:
        await analytical_answer(config(), model, "Keep calling")
    assert caught.value.code == "execution_limit" and not caught.value.retryable
    assert model.calls == (9 if count == 1 else 1)


async def test_model_cap_and_ungrounded_answer() -> None:
    model = ScriptedModel(script=[tool_call("unknown_tool", {})])
    with pytest.raises(AppError) as caught:
        await analytical_answer(config(agent_model_calls=2), model, "Keep calling")
    assert caught.value.code == "execution_limit" and model.calls == 2
    with pytest.raises(AppError) as caught:
        await analytical_answer(
            config(),
            ScriptedModel(script=[AIMessage(content="Invented result")]),
            "Guess",
        )
    assert caught.value.code == "invalid_agent_result"


async def test_provider_deadline_and_safe_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def slow(*_args, **_kwargs):
        await asyncio.sleep(10)

    monkeypatch.setattr("app.agent.analytical_answer", slow)
    # The expanded loop owns the actual request deadline; the service maps exceptions.
    monkeypatch.setattr("app.analytical_agent.dispatch", slow)
    model = ScriptedModel(script=[tool_call("get_database_schema", {})])
    with pytest.raises(AppError) as caught:
        await analytical_answer(config(agent_timeout_seconds=0.01), model, "Schema")
    assert caught.value.code == "execution_limit"

    async def broken(*_args, **_kwargs):
        raise RuntimeError("provider-secret-and-query")

    monkeypatch.setattr("app.agent.analytical_answer", broken)
    with pytest.raises(AppError) as caught:
        await ChatService(config(), model=model).answer("Schema")
    assert caught.value.code == "agent_unavailable" and "provider-secret" not in str(
        caught.value
    )


@pytest.mark.integration
async def test_multi_tool_grounding_with_real_postgresql(database: Settings) -> None:
    model = ScriptedModel(
        script=[
            tool_call("get_database_schema", {}),
            tool_call("search_games", {"keywords": "Test"}),
            tool_call(
                "execute_sql", {"query": "SELECT count(*) AS games FROM public.game"}
            ),
            AIMessage(
                content="The loaded fixture has one game, Test Game. This does not establish Steam coverage."
            ),
        ]
    )
    service = ChatService(
        database.model_copy(update={"analytical_tools": True}), model=model
    )
    answer = await service.answer("Find Test Game and count loaded games")
    assert "one game" in answer and model.calls == 4
    results = [json.loads(message.text) for message in model.observed]
    assert results[1]["data"]["games"][0]["title"] == "Test Game"
    assert results[2]["data"]["rows"] == [[1]]
    assert all(result["metadata"]["limitations"] for result in results)


@pytest.mark.integration
def test_api_retains_truncation_even_if_model_omits_it(database: Settings) -> None:
    import psycopg
    from app.factory import create_app
    from app.query_tools import ROW_LIMIT
    from fastapi.testclient import TestClient

    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute(
            "INSERT INTO public.game (appid,title) VALUES (101,'Another fixture')"
        )
    model = ScriptedModel(
        script=[
            tool_call("search_games", {}),
            AIMessage(content="Here is one returned game."),
        ]
    )
    settings = database.model_copy(
        update={"analytical_tools": True, "tool_max_rows": 1}
    )
    with TestClient(create_app(service=ChatService(settings, model=model))) as client:
        response = client.post("/api/chat", json={"message": "List games"})
    assert response.status_code == 200
    assert ROW_LIMIT in response.json()["limitations"]


def test_real_provider_adapter_retains_generated_nested_filter_schema() -> None:
    from app.analytical_agent import DESCRIPTIONS
    from app.tool_contracts import TOOL_INPUTS
    from langchain_google_genai._function_utils import (
        convert_to_genai_function_declarations,
    )

    specs = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": DESCRIPTIONS[name],
                "parameters": contract.model_json_schema(),
            },
        }
        for name, contract in TOOL_INPUTS.items()
    ]
    converted = convert_to_genai_function_declarations(specs)
    declarations = converted[0].function_declarations
    assert declarations and [item.name for item in declarations] == list(TOOL_INPUTS)
    parameters = declarations[1].parameters
    assert parameters and parameters.properties
    filters = parameters.properties["filters"]
    assert filters.properties and {
        "appids",
        "windows",
        "released_from",
        "sort_by",
    } <= set(filters.properties)
