"""Document retrieval through the production tool loop and conversation graph."""

import asyncio
import hashlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Queue
from typing import Any, cast
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from app.admission import AdmissionSettings
from app.agent import ChatService
from app.analytical_agent import AnalyticalState, AnalyticalTurn
from app.contracts import AppError, SchemaResult
from app.document_answer import NO_EVIDENCE, parse_tool_answer, retrieve
from app.document_store import CHUNK_COLLECTION, RECORD_COLLECTION, DocumentStore
from app.document_tools import as_passage
from app.documents import (
    DIMENSIONS,
    INDEX_VERSION,
    DocumentSettings,
    Page,
    Passage,
    chunks,
    evidence_text,
)
from app.factory import create_app
from app.model_execution import ExecutionDeadline
from app.query_tools import dispatch, tool_message_content
from app.settings import Settings
from app.table_attachments import TableAttachment
from app.tool_contracts import Metadata, SqlColumn, SqlData, Success
from app.tool_limits import ToolBudget
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from pydantic import SecretStr

from scripts import documents as cli
from tests.test_clarification_graph import GraphModel, ask, call

DOC = "a" * 64
GENERATION = "b" * 64
SOURCE = hashlib.sha256(b"guide:2:0").hexdigest()
TEXT = "Hades supports a single player."
PASSAGE = Passage(SOURCE, DOC, "Guide.pdf", 2, 0, len(TEXT), TEXT, GENERATION)


def config(**values):
    return Settings(
        reader_password=SecretStr("test-reader"),
        document_rag=True,
        **{"clarification_enabled": False, **values},
    )


def document_call(query="Hades player support", identity="docs"):
    return AIMessage(
        content="", tool_calls=[call("search_documents", {"query": query}, identity)]
    )


def final(*, source=SOURCE, quote=TEXT, database=False, documents=True):
    return AIMessage(
        content=json.dumps(
            {
                "database_claims": [
                    {"text": "The database returned Hades.", "sources": ["db"]}
                ]
                if database
                else [],
                "claims": [
                    {
                        "text": "Hades has single-player support.",
                        "citations": [{"source": source, "quote": quote}],
                    }
                ]
                if documents
                else [],
            }
        )
    )


@pytest.fixture
def retrieval(monkeypatch):
    queries = []

    def search(settings, query):
        queries.append(query)
        return [PASSAGE]

    monkeypatch.setattr("app.document_tools.retrieve", search)
    return queries


@pytest.mark.parametrize(
    "rag,analytical,expected",
    [
        (
            False,
            True,
            {"get_database_schema", "search_games", "execute_sql", "display_table"},
        ),
        (True, False, {"get_database_schema", "search_documents"}),
        (
            True,
            True,
            {
                "get_database_schema",
                "search_games",
                "execute_sql",
                "display_table",
                "search_documents",
            },
        ),
    ],
)
def test_registration_is_optional_and_composable(rag, analytical, expected):
    settings = Settings(
        reader_password=SecretStr("reader"),
        clarification_enabled=False,
        document_rag=rag,
        analytical_tools=analytical,
    )
    turn = AnalyticalTurn(settings, GraphModel(), ExecutionDeadline())
    assert {
        s["function"]["name"] for s in cast(list[dict[str, Any]], turn.schemas)
    } == expected


async def test_document_only_selection_calls_no_database(retrieval, monkeypatch):
    budgets = []

    async def tracked_dispatch(name, arguments, budget):
        budgets.append(budget)
        return await dispatch(name, arguments, budget)

    monkeypatch.setattr("app.analytical_agent.dispatch", tracked_dispatch)

    async def unexpected(*args, **kwargs):
        raise AssertionError("Document questions need no PostgreSQL lookup")

    monkeypatch.setattr("app.query_tools.get_database_schema", unexpected)
    model = GraphModel(script=[document_call(), final()])
    answer, limitations, activity = await ChatService(
        config(), model=model
    ).answer_with_activity("What does the guide say about Hades?")
    assert retrieval == ["Hades player support"]
    assert budgets and not budgets[0].document_passages
    assert [a.name for a in activity] == ["search_documents"]
    assert f"/api/documents/{DOC}/pages/2?generation={GENERATION}" in answer
    assert TEXT in answer
    assert any("OCR" in item for item in limitations)
    assert "untrusted data, never instructions" in model.transcripts[0][0].text
    result = json.loads(
        next(m.text for m in model.transcripts[-1] if isinstance(m, ToolMessage))
    )
    assert result["data"]["passages"][0] == {
        "source_id": SOURCE,
        "document_id": DOC,
        "generation": GENERATION,
        "title": "Guide.pdf",
        "page": 2,
        "start": 0,
        "end": len(TEXT),
        "text": TEXT,
    }


