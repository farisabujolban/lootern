import logging
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRequest,
    ModelResponse,
    ToolCallLimitMiddleware,
    wrap_model_call,
)
from langchain.tools import tool
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from .analytical_agent import analytical_answer
from .contracts import LIMITATION, AppError, SchemaResult, ToolActivity
from .model_execution import ExecutionControl, Failure, invoke_model, public_error
from .query_tools import DATA_LIMITATIONS
from .settings import Settings
from .table_attachments import TableAttachment
from .tools import get_database_schema

logger = logging.getLogger(__name__)


@wrap_model_call
async def schema_then_answer(
    request: ModelRequest,
    handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
) -> ModelResponse:
    """Require schema lookup first and disable tool calls for the final answer."""
    current = max(
        (
            index
            for index, message in enumerate(request.messages)
            if isinstance(message, HumanMessage)
        ),
        default=-1,
    )
    finished = any(
        isinstance(message, ToolMessage) for message in request.messages[current + 1 :]
    )
    return await handler(
        request.override(tool_choice="none" if finished else "get_database_schema")
    )


class ChatService:
    def __init__(
        self, settings: Settings, *, model: BaseChatModel | None = None
    ) -> None:
        self.settings = settings
        if model is None:
            if not settings.api_key.get_secret_value():
                raise AppError(
                    "missing_api_key",
                    "Add GOOGLE_API_KEY to the root .env.",
                    503,
                    False,
                )
            model = ChatGoogleGenerativeAI(
                model=settings.model,
                google_api_key=settings.api_key,
                max_output_tokens=1024,
                reasoning_effort="low",
                max_retries=0,
                timeout=25,
            )
        self.model = model

    async def answer(self, message: str) -> str:
        answer, _limitations = await self.answer_with_limitations(message)
        return answer

    async def answer_with_limitations(self, message: str) -> tuple[str, list[str]]:
        answer, limitations, _activity = await self.answer_with_activity(message)
        return answer, limitations

    async def answer_with_activity(
        self,
        message: str,
        history: list[tuple[str, str]] | None = None,
        *,
        attachments: list[TableAttachment] | None = None,
        control: ExecutionControl | None = None,
    ) -> tuple[str, list[str], list[ToolActivity]]:
        control = control or ExecutionControl(
            "analytical" if self.settings.analytical_tools else "schema",
            self.settings.agent_timeout_seconds
            if self.settings.analytical_tools
            else 30,
            self.settings.agent_model_calls if self.settings.analytical_tools else 2,
        )
        activity: list[ToolActivity] = []
        if self.settings.analytical_tools:
            try:
                limitations = list(DATA_LIMITATIONS)
                answer = await analytical_answer(
                    self.settings,
                    self.model,
                    message,
                    history=history,
                    limitations=limitations,
                    activity=activity,
                    attachments=attachments,
                    control=control,
                )
                return answer, limitations, activity
            except AppError:
                raise
            except Exception as exc:
                raise public_error(Failure()) from exc
        return (
            await self.schema_answer(
                message, activity=activity, history=history, control=control
            ),
            [LIMITATION],
            activity,
        )

    async def schema_answer(
        self,
        message: str,
        *,
        activity: list[ToolActivity] | None = None,
        history: list[tuple[str, str]] | None = None,
        control: ExecutionControl | None = None,
    ) -> str:
        execution = control or ExecutionControl("schema", 30, 2)
        calls: list[SchemaResult] = []

        @wrap_model_call
        async def retry_model(
            request: ModelRequest,
            handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
        ) -> ModelResponse:
            return await invoke_model(
                execution,
                lambda timeout: handler(
                    request.override(
                        model_settings={
                            **request.model_settings,
                            "timeout": timeout,
                            "max_retries": 0,
                        }
                    )
                ),
            )

        @tool
        async def get_database_schema_tool() -> dict[str, Any]:
            """Read the available application table columns and keys from PostgreSQL."""
            execution.remaining()
            result = await get_database_schema(self.settings)
            execution.remaining()
            calls.append(result)
            execution.completed_tools += 1
            execution.successful_tools += 1
            execution.schema_completed = True
            if activity is not None:
                activity.append(
                    ToolActivity(
                        name="get_database_schema",
                        status="success",
                        summary=f"Inspected {len(result.tables)} tables",
                        details="\n".join(table.name for table in result.tables)[
                            :20000
                        ],
                    )
                )
            return result.model_dump()

        get_database_schema_tool.name = "get_database_schema"
        # Each limiter extends agent state with its own counters.
        middleware: list[AgentMiddleware[Any, None, Any]] = [
            schema_then_answer,
            retry_model,
            ModelCallLimitMiddleware(run_limit=2, exit_behavior="error"),
            ToolCallLimitMiddleware(run_limit=1, exit_behavior="error"),
        ]
        agent = create_agent(
            model=self.model,
            tools=[get_database_schema_tool],
            system_prompt=(
                "You are Lootern's database assistant. Call get_database_schema "
                "once, then answer the user's question using only its result. "
                "Describe table names, columns, and keys concisely using plain text, not Markdown. Do not invent "
                "game rows, measurements, or additional capabilities. Explain that "
                "you can inspect the schema only. " + LIMITATION
            ),
            middleware=middleware,
            checkpointer=False,
        )
        try:
            result = await execution.run(
                lambda: agent.ainvoke(
                    {
                        "messages": [
                            *[
                                {"role": role, "content": content}
                                for pair in (history or [])
                                for role, content in zip(
                                    ("user", "assistant"), pair, strict=True
                                )
                            ],
                            {"role": "user", "content": message},
                        ]
                    },
                    config={"recursion_limit": 24},
                ),
            )
        except AppError:
            raise
        except Exception as exc:
            raise public_error(Failure()) from exc
        execution.remaining()
        final = result["messages"][-1]
        if len(calls) != 1 or not isinstance(final, AIMessage) or final.tool_calls:
            raise AppError(
                "invalid_agent_result",
                "The agent did not complete schema lookup.",
                502,
                False,
            )
        answer = final.text
        if not answer.strip() or len(answer) > 12000:
            raise AppError(
                "invalid_agent_result",
                "The model returned no usable answer.",
                502,
                False,
            )
        execution.remaining()
        logger.info("schema_lookup tool_calls=1 tables=%d", len(calls[0].tables))
        return answer
