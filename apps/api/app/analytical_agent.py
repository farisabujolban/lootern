"""Bounded LangChain tool loop for the opt-in analytical capability."""

import asyncio
import json
import re
from decimal import Decimal
from functools import partial
from typing import Any
from uuid import uuid4

from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import Runnable

from .contracts import AppError, ToolActivity
from .model_execution import ExecutionDeadline, ModelRetries, invoke_model, joined
from .query_tools import DATA_LIMITATIONS, dispatch, tool_message_content
from .settings import Settings
from .table_attachments import TableAttachment
from .tool_activity import describe_tool_activity
from .tool_contracts import TOOL_INPUTS
from .tool_limits import ToolBudget

DESCRIPTIONS = {
    "display_table": "Use this tool when presenting retrieved game records as a table, including comparisons, supported rankings, and lists where columns help the reader. Use it instead of writing a Markdown, HTML, or ASCII table in the answer. Select columns from a successful search/SQL result in this submission using its result_id and column keys; never supply rows, labels, or formats. Optional title has 1 to 200 characters. Text-only answers do not require this tool.",
    "get_database_schema": "Inspect complete approved tables, keys and analytical meanings. No arguments.",
    "search_games": "Search loaded games by literal title substring and structured filters. Keywords and category names have at most 200 characters; each list has at most 100 values. Lists OR within each family; families AND together.",
    "execute_sql": "Execute one read-only analytical SELECT within SQL policy v1, at most 16384 UTF-8 bytes. Use explicitly public-qualified physical tables. Supports joins, nonrecursive CTEs, aggregates, simple arithmetic and comparisons. No writes, recursive CTEs, windows, custom functions or system catalogs. Decimal cells are exact strings; dates are ISO strings.",
}
SYSTEM_PROMPT = (
    "You are Lootern's database assistant. Use only successful tools from this submission as evidence for game facts. Prior answers provide references only. "
    "Call get_database_schema, search_games, or execute_sql before answering, including when explaining unsupported questions. Display attempts do not provide evidence. "
    "Inspect the schema before writing analytical SQL. Use search_games for title searches. "
    "Plan within the tool-call budget shown below. Schema, search, SQL, and display calls all share it; failed and duplicate calls also count. "
    "Reuse successful results instead of repeating lookups. When a table would help, reserve a call for display_table. "
    "After selecting the needed table, finish with a brief text answer instead of repeating the display call. "
    "When no tool calls remain, answer from this submission's existing evidence and explain any unmet parts without inventing data. "
    "Answer in concise plain text. Explain tool failures and limitations honestly. "
    "Do not infer a global total from truncated rows; aggregate in SQL instead. "
    "Keep duplicate labels aligned with ordered cells. Respect explicit SQL LIMIT as a subset. "
    "Missing values stay unknown; never replace them with zero. Use count-pair review "
    "percentages only with a nonzero denominator and report the counts. Monthly trends "
    "require adjacent calendar months and known values; zero baselines have no percent change. "
    "Snapshot prices/reviews cannot establish historical trends. Never describe stored "
    "snapshot prices as current prices: their observation dates are unknown. "
    "When asked for a current price, explain this limit. Quote a numeric stored price "
    "only if search_games or execute_sql successfully retrieved it in this submission; "
    "schema metadata and previous answers do not establish a game's price. "
    "Do not infer currency, free-to-play status, DLC relationships, similarity or rankings. "
    "Use display_table for comparisons, supported rankings, or multiple records when columns help the reader. "
    "When presenting retrieved game records as a table, call display_table using the result ID and selected column keys from a successful tool result in this submission. "
    "Do not reproduce those records as a Markdown, HTML, or ASCII table in the answer. Write a brief explanation alongside the displayed table. "
    "Text-only answers remain appropriate when a table would not help. "
    "Do not copy rows into tool arguments. Include a concise text answer and explain truncation or missing values. "
    + " ".join(DATA_LIMITATIONS)
)


def retain_limitations(result: dict[str, Any], limitations: list[str]) -> None:
    current = (
        result["metadata"]["limitations"]
        if result["ok"]
        else [result["error"]["message"]]
    )
    for limitation in current:
        if limitation not in limitations:
            limitations.append(limitation)


def grounding_prompt(data_retrieved: bool) -> str:
    if data_retrieved:
        return SYSTEM_PROMPT
    return (
        SYSTEM_PROMPT
        + " This submission has retrieved no game records. Schema metadata "
        "does not provide game prices. Do not include numeric game prices "
        "from previous answers. Call search_games or execute_sql to retrieve "
        "a price before quoting it, or explain the limitation without a price."
    )


def is_game_data(name: str, result: dict[str, Any]) -> bool:
    return bool(result["ok"] and name in {"search_games", "execute_sql"})


def decimal_values(text: str) -> set[Decimal]:
    pattern = r"(?<![\w.])\d+(?:,\d{3})*\.\d+(?!\w|\.\d)"
    return {Decimal(value.replace(",", "")) for value in re.findall(pattern, text)}