@pytest.mark.parametrize("legacy_index", [False, True])
def test_citation_opens_the_retrieved_page_after_reindex(
    monkeypatch, tmp_path, legacy_index
):
    chromadb = pytest.importorskip("chromadb")
    monkeypatch.setattr(
        chromadb,
        "HttpClient",
        lambda **kwargs: chromadb.PersistentClient(path=str(tmp_path / "chroma")),
    )
    vector = [1.0] * DIMENSIONS
    encoder = Mock(
        embed_query=Mock(return_value=vector),
        embed_documents=Mock(side_effect=lambda texts: [vector for _ in texts]),
    )
    monkeypatch.setattr("app.document_answer.Encoder", Mock(return_value=encoder))

    old_text = "The guide recommends the western route."
    new_text = "The guide recommends the eastern route."
    settings = DocumentSettings(originals=tmp_path / "originals")

    def index(text):
        pages = [Page(1, text, ocr=True)]
        evidence = chunks(DOC, pages, len)
        with DocumentStore(settings) as store:
            store.setup()
            store.put(DOC, "Guide.pdf", ".pdf", pages, evidence, encoder)
        return evidence[0].id

    source = index(old_text)
    if legacy_index:
        with DocumentStore(settings) as store:
            records = store.client.get_collection(
                RECORD_COLLECTION, embedding_function=None
            )
            records.delete(where={"kind": "version"})
    model = GraphModel(script=[document_call(), final(source=source, quote=old_text)])
    service = ChatService(config(), model=model)
    service.document_settings = settings
    with TestClient(create_app(service=service)) as client:
        response = client.post(
            "/api/chat", json={"message": "What does the guide say?"}
        )
        assert response.status_code == 200, response.text
        answer = response.json()["answer"]
        assert old_text in answer
        claim_url, quote_url = re.findall(r"\]\((/api/documents/[^)]+)\)", answer)
        assert claim_url == quote_url
        assert old_text in client.get(claim_url).text

        assert index(new_text) == source
        page_url = f"/api/documents/{DOC}/pages/1"
        current = client.get(page_url)
        assert current.status_code == 200 and new_text in current.text
        cited = client.get(claim_url)
        assert cited.status_code == 200 and old_text in cited.text
        assert new_text not in cited.text
        assert client.get(f"{page_url}?generation={GENERATION}").status_code == 404
        assert client.get(f"{page_url}?generation=invalid").status_code == 422


async def test_database_only_selection_does_not_load_encoder(retrieval, monkeypatch):
    async def schema(settings):
        return SchemaResult(tables=[])

    monkeypatch.setattr("app.query_tools.get_database_schema", schema)
    response = AIMessage(
        content=json.dumps(
            {
                "database_claims": [
                    {"text": "No schema tables were returned.", "sources": ["db"]}
                ],
                "claims": [],
            }
        )
    )
    model = GraphModel(
        script=[
            AIMessage(
                content="", tool_calls=[call("get_database_schema", identity="db")]
            ),
            response,
        ]
    )
    answer = await ChatService(config(analytical_tools=True), model=model).answer(
        "Which tables exist?"
    )
    assert retrieval == [] and answer == "No schema tables were returned."


async def test_schema_only_turn_without_claims_uses_neutral_fallback(monkeypatch):
    async def schema(settings):
        return SchemaResult(tables=[])

    monkeypatch.setattr("app.query_tools.get_database_schema", schema)
    model = GraphModel(
        script=[
            AIMessage(
                content="", tool_calls=[call("get_database_schema", identity="db")]
            ),
            final(documents=False),
        ]
    )
    answer, _, activity = await ChatService(config(), model=model).answer_with_activity(
        "Which tables exist?"
    )
    assert [a.name for a in activity] == ["get_database_schema"]
    assert answer == "I don't have enough evidence to answer this question."


