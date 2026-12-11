"""Deterministic orchestration checks without live provider requests."""

import asyncio
import json
from typing import Any

import pytest
from app.agent import ChatService
from app.analytical_agent import analytical_answer
from app.contracts import AppError
from app.factory import create_app
from app.query_tools import dispatch
from app.settings import Settings
from app.tool_limits import ToolBudget
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field, SecretStr

from tests.fakes import SchemaModel


class ScriptedModel(SchemaModel):
    script: list[AIMessage | dict[str, Any]] = Field(default_factory=list)
    observed: list[ToolMessage] = Field(default_factory=list)
    tool_choices: list[str | None] = Field(default_factory=list)
    grounding_prompts: list[str] = Field(default_factory=list)
    explain_without_lookup: bool = False

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.observed = [
            message for message in messages if isinstance(message, ToolMessage)
        ]
        self.calls += 1
        self.grounding_prompts.append(messages[0].text)
        self.tool_choices.append(kwargs.get("tool_choice"))
        assert {tool["function"]["name"] for tool in kwargs["tools"]} == {
            "get_database_schema",
            "search_games",
            "execute_sql",
            "display_table",
        }
        # A provider may answer unsupported questions immediately unless a tool
        # is required. Simulate both provider behaviors with the same script.
        index = min(self.calls - 1, len(self.script) - 1)
        if (
            self.explain_without_lookup
            and not self.observed
            and kwargs.get("tool_choice") != "required"
        ):
            index = -1
        step = self.script[index]
        if isinstance(step, dict):
            # Resolve a real reference delivered by production dispatch, never a fixed ID.
            references = [
                json.loads(item.text).get("metadata", {}).get("table_result")
                for item in self.observed
            ]
            reference = [item for item in references if item is not None][
                step.get("result_index", -1)
            ]
            arguments = {
                "result_id": reference["result_id"],
                "column_keys": step.get(
                    "column_keys", [item["key"] for item in reference["columns"]]
                ),
            }
            if "title" in step:
                arguments["title"] = step["title"]
            step = tool_call("display_table", arguments, step.get("count", 1))
        return ChatResult(generations=[ChatGeneration(message=step)])


def tool_call(name: str, arguments: dict[str, Any], count: int = 1) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": name, "args": arguments, "id": f"call-{i}"} for i in range(count)
        ],
    )