def recalled_prices(
    message: str, answer: str, history: list[tuple[str, str]] | None
) -> set[Decimal]:
    """Identify decimal prices echoed from earlier assistant answers."""
    if not history or not re.search(
        r"\b(?:price|prices|cost|costs)\b", message + " " + answer, re.I
    ):
        return set()
    return decimal_values(" ".join(reply for _, reply in history)) & decimal_values(
        answer
    )


def tool_decimal_values(name: str, result: dict[str, Any]) -> set[Decimal]:
    if name != "execute_sql" or not result["ok"]:
        return set()
    return decimal_values(json.dumps(result["data"]["rows"]))


def validate_final(response: AIMessage, completed: int) -> None:
    if not completed or not response.text.strip() or len(response.text) > 12000:
        raise AppError(
            "invalid_agent_result", "The model returned no grounded answer.", 502, False
        )


async def invoke_binding(
    binding: Runnable[LanguageModelInput, AIMessage],
    transcript: list[BaseMessage],
    timeout: int,
) -> AIMessage:
    return await binding.ainvoke(transcript, timeout=timeout, max_retries=0)


async def analytical_answer(
    settings: Settings,
    model: BaseChatModel,
    message: str,
    *,
    history: list[tuple[str, str]] | None = None,
    limitations: list[str] | None = None,
    activity: list[ToolActivity] | None = None,
    attachments: list[TableAttachment] | None = None,
    deadline: ExecutionDeadline | None = None,
) -> str:
    tool_activity = activity if activity is not None else []
    budget = ToolBudget(settings, execution=deadline)
    retries = ModelRetries(
        budget.remaining,
        AppError("execution_limit", "The execution deadline was reached.", 504, False),
        request_id=deadline.request_id if deadline is not None else str(uuid4()),
        path="analytical",
    )
    observed_limitations = limitations if limitations is not None else []
    schemas = [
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
    bound = model.bind_tools(schemas)
    grounding = model.bind_tools(schemas, tool_choice="required")
    messages: list[BaseMessage] = [SystemMessage(SYSTEM_PROMPT)]
    messages.extend(history_messages(history))
    messages.append(HumanMessage(message))

    async def run() -> str:
        completed = 0
        data_retrieved = False
        fresh_prices: set[Decimal] = set()
        for _ in range(settings.agent_model_calls):
            budget.remaining()
            messages[0] = SystemMessage(
                grounding_prompt(data_retrieved)
                + f" Tool-call budget for this submission: {settings.agent_tool_calls} total, "
                f"{budget.calls} used, {settings.agent_tool_calls - budget.calls} remaining."
            )
            binding = bound if completed else grounding
            response = await invoke_model(
                retries, partial(invoke_binding, binding, messages)
            )
            if not isinstance(response, AIMessage):
                raise AppError(
                    "invalid_agent_result",
                    "The model returned no usable answer.",
                    502,
                    False,
                )
            messages.append(response)
            if response.invalid_tool_calls:
                for _call in response.invalid_tool_calls:
                    budget.reserve()
                raise AppError(
                    "invalid_agent_result",
                    "The model returned an invalid tool call.",
                    502,
                    False,
                )
            if not response.tool_calls:
                validate_final(response, completed)
                if recalled_prices(message, response.text, history) - fresh_prices:
                    messages.append(
                        HumanMessage(
                            "That answer repeats a price from history without fresh game "
                            "records. Retrieve it with search_games or execute_sql before "
                            "quoting it, or explain the limitation without a numeric price."
                        )
                    )
                    continue
                return response.text
            for call in response.tool_calls:
                result = await joined(dispatch(call["name"], call["args"], budget))
                data_retrieved = data_retrieved or is_game_data(call["name"], result)
                fresh_prices.update(tool_decimal_values(call["name"], result))
                tool_activity.append(
                    describe_tool_activity(call["name"], call["args"], result)
                )
                completed += int(
                    call["name"]
                    in {"get_database_schema", "search_games", "execute_sql"}
                )
                retain_limitations(result, observed_limitations)
                messages.append(
                    ToolMessage(
                        content=tool_message_content(result),
                        tool_call_id=call["id"],
                    )
                )
        raise AppError(
            "execution_limit", "The model call limit was reached.", 502, False
        )

    try:
        timeout = budget.remaining()
        answer = await asyncio.wait_for(run(), timeout)
        budget.remaining()
        publish_tables(budget, attachments)
        return answer
    except asyncio.TimeoutError as exc:
        raise AppError(
            "execution_limit", "The execution deadline was reached.", 504, False
        ) from exc
    finally:
        budget.results.clear()


def history_messages(history: list[tuple[str, str]] | None) -> list[BaseMessage]:
    return [
        item
        for question, answer in history or []
        for item in (HumanMessage(question), AIMessage(answer))
    ]


def publish_tables(
    budget: ToolBudget, attachments: list[TableAttachment] | None
) -> None:
    if attachments is None:
        return
    try:
        tables = budget.results.attachments()
    except ValueError as exc:
        raise AppError(
            "result_too_large", "Table attachments exceed response limits.", 502, False
        ) from exc
    budget.remaining()
    attachments.extend(tables)