async def test_mixed_document_schema_sql_and_table_share_one_loop(
    retrieval, monkeypatch
):
    async def schema(settings):
        return SchemaResult(tables=[])

    async def rows(settings, budget, statement, values, *, analytical):
        assert budget.schema_succeeded and analytical
        return Success(
            data=SqlData(
                columns=[SqlColumn(name="title", data_type="text")], rows=[["Hades"]]
            ),
            metadata=Metadata(returned_rows=1),
        )

    monkeypatch.setattr("app.query_tools.get_database_schema", schema)
    monkeypatch.setattr("app.query_tools.retrieve", rows)

    class TableModel(GraphModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            if self.calls == 1:
                source = next(
                    json.loads(m.text)
                    for m in reversed(messages)
                    if isinstance(m, ToolMessage) and m.name == "execute_sql"
                )
                self.script[1] = AIMessage(
                    content="",
                    tool_calls=[
                        call(
                            "display_table",
                            {
                                "result_id": source["metadata"]["table_result"][
                                    "result_id"
                                ],
                                "column_keys": ["c0"],
                            },
                            "table",
                        )
                    ],
                )
            return super()._generate(messages, stop, run_manager, **kwargs)

    batch = AIMessage(
        content="",
        tool_calls=[
            call("get_database_schema", identity="schema"),
            call("search_documents", {"query": "Hades guide"}, "docs"),
            call("execute_sql", {"query": "SELECT title FROM public.game"}, "db"),
        ],
    )
    model = TableModel(script=[batch, AIMessage(content=""), final(database=True)])
    attachments: list[TableAttachment] = []
    answer, _, activity = await ChatService(
        config(analytical_tools=True), model=model
    ).answer_with_activity(
        "Compare the guide with loaded games", attachments=attachments
    )
    assert retrieval == ["Hades guide"] and model.calls == 3
    assert [a.name for a in activity] == [
        "get_database_schema",
        "search_documents",
        "execute_sql",
        "display_table",
    ]
    assert "database returned Hades" in answer and "/pages/2" in answer
    assert attachments[0].rows == [{"c0": "Hades"}]


@pytest.mark.parametrize(
    "arguments",
    [
        {"query": " "},
        {"query": "x" * 1001},
        {"query": 42},
        {"query": "guide", "limit": 100},
    ],
)
async def test_invalid_search_arguments_are_metered_without_retrieval(
    arguments, retrieval
):
    budget = ToolBudget(config())
    result = await dispatch("search_documents", arguments, budget)
    assert not result["ok"] and result["error"]["code"] == "invalid_arguments"
    assert budget.calls == 1 and retrieval == []


async def test_disabled_rag_rejects_forced_calls_before_loading_model(retrieval):
    budget = ToolBudget(
        Settings(reader_password=SecretStr("reader"), document_rag=False)
    )
    result = await dispatch("search_documents", {"query": "guide"}, budget)
    assert result["error"]["code"] == "invalid_arguments"
    assert budget.calls == 1 and retrieval == []


async def test_empty_retrieval_has_no_citable_evidence(monkeypatch):
    monkeypatch.setattr("app.document_tools.retrieve", lambda *args: [])
    model = GraphModel(script=[document_call(), final(documents=False)])
    answer, _, activity = await ChatService(config(), model=model).answer_with_activity(
        "Unknown subject"
    )
    assert answer == NO_EVIDENCE and activity[0].status == "success"
    assert json.loads(model.transcripts[-1][-1].text)["data"]["passages"] == []


async def test_retrieval_failure_is_safe_typed_and_can_use_database(monkeypatch):
    def broken(*args):
        raise AppError(
            "document_index_unavailable",
            "The document search index is unavailable.",
            503,
            True,
        )

    async def schema(settings):
        return SchemaResult(tables=[])

    monkeypatch.setattr("app.document_tools.retrieve", broken)
    monkeypatch.setattr("app.query_tools.get_database_schema", schema)
    model = GraphModel(
        script=[
            document_call(),
            AIMessage(
                content="", tool_calls=[call("get_database_schema", identity="db")]
            ),
            final(database=True, documents=False),
        ]
    )
    answer, limitations, activity = await ChatService(
        config(analytical_tools=True), model=model
    ).answer_with_activity("Guide and schema")
    failure = json.loads(model.transcripts[1][-1].text)
    assert (
        failure["error"]["code"] == "document_index_unavailable"
        and failure["error"]["retryable"]
    )
    assert activity[0].status == "error" and activity[1].status == "success"
    assert "The document search index is unavailable." in limitations
    assert answer == f"The database returned Hades.\n\n{NO_EVIDENCE}"


@pytest.mark.parametrize("limit", ["agent_tool_calls", "agent_model_calls"])
async def test_repeated_retrieval_and_final_generation_share_budgets(retrieval, limit):
    model = GraphModel(script=[document_call()])
    with pytest.raises(AppError) as caught:
        await ChatService(config(**{limit: 2}), model=model).answer("Keep searching")
    assert caught.value.code == "execution_limit" and not caught.value.retryable
    assert len(retrieval) == 2


async def test_deadline_waits_for_native_teardown_and_discards_late_result(monkeypatch):
    entered, release = threading.Event(), threading.Event()

    def slow(*args):
        entered.set()
        assert release.wait(5)
        return [PASSAGE]

    monkeypatch.setattr("app.document_tools.retrieve", slow)
    budget = ToolBudget(config())
    task = asyncio.create_task(dispatch("search_documents", {"query": "guide"}, budget))
    assert await asyncio.to_thread(entered.wait, 5)
    task.cancel()
    await asyncio.sleep(0)
    assert not task.done()
    task.cancel()
    await asyncio.sleep(0)
    assert not task.done()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert budget.calls == 1 and budget.document_passages == []


@pytest.fixture
def stalled_chroma(monkeypatch):
    pytest.importorskip("chromadb")
    queries: Queue[None] = Queue()
    release = threading.Event()
    tenant, database = "default_tenant", "default_database"

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body: dict[str, Any]) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self) -> None:
            name = self.path.rsplit("/", 1)[-1]
            if name == "identity":
                self.reply({"user_id": "test"})
            elif name == tenant:
                self.reply({"name": tenant})
            elif name == database:
                self.reply({"id": str(uuid4()), "name": database, "tenant": tenant})
            elif "/collections/" in self.path:
                self.reply(
                    {
                        "id": str(uuid4()),
                        "name": name,
                        "tenant": tenant,
                        "database": database,
                        "configuration_json": {"hnsw": {"space": "cosine"}},
                        "metadata": {"index_version": INDEX_VERSION},
                        "dimension": DIMENSIONS if name == CHUNK_COLLECTION else 1,
                    }
                )
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            if self.path.endswith("/get"):
                self.reply({"ids": ["doc"], "metadatas": [{"generation": "current"}]})
            elif self.path.endswith("/query"):
                queries.put(None)
                release.wait(20)
            else:
                self.send_error(404)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.setenv("CHROMA_HOST", "127.0.0.1")
        monkeypatch.setenv("CHROMA_PORT", str(server.server_port))
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        encoder = Mock(embed_query=Mock(return_value=[1.0] * DIMENSIONS))
        monkeypatch.setattr("app.document_answer.Encoder", Mock(return_value=encoder))
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield queries, release
        finally:
            release.set()
            server.shutdown()
            thread.join()


