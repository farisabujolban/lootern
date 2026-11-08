"""Verify benchmark evidence capture and abstention without a live judge."""

import pytest
from app.agent import ChatService

from scripts.run_ragas import Case, score_case
from tests.test_clarification_graph import GraphModel
from tests.test_document_agent import PASSAGE, config, document_call, final


@pytest.mark.parametrize("publishes_claim,expected", [(False, 1.0), (True, 0.0)])
async def test_abstention_uses_published_answer_and_model_evidence(
    monkeypatch, publishes_claim, expected
):
    monkeypatch.setattr("app.document_tools.retrieve", lambda *_: [PASSAGE])
    model = GraphModel(
        script=[
            document_call(),
            document_call(identity="second-search"),
            final(documents=publishes_claim),
        ]
    )
    service = ChatService(config(), model=model)
    case = Case(id="absent", question="What does the game cost?", reference=None)

    result = await score_case(case, service, None, None)

    assert result["scores"] == {
        "abstention": expected,
        "factual_correctness": None,
        "faithfulness": None,
    }
    assert [passage["text"] for passage in result["retrieved_passages"]] == [
        PASSAGE.text
    ]


async def test_missing_answer_is_a_scored_case(monkeypatch):
    monkeypatch.setattr("app.document_tools.retrieve", lambda *_: [PASSAGE])
    model = GraphModel(script=[document_call(), final(documents=False)])
    service = ChatService(config(), model=model)
    case = Case(
        id="known", question="Does it support a single player?", reference=PASSAGE.text
    )

    result = await score_case(case, service, None, None)

    assert result["scores"] == {
        "abstention": None,
        "factual_correctness": 0.0,
        "faithfulness": None,
    }
