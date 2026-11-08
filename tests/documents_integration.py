"""Explicit suite. Run through scripts/test_documents.py, never a developer server."""

import asyncio
import json
import os
import shlex
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from app.document_answer import GroundedAnswer, publish, retrieve
from app.document_ingest import scan
from app.document_store import (
    CHUNK_COLLECTION,
    RECORD_COLLECTION,
    DocumentStore,
    Encoder,
)
from app.documents import DIMENSIONS, DocumentSettings, Page, chunks
from chromadb import Collection
from chromadb.errors import NotFoundError
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from scripts.documents import import_document
from scripts.test_documents import docker, wait_for_chroma

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "use_example_env", [False, True], ids=["defaults", "example-env"]
)
def test_chroma_gateway_uses_a_separate_host_port(
    use_example_env, monkeypatch, tmp_path
):
    monkeypatch.delenv("CHROMA_PORT", raising=False)
    monkeypatch.setenv("POSTGRES_PASSWORD", "compose-test")
    default_port = DocumentSettings().chroma_port
    env_file = tmp_path / ".env"
    env_file.touch()
    if use_example_env:
        env_file = ROOT / ".env.example"
    monkeypatch.setitem(DocumentSettings.model_config, "env_file", env_file)

    services = json.loads(
        docker(
            "compose",
            "--env-file",
            str(env_file),
            "-f",
            str(ROOT / "compose.yaml"),
            "-f",
            str(ROOT / "compose.documents.yaml"),
            "--profile",
            "document-host",
            "--profile",
            "app",
            "config",
            "--format",
            "json",
        )
    )["services"]
    (gateway_port,) = services["chroma-gateway"]["ports"]
    api_package = json.loads(
        (ROOT / "apps/api/package.json").read_text(encoding="utf-8")
    )
    dev_command = shlex.split(api_package["scripts"]["dev"])
    dev_port = int(dev_command[dev_command.index("--port") + 1])

    published_port = int(gateway_port["published"])
    assert published_port != dev_port
    assert published_port == default_port == DocumentSettings().chroma_port
    assert gateway_port["host_ip"] == "127.0.0.1"
    assert (
        gateway_port["target"]
        == int(services["app"]["environment"]["CHROMA_PORT"])
        == 8000
    )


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


def make_pdf(
    path,
    texts=(
        "Hades is a roguelike game set in the Greek underworld.",
        "Hades supports a single player and has no multiplayer mode.",
    ),
):
    writer = PdfWriter()
    for text in texts:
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