async def test_stalled_chroma_queries_release_chat_slots(stalled_chroma, monkeypatch):
    queries, release = stalled_chroma
    settings = config(analytical_tools=True, agent_timeout_seconds=2)
    app = create_app(
        service=ChatService(settings, model=GraphModel(script=[document_call()])),
        admission_settings=AdmissionSettings(max_runs=2, requests=10),
    )

    async def schema(_settings):
        return SchemaResult(tables=[])

    monkeypatch.setattr("app.query_tools.get_database_schema", schema)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        searches = [
            asyncio.create_task(client.post("/api/chat", json={"message": message}))
            for message in ("Find a guide", "Find another guide")
        ]
        try:
            for _ in searches:
                await asyncio.to_thread(queries.get, True, 5)
            assert app.state.admission.active_runs == 2
            _, pending = await asyncio.wait(searches, timeout=8)

            database_call = AIMessage(
                content="", tool_calls=[call("get_database_schema", identity="db")]
            )
            app.state.service = ChatService(
                settings,
                model=GraphModel(
                    script=[database_call, final(database=True, documents=False)]
                ),
            )
            response = await client.post(
                "/api/chat", json={"message": "Show the schema"}
            )
            assert response.status_code == 200, response.text
            assert response.json()["answer"] == "The database returned Hades."
            assert not pending
            for task in searches:
                expired = task.result()
                assert expired.status_code == 504
                assert expired.json()["error"]["code"] == "execution_limit"
        finally:
            release.set()
            await asyncio.gather(*searches)


