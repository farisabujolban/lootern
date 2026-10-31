"""Deterministic questionnaire graph for the built browser harness only."""

import json
from typing import Any

from app.agent import ChatService
from app.contracts import AppError
from app.query_tools import DATA_LIMITATIONS
from app.settings import Settings
from app.tool_contracts import Game, Metadata, SearchData, Success
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import SecretStr

from tests.fakes import SchemaModel

QUESTIONS = [
    {
        "id": "platform",
        "prompt": "Which platform?",
        "kind": "single_choice",
        "choices": [
            {"id": "linux-id", "label": "Linux"},
            {"id": "mac-id", "label": "Mac"},
        ],
    },
    {
        "id": "tags",
        "prompt": "Which tags?",
        "kind": "multiple_choice",
        "min_selections": 2,
        "max_selections": 2,
        "choices": [
            {"id": "a", "label": "Action"},
            {"id": "b", "label": "Adventure"},
            {"id": "c", "label": "Casual"},
        ],
    },
    {
        "id": "detail",
        "prompt": "Any details?",
        "kind": "freeform",
        "max_freeform_chars": 10,
    },
    {
        "id": "optional",
        "prompt": "Any constraints?",
        "kind": "freeform",
        "required": False,
        "allow_skip": True,
    },
]


async def retrieve(*args: Any, **kwargs: Any) -> Success[SearchData]:
    return Success(
        data=SearchData(
            games=[
                Game(
                    appid=100,
                    title="Fixture game",
                    release_date=None,
                    windows=True,
                    mac=None,
                    linux=None,
                )
            ]
        ),
        metadata=Metadata(returned_rows=1, limitations=list(DATA_LIMITATIONS)),
    )


class QuestionnaireModel(SchemaModel):
    failure: bool = False

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        if self.calls == 1:
            step = AIMessage(
                content="",
                tool_calls=[{"name": "search_games", "args": {}, "id": "search"}],
            )
        elif self.calls == 2:
            source = next(
                json.loads(m.text)
                for m in reversed(messages)
                if isinstance(m, ToolMessage)
            )
            step = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "display_table",
                        "args": {
                            "result_id": source["metadata"]["table_result"][
                                "result_id"
                            ],
                            "column_keys": ["title"],
                            "title": "Selected games",
                        },
                        "id": "display",
                    },
                    {
                        "name": "ask_clarification",
                        "args": {"questions": QUESTIONS},
                        "id": "clarify",
                    },
                ],
            )
        elif self.failure:
            raise AppError(
                "fixture_failure", "Synthetic continuation failed.", 502, False
            )
        else:
            step = AIMessage(
                content="These selected results answer your original comparison."
            )
        return ChatResult(generations=[ChatGeneration(message=step)])


def service(failure: bool = False) -> ChatService:
    return ChatService(
        Settings(
            reader_password=SecretStr("fixture"),
            api_key=SecretStr("fixture"),
            analytical_tools=True,
            clarification_enabled=True,
        ),
        model=QuestionnaireModel(failure=failure),
    )
