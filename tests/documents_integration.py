"""Explicit suite. Run through scripts/test_documents.py, never a developer graph."""

import asyncio
import json
import os

import pytest
from app.document_ingest import scan
from app.document_store import DocumentStore, Encoder
from app.documents import DIMENSIONS, DocumentSettings
from neo4j.exceptions import Neo4jError
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from scripts.documents import import_document


@pytest.fixture
def settings(tmp_path):
    assert os.environ.get("DOCUMENT_TEST_ISOLATED") == "true", (
        "Use scripts/test_documents.py"
    )
    return DocumentSettings(originals=tmp_path / "originals")


def test_real_clamav_accepts_clean_and_rejects_eicar(settings):
    scan(b"A harmless document about Hades.", settings.clam_host, settings.clam_port)
    # EICAR is a standard antivirus test string, not executable malware.
    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    with pytest.raises(ValueError, match="clean"):
        scan(eicar, settings.clam_host, settings.clam_port)


def make_pdf(path):
    writer = PdfWriter()
    for text in (
        "Hades is a roguelike game set in the Greek underworld.",
        "Hades supports a single player and has no multiplayer mode.",
    ):
        page = writer.add_blank_page(612, 792)
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {
                        NameObject("/F1"): DictionaryObject(
                            {
                                NameObject("/Type"): NameObject("/Font"),
                                NameObject("/Subtype"): NameObject("/Type1"),
                                NameObject("/BaseFont"): NameObject("/Helvetica"),
                            }
                        )
                    }
                )
            }
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 14 Tf 30 700 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    writer.write(path)


def test_real_pdf_import_bm25_vector_and_idempotent_reimport(
    settings, tmp_path, monkeypatch, capsys
):
    path = tmp_path / "hades.pdf"
    make_pdf(path)
    with DocumentStore(settings) as store:
        store.setup()
        store.setup()
    identifier, pages, count = import_document(path, settings)
    assert pages == count == 2
    assert (settings.originals / f"{identifier}.pdf").read_bytes() == path.read_bytes()
    vector = Encoder().encode(["Does Hades have multiplayer?"])[0]
    assert len(vector) == DIMENSIONS
    with DocumentStore(settings) as store:
        lexical, semantic = store.search("multiplayer", vector, 10)
        assert lexical[0].page == 2
        assert semantic and semantic[0].page == 2
        record = store.page(identifier, 2)
        assert record is not None and "single player" in record["text"]
        before = store.read("MATCH (c:LooternChunk) RETURN count(c) AS n")[0]["n"]
    assert import_document(path, settings) == (identifier, pages, count)
    with DocumentStore(settings) as store:
        after = store.read("MATCH (c:LooternChunk) RETURN count(c) AS n")[0]["n"]
        assert before == after == 2
        assert store.read("MATCH (s:LooternCorpus) RETURN s.chunks AS n")[0]["n"] == 2

    from app.query_tools import dispatch
    from app.settings import Settings
    from app.tool_limits import ToolBudget
    from pydantic import SecretStr

    from scripts import documents as cli

    budget = ToolBudget(
        Settings(reader_password=SecretStr("unused"), document_rag=True)
    )
    result = asyncio.run(
        dispatch("search_documents", {"query": "Hades multiplayer"}, budget)
    )
    assert result["ok"] and result["data"]["passages"]
    assert result["data"]["passages"][0]["page"] == 2
    assert result["data"]["passages"][0]["document_id"] == identifier
    assert budget.calls == 1
    monkeypatch.setattr("sys.argv", ["documents.py", "search", "Hades multiplayer"])
    monkeypatch.setattr(cli.logging, "disable", lambda _level: None)
    assert cli.main() == 0
    output = json.loads(capsys.readouterr().out)
    assert (
        output["passages"][0]["source_id"] == result["data"]["passages"][0]["source_id"]
    )


def test_failed_import_rolls_back_existing_index(settings, tmp_path):
    path = tmp_path / "guide.txt"
    path.write_text("A guide to exploration, farming, and fishing in Stardew Valley.")
    identifier, _, _ = import_document(path, settings)
    with DocumentStore(settings) as store:
        before = store.page(identifier, 1)
        # A malformed chunk row fails after deleting the previous chunks/pages.
        with store.driver.session(database=store.database) as session:
            with pytest.raises(Neo4jError):
                session.execute_write(
                    store._put,
                    identifier,
                    "changed",
                    ".txt",
                    [],
                    [{"id": "broken", "postings": "invalid"}],
                )
        assert store.page(identifier, 1) == before
        lexical, _ = store.search("fishing", Encoder().encode(["fishing"])[0], 10)
        assert any(p.document_id == identifier for p in lexical)


def test_scanned_pdf_uses_real_tesseract_and_retains_page(settings, tmp_path):
    path = tmp_path / "scan.pdf"
    with Image.new("RGB", (1600, 500), "white") as image:
        draw = ImageDraw.Draw(image)
        draw.text(
            (60, 100),
            "Hades supports a single player.",
            fill="black",
            font=ImageFont.load_default(size=60),
        )
        image.save(path, "PDF", resolution=120)
    identifier, pages, count = import_document(path, settings)
    assert pages == 1 and count >= 1
    with DocumentStore(settings) as store:
        record = store.page(identifier, 1)
        assert record is not None and record["ocr"] is True
        assert "single player" in record["text"].lower()


def test_http_upload_worker_indexes_after_scan_and_rejects_eicar(settings):
    from app.agent import ChatService
    from app.factory import create_app
    from app.settings import Settings
    from fastapi.testclient import TestClient
    from pydantic import SecretStr

    from tests.test_clarification_graph import GraphModel

    with DocumentStore(settings) as store:
        store.setup()
    Encoder(allow_download=True, cache=settings.model_cache).encode(["readiness"])
    service = ChatService(
        Settings(reader_password=SecretStr("unused"), document_rag=True),
        model=GraphModel(),
    )
    service.document_settings = settings
    with TestClient(create_app(service=service)) as client:
        response = client.post(
            "/api/documents/upload",
            files={
                "file": (
                    "upload-guide.txt",
                    b"Uploaded guide about the single player game Hades.",
                )
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["status"] == "indexed"
        identifier = response.json()["document_id"]
        assert client.get(f"/api/documents/{identifier}/pages/1").status_code == 200
        assert client.get(f"/api/documents/{identifier}/original").content.startswith(
            b"Uploaded guide"
        )
        before = set(settings.originals.iterdir())
        eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
        rejected = client.post(
            "/api/documents/upload", files={"file": ("test.txt", eicar)}
        )
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["error"]["code"] == "document_scan_rejected"
        assert set(settings.originals.iterdir()) == before
    with DocumentStore(settings) as store:
        lexical, semantic = store.search(
            "Uploaded guide", Encoder().encode(["Uploaded guide"])[0], 20
        )
        assert any(p.document_id == identifier for p in lexical)
        assert any(p.document_id == identifier for p in semantic)