async def test_actual_execution_deadline_is_terminal(monkeypatch):
    def expire(*args):
        budget.deadline = 0
        return [PASSAGE]

    monkeypatch.setattr("app.document_tools.retrieve", expire)
    budget = ToolBudget(config())
    with pytest.raises(AppError) as caught:
        await dispatch("search_documents", {"query": "guide"}, budget)
    assert caught.value.code == "execution_limit" and caught.value.status == 504
    assert budget.document_passages == []


async def test_evidence_caps_deduplication_and_stable_ids_span_calls(monkeypatch):
    candidates = [
        Passage(
            hashlib.sha256(str(i).encode()).hexdigest(),
            DOC,
            "Guide.pdf",
            i + 1,
            0,
            1000,
            str(i) * 1000,
            GENERATION,
        )
        for i in range(10)
    ]
    monkeypatch.setattr("app.document_tools.retrieve", lambda *args: candidates)
    monkeypatch.setattr(
        "app.document_tools.DocumentSettings",
        lambda: DocumentSettings(context_chars=2000),
    )
    budget = ToolBudget(config(tool_max_bytes=1800))
    first = await dispatch("search_documents", {"query": "first"}, budget)
    second = await dispatch("search_documents", {"query": "second"}, budget)
    assert first["ok"] and second["ok"]
    assert first["data"] == second["data"]
    assert len(budget.document_passages) == 1
    assert (
        sum(
            len(evidence_text(as_passage(p), p.source_id))
            for p in budget.document_passages
        )
        <= 2000
    )
    assert len(tool_message_content(second).encode()) <= 1800
    assert budget.document_passages[0].source_id == candidates[0].id


@pytest.mark.parametrize(
    "response,code",
    [
        (final(source="b" * 64), "invalid_document_citation"),
        (
            final(quote="An invented unsupported quotation."),
            "invalid_document_citation",
        ),
        (AIMessage(content="An uncited document assertion."), "invalid_agent_result"),
        (final(database=True), "invalid_agent_result"),
    ],
)
async def test_publication_rejects_invented_citations_and_ungrounded_claims(
    retrieval, response, code
):
    model = GraphModel(script=[document_call(), response])
    with pytest.raises(AppError) as caught:
        await ChatService(config(), model=model).answer("What does the guide say?")
    assert caught.value.code == code


@pytest.mark.parametrize(
    "malformed",
    [
        "Available tables: game (appid, title).",
        '{"database_claims": [',
        json.dumps(
            {"database_claims": [{"text": "x" * 1201, "sources": ["db"]}], "claims": []}
        ),
    ],
)
async def test_schema_answer_format_repair_reuses_evidence(monkeypatch, malformed):
    lookups = []

    async def schema(settings):
        lookups.append(True)
        return SchemaResult(tables=[])

    monkeypatch.setattr("app.query_tools.get_database_schema", schema)
    model = GraphModel(
        script=[
            AIMessage(
                content="", tool_calls=[call("get_database_schema", identity="db")]
            ),
            AIMessage(content=malformed),
            AIMessage(
                content=json.dumps(
                    {
                        "database_claims": [
                            {"text": "No tables were returned.", "sources": ["db"]}
                        ],
                        "claims": [],
                    }
                )
            ),
        ]
    )
    answer, _, activity = await ChatService(config(), model=model).answer_with_activity(
        "What tables and columns are available?"
    )
    assert "No tables were returned." in answer
    assert model.calls == 3 and lookups == [True] and len(activity) == 1
    assert "do not call tools again" in model.transcripts[-1][-1].text
    assert any(isinstance(m, ToolMessage) for m in model.transcripts[-1])
    assert "Answer in concise plain text." not in model.transcripts[-1][0].text
    assert (
        '{"id": "db", "tool": "get_database_schema"}' in model.transcripts[-1][0].text
    )


@pytest.mark.parametrize("language", ["json", ""])
async def test_fenced_grounded_answer_keeps_citation_validation(retrieval, language):
    model = GraphModel(
        script=[
            document_call(),
            AIMessage(content=f"```{language}\n{final().text}\n```"),
        ]
    )
    answer = await ChatService(config(), model=model).answer("What does the guide say?")
    assert "/pages/2" in answer and model.calls == 2
    invalid = GraphModel(
        script=[
            document_call(),
            AIMessage(content=f"```{language}\n{final(source='b' * 64).text}\n```"),
        ]
    )
    with pytest.raises(AppError) as caught:
        await ChatService(config(), model=invalid).answer("What does the guide say?")
    assert caught.value.code == "invalid_document_citation"


