import json
from collections.abc import Callable, Sequence
from typing import Any

from app.contracts import LIMITATION
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from pydantic import Field


class SchemaModel(BaseChatModel):
    calls: int = 0
    input_messages: list[BaseMessage] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "schema-test"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        return self.bind(tools=tools, tool_choice=tool_choice, **kwargs)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        self.input_messages = list(messages)
        tool_results = [
            message for message in messages if isinstance(message, ToolMessage)
        ]
        if not tool_results:
            assert kwargs["tool_choice"] == "get_database_schema"
            answer = AIMessage(
                content="",
                tool_calls=[
                    {"name": "get_database_schema", "args": {}, "id": "schema-call"}
                ],
            )
        else:
            assert kwargs["tool_choice"] == "none"
            data = json.loads(tool_results[-1].text)
            names = ", ".join(table["name"] for table in data["tables"])
            answer = AIMessage(content=f"Available tables: {names}. {LIMITATION}")
        return ChatResult(generations=[ChatGeneration(message=answer)])