def config(**values: Any) -> Settings:
    return Settings(
        reader_password=SecretStr("test-reader"),
        analytical_tools=True,
        **{"document_rag": False, "clarification_enabled": False, **values},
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
    assert "retrieved no game records" in model.grounding_prompts[-1]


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


@pytest.mark.parametrize(
    "settings,count,expected_calls,expected_dispatches,message",
    [
        (config(agent_tool_calls=2), 1, 3, 3, "The tool call limit was reached."),
        (config(agent_tool_calls=2), 3, 1, 3, "The tool call limit was reached."),
        (config(agent_model_calls=2), 1, 2, 2, "The model call limit was reached."),
    ],
    ids=["repeated-tool-calls", "batched-tool-calls", "model-calls"],
)
def test_api_call_budget_exhaustion_is_non_retryable_502(
    settings: Settings,
    count: int,
    expected_calls: int,
    expected_dispatches: int,
    message: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    budgets: list[ToolBudget] = []

    async def tracked_dispatch(
        name: str, arguments: dict[str, Any], budget: ToolBudget
    ) -> dict[str, Any]:
        budgets.append(budget)
        return await dispatch(name, arguments, budget)

    monkeypatch.setattr("app.analytical_agent.dispatch", tracked_dispatch)
    model = ScriptedModel(
        script=[tool_call("search_games", {"filters": {"bad": 1}}, count)]
    )
    with TestClient(create_app(service=ChatService(settings, model=model))) as client:
        response = client.post("/api/chat", json={"message": "Keep calling"})
    assert response.json()["error"] == {
        "code": "execution_limit",
        "message": message,
        "retryable": False,
    }
    assert "answer" not in response.json()
    assert response.headers["x-request-id"] == response.json()["request_id"]
    assert model.calls == expected_calls
    assert len(budgets) == expected_dispatches
    assert budgets[-1].calls == 2
    assert response.status_code == 502


def test_api_deadline_exhaustion_remains_non_retryable_504(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cancelled = []
    entered = asyncio.Event()

    async def expire_after_dispatch(work, timeout):
        task = asyncio.ensure_future(work)
        try:
            # Let model admission finish before expiring the request. A short
            # wall-clock budget can reject the model before dispatch ever starts.
            await asyncio.wait_for(entered.wait(), timeout)
            return await asyncio.wait_for(task, timeout=0)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def slow(*_args, **_kwargs):
        try:
            entered.set()
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    monkeypatch.setattr("app.analytical_agent.dispatch", slow)
    monkeypatch.setattr("app.model_execution.wait_for", expire_after_dispatch)
    settings = config(agent_timeout_seconds=30)
    model = ScriptedModel(script=[tool_call("get_database_schema", {})])
    with TestClient(create_app(service=ChatService(settings, model=model))) as client:
        response = client.post("/api/chat", json={"message": "Schema"})
    assert response.status_code == 504
    assert response.json()["error"] == {
        "code": "execution_limit",
        "message": "The execution deadline was reached.",
        "retryable": False,
    }
    assert "answer" not in response.json()
    assert response.headers["x-request-id"] == response.json()["request_id"]
    assert cancelled == [True]
    assert model.calls == 1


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
@pytest.mark.parametrize(
    "question,explanation",
    [
        ("Which DLC belongs to Test Game?", "DLC relationships are unsupported."),
        (
            "Rank games by similarity to Test Game.",
            "Similarity rankings are unsupported.",
        ),
    ],
)
def test_api_explains_unsupported_questions_after_required_grounding(
    database: Settings, question: str, explanation: str
) -> None:
    from app.factory import create_app
    from fastapi.testclient import TestClient

    model = ScriptedModel(
        explain_without_lookup=True,
        script=[tool_call("get_database_schema", {}), AIMessage(content=explanation)],
    )
    settings = database.model_copy(update={"analytical_tools": True})
    with TestClient(create_app(service=ChatService(settings, model=model))) as client:
        response = client.post("/api/chat", json={"message": question})
    assert response.status_code == 200
    assert response.json()["answer"] == explanation
    assert model.tool_choices == ["required", None]
    result = json.loads(model.observed[0].text)
    assert result["ok"] and len(result["data"]["tables"]) == 15


@pytest.mark.integration
@pytest.mark.parametrize("offset", [0, -1])
async def test_float_byte_boundary_matches_delivered_tool_message(
    database: Settings, offset: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    import psycopg
    from app.query_tools import BYTE_LIMIT, DATA_LIMITATIONS
    from app.tool_contracts import Metadata, SqlColumn, SqlData, Success

    candidate = Success(
        data=SqlData(
            columns=[SqlColumn(name="abs", data_type="float8") for _ in range(13)],
            rows=[[1e-7] * 13],
        ),
        metadata=Metadata(
            returned_rows=1, truncated=True, limitations=[*DATA_LIMITATIONS, BYTE_LIMIT]
        ),
    )
    from uuid import UUID

    from app.query_tools import table_reference

    monkeypatch.setattr("app.query_tools.uuid4", lambda: UUID(int=1))
    candidate.metadata.table_result = table_reference(True, candidate.data.columns)
    # Calculate the boundary independently of the production size helper.
    expected = json.dumps(
        candidate.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":")
    )
    bound = len(expected.encode("utf-8")) + offset
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("INSERT INTO public.game (appid,title) VALUES (101,'Second')")
    query = (
        "SELECT abs('1e-7'), abs('1e-7'), abs('1e-7'), abs('1e-7'), abs('1e-7'), "
        "abs('1e-7'), abs('1e-7'), abs('1e-7'), abs('1e-7'), abs('1e-7'), "
        "abs('1e-7'), abs('1e-7'), abs('1e-7') FROM public.game"
    )
    model = ScriptedModel(
        script=[
            tool_call("get_database_schema", {}),
            tool_call("execute_sql", {"query": query}),
            AIMessage(content="Done."),
        ]
    )

    async def bounded_dispatch(name, arguments, budget):
        if name == "execute_sql":
            budget.settings = budget.settings.model_copy(
                update={"tool_max_bytes": bound}
            )
        return await dispatch(name, arguments, budget)

    monkeypatch.setattr("app.analytical_agent.dispatch", bounded_dispatch)
    await analytical_answer(database, model, query)
    content = model.observed[-1].text
    result = json.loads(content)
    assert len(content.encode("utf-8")) <= bound
    if offset == 0:
        assert content == expected
        assert result["ok"] and result["metadata"]["truncated"]
    else:
        assert not result["ok"] and result["error"]["code"] == "result_too_large"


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
    from app.tool_contracts import AGENT_INPUTS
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
        for name, contract in AGENT_INPUTS.items()
    ]
    converted = convert_to_genai_function_declarations(specs)
    declarations = converted[0].function_declarations
    assert declarations and [item.name for item in declarations] == list(AGENT_INPUTS)
    parameters = declarations[1].parameters
    assert parameters and parameters.properties
    filters = parameters.properties["filters"]
    assert filters.properties and {
        "appids",
        "windows",
        "released_from",
        "sort_by",
    } <= set(filters.properties)

    clarification = declarations[-1].parameters
    assert declarations[-1].name == "ask_clarification"
    assert clarification and clarification.properties
    questions = clarification.properties["questions"]
    assert questions.items and questions.items.properties
    assert {"id", "prompt", "kind", "choices", "allow_skip"} <= set(
        questions.items.properties
    )
    choices = questions.items.properties["choices"]
    assert choices.items and choices.items.properties
    assert {"id", "label"} <= set(choices.items.properties)
    # Gemini's converter drops array bounds; the strict backend schema enforces them.
    raw = AGENT_INPUTS["ask_clarification"].model_json_schema()
    assert raw["properties"]["questions"]["maxItems"] == 8


async def test_sql_requires_successful_schema_in_this_budget(monkeypatch):
    async def unexpected(*args, **kwargs):
        raise AssertionError("Ungrounded SQL must not reach validation or PostgreSQL")

    monkeypatch.setattr("app.query_tools.validate_sql", unexpected)
    first, second = ToolBudget(config()), ToolBudget(config())
    first.schema_succeeded = True
    result = await dispatch(
        "execute_sql", {"query": "SELECT count(*) FROM public.game"}, second
    )
    assert not result["ok"] and result["error"]["code"] == "schema_required"
    assert second.calls == 1


@pytest.mark.integration
async def test_followup_uses_fresh_database_evidence(database: Settings) -> None:
    import psycopg
    from langchain_core.messages import HumanMessage

    class FreshModel(SchemaModel):
        seen: list = Field(default_factory=list)
        grounding_prompts: list[str] = Field(default_factory=list)

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            self.calls += 1
            self.seen = list(messages)
            self.grounding_prompts.append(messages[0].text)
            tools = [m for m in messages if isinstance(m, ToolMessage)]
            if not tools:
                response = tool_call("get_database_schema", {})
            elif len(tools) == 1:
                response = tool_call(
                    "execute_sql",
                    {"query": "SELECT title FROM public.game WHERE appid = 100"},
                )
            else:
                response = AIMessage(
                    content=json.loads(tools[-1].text)["data"]["rows"][0][0]
                )
            return ChatResult(generations=[ChatGeneration(message=response)])

    model = FreshModel()
    service = ChatService(
        database.model_copy(update={"analytical_tools": True}), model=model
    )
    first, _, _ = await service.answer_with_activity("Which game is 100?")
    assert first == "Test Game"
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute(
            "UPDATE public.game SET title = 'Changed title' WHERE appid = 100"
        )
    second, _, activity = await service.answer_with_activity(
        "What about that one now?", [("Which game is 100?", first)]
    )
    assert second == "Changed title" and model.calls == 6
    # A previous successful lookup must not give a follow-up fresh-data authority.
    assert "retrieved no game records" in model.grounding_prompts[3]
    assert "retrieved no game records" in model.grounding_prompts[4]
    assert "retrieved no game records" not in model.grounding_prompts[5]
    assert len([m for m in model.seen if isinstance(m, ToolMessage)]) == 2
    assert any(
        isinstance(m, HumanMessage) and m.text == "Which game is 100?"
        for m in model.seen
    )
    assert [item.name for item in activity] == ["get_database_schema", "execute_sql"]


@pytest.mark.integration
async def test_recalled_price_is_retrieved_again_before_answering(
    database: Settings,
) -> None:
    import psycopg

    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("UPDATE public.game SET price = 19.99 WHERE appid = 100")
    model = ScriptedModel(
        script=[
            tool_call("get_database_schema", {}),
            AIMessage(content="The stored price is 14.99."),
            tool_call(
                "execute_sql",
                {"query": "SELECT price FROM public.game WHERE appid = 100"},
            ),
            AIMessage(content="The stored price is 19.99; current pricing is unknown."),
        ]
    )
    answer = await analytical_answer(
        database.model_copy(update={"analytical_tools": True}),
        model,
        "What is that game's current price?",
        history=[("Find Test Game's price", "The stored price is 14.99.")],
    )
    assert "19.99" in answer and "14.99" not in answer
    assert model.calls == 4
    assert "19.99" in model.observed[-1].text


async def test_recalled_price_repair_obeys_model_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def schema_only(*_args, **_kwargs):
        return {
            "ok": True,
            "data": {"tables": []},
            "metadata": {"limitations": []},
        }

    monkeypatch.setattr("app.analytical_agent.dispatch", schema_only)
    model = ScriptedModel(
        script=[
            tool_call("get_database_schema", {}),
            AIMessage(content="The stored price is 14.99."),
        ]
    )
    with pytest.raises(AppError) as caught:
        await analytical_answer(
            config(agent_model_calls=3),
            model,
            "What is that game's price?",
            history=[("Find its price", "Its price is 14.99.")],
        )
    assert caught.value.code == "execution_limit" and not caught.value.retryable
    assert model.calls == 3


@pytest.mark.integration
@pytest.mark.parametrize(
    "sql,empty", [(False, False), (False, True), (True, False), (True, True)]
)
def test_http_query_display_and_text_with_real_references(
    database: Settings, sql: bool, empty: bool
) -> None:
    script: list[AIMessage | dict[str, Any]] = []
    if sql:
        script.extend(
            [
                tool_call("get_database_schema", {}),
                tool_call(
                    "execute_sql",
                    {
                        "query": (
                            "SELECT title AS same, title AS same, release_date, windows, price FROM public.game WHERE appid = -1"
                            if empty
                            else "SELECT title AS same, title AS same, release_date, windows, price FROM public.game"
                        )
                    },
                ),
                {
                    "column_keys": ["c4", "c1", "c2", "c3", "c0"],
                    "title": "Selected query",
                },
            ]
        )
    else:
        script.extend(
            [
                tool_call("search_games", {"keywords": "absent" if empty else "Test"}),
                {
                    "column_keys": ["windows", "title", "release_date"],
                    "title": "Selected query",
                },
            ]
        )
    script.append(
        AIMessage(content="These are loaded results; missing values are unknown.")
    )
    model = ScriptedModel(script=script)
    settings = database.model_copy(update={"analytical_tools": True})
    with TestClient(create_app(service=ChatService(settings, model=model))) as client:
        response = client.post("/api/chat", json={"message": "Show data"})
    assert response.status_code == 200, response.text
    payload = response.json()
    query = json.loads(model.observed[-2].text)
    ack = json.loads(model.observed[-1].text)
    table = payload["tables"][0]
    assert table["id"] == ack["data"]["attachment_id"]
    assert ack["data"].keys() == {"attachment_id"}
    assert "table_result" not in ack["metadata"]
    assert bool(table["rows"]) is not empty
    if sql:
        keys = [column["key"] for column in table["columns"]]
        assert [list(row.values()) for row in table["rows"]] == [
            [row[int(key[1:])] for key in keys] for row in query["data"]["rows"]
        ]
        assert table["columns"][1]["label"] == table["columns"][-1]["label"] == "same"
    else:
        assert table["rows"] == [
            {key: game[key] for key in ["windows", "title", "release_date"]}
            for game in query["data"]["games"]
        ]
    assert payload["answer"] == "These are loaded results; missing values are unknown."
    assert payload["tool_calls"][-1]["name"] == "display_table"