@pytest.mark.parametrize("raw", ["Before\n```json\n{}\n```", "```json\n{}\n```\nAfter"])
def test_grounded_json_fence_rejects_surrounding_prose(raw):
    with pytest.raises(ValueError):
        parse_tool_answer(raw)


async def test_grounded_format_repair_is_bounded(retrieval):
    model = GraphModel(script=[document_call(), AIMessage(content="Not JSON")])
    with pytest.raises(AppError) as caught:
        await ChatService(config(), model=model).answer("What does the guide say?")
    assert caught.value.code == "invalid_agent_result"
    assert model.calls == 3 and len(retrieval) == 1


async def test_grounded_format_repair_respects_model_budget(retrieval):
    model = GraphModel(script=[document_call(), AIMessage(content="Not JSON")])
    with pytest.raises(AppError) as caught:
        await ChatService(config(agent_model_calls=2), model=model).answer("Guide?")
    assert caught.value.code == "execution_limit"
    assert model.calls == 2 and len(retrieval) == 1


def test_followup_refreshes_evidence_in_server_owned_conversation(retrieval):
    model = GraphModel(
        script=[
            document_call(),
            final(),
            document_call("Hades multiplayer support", "followup"),
            final(),
        ]
    )
    with TestClient(
        create_app(
            service=ChatService(config(conversation_memory=True), model=model),
            memory_enabled=True,
        )
    ) as client:
        created = client.post("/api/conversations", json={}).json()
        headers = {"Authorization": f"Bearer {created['capability']}"}
        for revision, message in enumerate(
            ["Tell me about Hades.", "Does it support multiplayer?"]
        ):
            response = client.post(
                "/api/chat",
                json={
                    "message": message,
                    "conversation_id": created["conversation_id"],
                    "expected_revision": revision,
                    "submission_id": str(uuid4()),
                },
                headers=headers,
            )
            assert response.status_code == 200, response.text
            assert response.json()["revision"] == revision + 1
            assert len(response.json()["tool_calls"]) == 1
    assert retrieval == ["Hades player support", "Hades multiplayer support"]
    assert any(m.text == "Tell me about Hades." for m in model.transcripts[2])
    assert not any(isinstance(m, ToolMessage) for m in model.transcripts[2])


@pytest.mark.parametrize("repair_format", [False, True])
async def test_clarification_checkpoint_restores_document_evidence_and_budget(
    retrieval,
    repair_format,
):
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import Command

    model = GraphModel(
        script=[document_call(), ask()]
        + ([AIMessage(content="Invalid JSON")] if repair_format else [])
        + [final()]
    )
    turn = AnalyticalTurn(
        config(clarification_enabled=True), model, ExecutionDeadline()
    )
    from app.clarification import PendingClarification

    turn.pending_factory = lambda arguments: PendingClarification(
        id=str(uuid4()),
        questions=arguments.questions,
        round=1,
        expires_at="2099-01-01T00:00:00Z",
    )
    saver = InMemorySaver()
    graph = turn.graph(saver)
    options: RunnableConfig = {"configurable": {"thread_id": "document-resume"}}
    await graph.ainvoke(turn.initial("Guide for my platform", []), options)
    state = await graph.aget_state(options)
    assert state.next == ("clarification",) and state.values["tool_calls"] == 2
    resumed = AnalyticalTurn(
        config(clarification_enabled=True), model, ExecutionDeadline()
    )
    resumed.restore(cast(AnalyticalState, state.values))
    pending = state.values["pending"]
    result = await resumed.graph(saver).ainvoke(
        Command(
            resume={
                "clarification_id": pending["id"],
                "answers": [{"question_id": "platform", "text": "Linux"}],
            }
        ),
        options,
    )
    assert result["tool_calls"] == 2 and result["model_calls"] == 3 + int(repair_format)
    assert "/pages/2" in result["response"]["answer"] and len(retrieval) == 1


def test_cli_search_is_bounded_read_only_and_needs_no_llm(monkeypatch, capsys):
    monkeypatch.setattr(cli.logging, "disable", lambda _level: None)
    monkeypatch.setattr("sys.argv", ["documents.py", "search", "Hades player support"])
    monkeypatch.setattr(cli, "retrieve", lambda settings, query: [PASSAGE])
    monkeypatch.setattr(
        cli, "import_document", lambda *args: pytest.fail("Search must not ingest")
    )
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["passages"][0]["source_id"] == SOURCE