def test_real_pdf_import_cosine_citation_and_idempotent_reimport(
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
        ranked = store.search(vector, 10)
        assert [passage.page for passage in ranked] == [2, 1]
        record = store.page(identifier, 2)
        assert record is not None and "single player" in record["text"]
        evidence = ranked[0]
        assert not evidence.ocr and evidence.title == path.name
        assert record["text"][evidence.start : evidence.end] == evidence.text
        answer = GroundedAnswer.model_validate(
            {
                "claims": [
                    {
                        "text": "Hades is single player.",
                        "citations": [
                            {
                                "source": evidence.id,
                                "quote": "Hades supports a single player",
                            }
                        ],
                    }
                ],
            }
        )
        published = publish(answer, ranked)
        assert (
            f"/api/documents/{identifier}/pages/2?generation={evidence.generation}"
            in published
        )
        assert "Hades supports a single player" in published
        before = tuple(
            store.client.get_collection(name).count()
            for name in (CHUNK_COLLECTION, RECORD_COLLECTION)
        )
    assert import_document(path, settings) == (identifier, pages, count)
    with DocumentStore(settings) as store:
        after = tuple(
            store.client.get_collection(name).count()
            for name in (CHUNK_COLLECTION, RECORD_COLLECTION)
        )
        assert before == after == (2, 4)
        assert [item.id for item in store.search(vector, 10)] == [
            item.id for item in ranked
        ]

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


def test_collections_require_explicit_setup(settings, monkeypatch):
    monkeypatch.setattr("app.document_store.CHUNK_COLLECTION", "uninitialized-chunks")
    monkeypatch.setattr("app.document_store.RECORD_COLLECTION", "uninitialized-records")
    with DocumentStore(settings) as store:
        before = store.client.list_collections()
        with pytest.raises(NotFoundError):
            store.search([1.0] * DIMENSIONS, 1)
        with pytest.raises(NotFoundError):
            store.page("a" * 64, 1)
        assert store.client.list_collections() == before


@pytest.mark.parametrize("concurrent_publish", [False, True])
def test_failed_multibatch_reimport_keeps_complete_versions_searchable(
    settings, tmp_path, monkeypatch, concurrent_publish
):
    path = tmp_path / "guide.txt"
    path.write_text(
        f"A guide to exploration, farming, and fishing in Stardew Valley. Concurrent case {concurrent_publish}."
    )
    with DocumentStore(settings) as store:
        store.setup()
    identifier, _, _ = import_document(path, settings)
    encoder = Encoder(cache=settings.model_cache)
    vector = encoder.embed_query("fishing")
    monkeypatch.setattr("app.document_store.WRITE_BATCH_SIZE", 1)
    pages = [
        Page(1, "An introduction to fishing and exploration."),
        Page(2, "Farming, fishing, and how to plant crops in Stardew Valley."),
    ]
    passages = chunks(identifier, pages, encoder.token_count)
    entered, release = threading.Event(), threading.Event()
    upsert = Collection.upsert

    def fail_after_first_batch(self, *args, **kwargs):
        result = upsert(self, *args, **kwargs)
        if (
            self.name == CHUNK_COLLECTION
            and kwargs["metadatas"][0]["title"] == "Interrupted version"
        ):
            entered.set()
            assert release.wait(30)
            raise RuntimeError("Interrupted after a committed chunk batch")
        return result

    def reimport(title):
        with DocumentStore(settings) as store:
            store.put(identifier, title, ".txt", pages, passages, encoder)

    def visible(store):
        return [p for p in store.search(vector, 50) if p.document_id == identifier]

    monkeypatch.setattr(Collection, "upsert", fail_after_first_batch)
    with DocumentStore(settings) as reader, ThreadPoolExecutor() as pool:
        pending = pool.submit(reimport, "Interrupted version")
        try:
            assert entered.wait(30)
            first = reader.page(identifier, 1)
            assert first and first["title"] == path.name
            assert [p.title for p in visible(reader)] == [path.name]
            if concurrent_publish:
                reimport("Complete version")
                second = reader.page(identifier, 2)
                assert second and second["text"] == pages[1].text
        finally:
            release.set()
        with pytest.raises(RuntimeError, match="Interrupted after"):
            pending.result()
        expected_title = "Complete version" if concurrent_publish else path.name
        active = visible(reader)
        assert len(active) == (2 if concurrent_publish else 1)
        assert {p.title for p in active} == {expected_title}
        first = reader.page(identifier, 1)
        assert first and first["title"] == expected_title


def make_scanned_pdf(path, text):
    with Image.new("RGB", (1600, 500), "white") as image:
        draw = ImageDraw.Draw(image)
        draw.text(
            (60, 100),
            text,
            fill="black",
            font=ImageFont.load_default(size=60),
        )
        image.save(path, "PDF", resolution=120)


def test_scanned_pdf_uses_real_tesseract_and_retains_page(settings, tmp_path):
    with DocumentStore(settings) as store:
        store.setup()
    path = tmp_path / "scan.pdf"
    make_scanned_pdf(path, "Hades supports a single player.")
    identifier, pages, count = import_document(path, settings)
    assert pages == 1 and count >= 1
    with DocumentStore(settings) as store:
        record = store.page(identifier, 1)
        assert record is not None and record["ocr"] is True
        assert "single player" in record["text"].lower()
        result = next(
            p
            for p in retrieve(settings, "Hades single player")
            if p.document_id == identifier
        )
        assert result.ocr
        assert record["text"][result.start : result.end] == result.text


@pytest.fixture
def upload_client(settings):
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
    with TestClient(
        create_app(service=service), headers={"Origin": "http://testserver"}
    ) as client:
        yield client


def test_http_upload_worker_indexes_after_scan_and_rejects_eicar(
    settings, upload_client
):
    client = upload_client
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
    rejected = client.post("/api/documents/upload", files={"file": ("test.txt", eicar)})
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["error"]["code"] == "document_scan_rejected"
    assert set(settings.originals.iterdir()) == before

    def uploaded_passage():
        return next(
            p
            for p in retrieve(settings, "Uploaded guide about the game Hades")
            if p.document_id == identifier
        )

    passage = uploaded_passage()
    docker("restart", os.environ["DOCUMENT_TEST_CHROMA_CONTAINER"], timeout=60)
    wait_for_chroma(settings.chroma_port)
    assert uploaded_passage() == passage
    assert client.get(f"/api/documents/{identifier}/pages/1").status_code == 200


def test_http_upload_uses_tesseract_outside_worker_path(
    upload_client, tmp_path, monkeypatch
):
    path = tmp_path / "upload-scan.pdf"
    make_scanned_pdf(path, "Hades takes place in the Greek underworld.")
    # Reproduce a host installation absent from the worker's restricted PATH.
    monkeypatch.setattr(os, "defpath", str(tmp_path / "worker-bin"))
    response = upload_client.post(
        "/api/documents/upload", files={"file": (path.name, path.read_bytes())}
    )
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["status"] == "indexed" and result["pages"] == 1
    evidence = upload_client.get(f"/api/documents/{result['document_id']}/pages/1")
    assert evidence.status_code == 200, evidence.text
    assert "Page 1. OCR." in evidence.text
    assert "greek underworld" in evidence.text.lower()
