"""Check Python admission against Node's real JSON encoding and frontend parser."""

import json
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from app.agent import ChatService
from app.contracts import ChatResponse
from app.factory import create_app
from app.table_attachments import TableAttachment, validate_table_bytes
from fastapi.testclient import TestClient
from pydantic import ValidationError

from tests.test_analytical_agent import ScriptedModel, config

ROOT = Path(__file__).resolve().parents[1]


def browser_contract(tables, **payload):
    node = shutil.which("node")
    assert node is not None, "Cross-language attachment tests require Node.js >=22.19"
    result = subprocess.run(  # noqa: S603
        [node, "--experimental-strip-types", "apps/web/tests/attachment-contract.mjs"],
        cwd=ROOT,
        input=json.dumps({"tables": tables, **payload}),
        text=True,
        capture_output=True,
        check=True,
        timeout=15,
    )
    return json.loads(result.stdout)


def tables_with_numbers(number, count=1):
    return [
        {
            "id": f"table-{index}",
            "title": "Data",
            "columns": [
                {"key": "n", "label": "Number", "format": "number"},
                {"key": "s", "label": "Text", "format": "text"},
            ],
            "rows": [{"n": number, "s": 'é😀\\\n"'} for _ in range(50)],
            "metadata": {"query_truncated": False},
        }
        for index in range(count)
    ]


def test_original_python_limit_would_publish_browser_invalid_attachment():
    tables = tables_with_numbers(1e-6)
    legacy_size = len(
        json.dumps(tables, ensure_ascii=False, separators=(",", ":")).encode()
    )
    tables[0]["rows"][0]["s"] += "x" * (65536 - legacy_size)
    assert browser_contract(tables)["bytes"] == 65686
    with pytest.raises(ValidationError, match="byte limit"):
        ChatResponse(request_id="test", answer="Data", limitations=[], tables=tables)


@pytest.mark.parametrize("number", [1e-6, 1e-7, 1.0, -0.0, 5e-324, 9007199254740991])
@pytest.mark.parametrize("count", [1, 2])
@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_cross_language_boundary_and_committed_snapshot(number, count, offset):
    tables = tables_with_numbers(number, count)
    size = browser_contract(tables)["bytes"]
    tables[0]["rows"][0]["s"] += "x" * (65536 + offset - size)
    assert browser_contract(tables)["bytes"] == 65536 + offset
    if offset > 0:
        result = browser_contract(
            tables,
            response={
                "request_id": "test",
                "answer": "Data",
                "limitations": [],
                "tables": tables,
            },
        )
        assert result["accepted"] == [False]
        with pytest.raises(ValueError, match="byte limit"):
            validate_table_bytes([TableAttachment.model_validate(t) for t in tables])
        return

    validated = [TableAttachment.model_validate(t) for t in tables]
    validate_table_bytes(validated)

    class Service(ChatService):
        async def answer_with_activity(
            self, message, history=None, *, attachments=None, deadline=None
        ):
            assert attachments is not None
            attachments.extend(validated)
            return "Data", [], []

    # This fixture replaces the complete answer service; it exercises publication
    # and byte encoding without enabling the real analytical graph.
    service = Service(
        config().model_copy(update={"analytical_tools": False}),
        model=ScriptedModel(script=[]),
    )
    with TestClient(create_app(service=service, memory_enabled=True)) as client:
        created = client.post("/api/conversations", json={}).json()
        headers = {"Authorization": "Bearer " + created["capability"]}
        response = client.post(
            "/api/chat",
            headers=headers,
            json={
                "message": "Show data",
                "conversation_id": created["conversation_id"],
                "submission_id": str(uuid4()),
                "expected_revision": 0,
            },
        )
        assert response.status_code == 200, response.text
        snapshot = client.get(
            "/api/conversations/" + created["conversation_id"], headers=headers
        )
        assert snapshot.status_code == 200
        assert snapshot.json()["revision"] == 1
        assert len(snapshot.json()["turns"]) == 1
        result = browser_contract(
            tables, response=response.json(), snapshot=snapshot.json(), handle=created
        )
        assert result["accepted"] == [True, True]