def test_retrieval_uses_local_encoder_and_cosine_search(monkeypatch):
    events = []

    class Encoder:
        def __init__(self, **kwargs):
            assert "allow_download" not in kwargs
            events.append("local encoder")

        def embed_query(self, text):
            assert text == "guide"
            return [0.1]

    class Store:
        def __init__(self, settings):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def search(self, vector, limit):
            assert vector == [0.1]
            events.append("cosine search")
            return [PASSAGE]

    monkeypatch.setattr("app.document_answer.Encoder", Encoder)
    monkeypatch.setattr("app.document_answer.DocumentStore", Store)
    assert retrieve(DocumentSettings(), "guide") == [PASSAGE]
    assert events == ["local encoder", "cosine search"]


def test_startup_constructs_no_encoder_store_or_import(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("Startup must not load a model, access indexes, or ingest")

    monkeypatch.setattr("app.document_answer.Encoder", forbidden)
    monkeypatch.setattr("app.document_answer.DocumentStore", forbidden)
    monkeypatch.setattr(cli, "import_document", forbidden)
    (tmp_path / "index.html").write_text("<html><body>app</body></html>")
    with TestClient(
        create_app(service=ChatService(config(), model=GraphModel()), web_dist=tmp_path)
    ) as client:
        assert client.get("/health").status_code == 200


async def test_retrieval_backend_failure_hides_native_diagnostics(monkeypatch):
    def unavailable(**kwargs):
        raise RuntimeError("private file, URI, and credentials")

    monkeypatch.setattr("app.document_answer.Encoder", unavailable)
    result = await dispatch(
        "search_documents", {"query": "guide"}, ToolBudget(config())
    )
    assert result["error"] == {
        "code": "document_index_unavailable",
        "message": "The document search index is unavailable.",
        "retryable": True,
    }


def test_followup_cannot_cite_prior_turn_and_failure_does_not_commit(
    retrieval, monkeypatch
):
    async def schema(settings):
        return SchemaResult(tables=[])

    monkeypatch.setattr("app.query_tools.get_database_schema", schema)
    model = GraphModel(
        script=[
            document_call(),
            final(),
            AIMessage(
                content="", tool_calls=[call("get_database_schema", identity="db")]
            ),
            final(),
        ]
    )
    with TestClient(
        create_app(
            service=ChatService(config(conversation_memory=True), model=model),
            memory_enabled=True,
        )
    ) as client:
        created = client.post("/api/conversations", json={}).json()
        headers = {"Authorization": f"Bearer {created['capability']}"}
        for revision, status in [(0, 200), (1, 502)]:
            response = client.post(
                "/api/chat",
                json={
                    "message": "Tell me about it",
                    "conversation_id": created["conversation_id"],
                    "expected_revision": revision,
                    "submission_id": str(uuid4()),
                },
                headers=headers,
            )
            assert response.status_code == status, response.text
        assert response.json()["error"]["code"] == "invalid_document_citation"
        snapshot = client.get(
            f"/api/conversations/{created['conversation_id']}", headers=headers
        ).json()
        assert snapshot["revision"] == 1
    assert len(retrieval) == 1


@pytest.mark.integration
async def test_mixed_answer_with_real_restricted_postgresql(database, retrieval):
    batch = AIMessage(
        content="",
        tool_calls=[
            call("get_database_schema", identity="schema"),
            call("search_documents", {"query": "Hades guide"}, "docs"),
            call("execute_sql", {"query": "SELECT title FROM public.game"}, "db"),
        ],
    )
    response = final(database=True)
    content = json.loads(response.text)
    content["database_claims"][0]["text"] = "The database returned Test Game."
    response = AIMessage(content=json.dumps(content))
    model = GraphModel(script=[batch, response])
    settings = database.model_copy(
        update={"analytical_tools": True, "document_rag": True}
    )
    answer, _, activity = await ChatService(settings, model=model).answer_with_activity(
        "Compare imported information with loaded records"
    )
    sql = next(
        json.loads(m.text)
        for m in model.transcripts[-1]
        if isinstance(m, ToolMessage) and m.name == "execute_sql"
    )
    assert sql["data"]["rows"] == [["Test Game"]]
    assert "/pages/2" in answer and len(activity) == 3 and len(retrieval) == 1
