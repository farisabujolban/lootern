import json

from app.contracts import LIMITATION
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class SchemaModel(BaseChatModel):
    calls: int = 0

    @property
    def _llm_type(self):
        return "schema-test"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        return self.bind(tools=tools, tool_choice=tool_choice, **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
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
            data = json.loads(tool_results[-1].content)
            names = ", ".join(table["name"] for table in data["tables"])
            answer = AIMessage(content=f"Available tables: {names}. {LIMITATION}")
        return ChatResult(generations=[ChatGeneration(message=answer)])
