"""Upload contracts, ingestion failures, admission, and worker teardown."""

import asyncio
import hashlib
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
from app import document_pipeline as pipeline
from app import document_upload as uploads
from app.agent import ChatService
from app.contracts import AppError
from app.documents import DocumentSettings
from app.factory import create_app
from app.settings import Settings
from fastapi.testclient import TestClient
from pydantic import SecretStr

from tests.test_clarification_graph import GraphModel


def service(enabled=True):
    return ChatService(
        Settings(reader_password=SecretStr("reader"), document_rag=enabled),
        model=GraphModel(),
    )


@pytest.fixture
def ingestion(monkeypatch, tmp_path):
    events = []
    config = DocumentSettings(originals=tmp_path / "originals")

    def scan(*args):
        events.append("scan")

    class Encoder:
        def __init__(self, **kwargs):
            assert kwargs["allow_download"] is False
            events.append("encoder")

        def token_count(self, text):
            return len(text)

        def encode(self, texts):
            events.append("embed")
            return [[0.1] for _ in texts]

    class Store:
        def __init__(self, settings):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def put(self, identifier, title, suffix, pages, chunks, vectors):
            assert title == "guide.txt"
            assert (config.originals / f"{identifier}.txt").is_file()
            events.append("index")

    async def ingest(path, title, settings):
        identifier, pages, count = await asyncio.to_thread(
            pipeline.import_document, path, config, allow_download=False, title=title
        )
        events.append("complete")
        return uploads.DocumentUploaded(
            document_id=identifier, pages=pages, chunks=count, status="indexed"
        )

    monkeypatch.setattr(pipeline, "scan", scan)
    monkeypatch.setattr(pipeline, "Encoder", Encoder)
    monkeypatch.setattr(pipeline, "DocumentStore", Store)
    monkeypatch.setattr(uploads, "ingest_upload", ingest)
    return events, config


def test_upload_reuses_scan_storage_extract_chunk_embed_and_index(ingestion):
    events, config = ingestion
    data = b"A document about single player games."
    with TestClient(create_app(service=service())) as client:
        response = client.post(
            "/api/documents/upload", files={"file": ("guide.txt", data)}
        )
    assert response.status_code == 201, response.text
    assert response.json() == {
        "document_id": hashlib.sha256(data).hexdigest(),
        "pages": 1,
        "chunks": 1,
        "status": "indexed",
    }
    assert events == ["scan", "encoder", "embed", "index", "complete"]
    assert len(list(config.originals.iterdir())) == 1
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "failure,code,status,stored",
    [
        ("scan", "document_scan_rejected", 422, False),
        ("scanner", "document_scanner_unavailable", 503, False),
        ("extract", "document_extraction_failed", 422, True),
        ("encode", "document_indexing_failed", 503, True),
        ("index", "document_indexing_failed", 503, True),
    ],
)
def test_failed_upload_never_reports_indexed(
    ingestion, monkeypatch, failure, code, status, stored
):
    events, config = ingestion

    def fail(*args, **kwargs):
        if failure == "scanner":
            raise OSError("private scanner host")
        raise ValueError("private document content or credentials")

    if failure in {"scan", "scanner"}:
        monkeypatch.setattr(pipeline, "scan", fail)
    elif failure == "extract":
        monkeypatch.setattr(pipeline, "extract", fail)
    elif failure == "encode":
        monkeypatch.setattr(pipeline.Encoder, "encode", fail)
    else:
        monkeypatch.setattr(pipeline.DocumentStore, "put", fail)
    with TestClient(create_app(service=service())) as client:
        response = client.post(
            "/api/documents/upload", files={"file": ("guide.txt", b"A readable guide.")}
        )
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    assert "private" not in response.text and "indexed" not in response.text
    assert config.originals.exists() is stored
    assert "complete" not in events


@pytest.mark.parametrize(
    "name,data",
    [
        ("file.docx", b"zip"),
        ("file.pdf", b"fake pdf"),
        ("guide.txt", b""),
        ("guide.txt", b"binary\x00data"),
        ("guide.txt", b"\xff"),
    ],
)
def test_invalid_files_fail_before_scanning(ingestion, name, data):
    events, _ = ingestion
    with TestClient(create_app(service=service())) as client:
        response = client.post("/api/documents/upload", files={"file": (name, data)})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_document"
    assert events == []


def test_upload_disabled_and_multipart_shape(ingestion):
    events, _ = ingestion
    with TestClient(create_app(service=service(False))) as client:
        assert (
            client.post(
                "/api/documents/upload", files={"file": ("guide.txt", b"text")}
            ).status_code
            == 404
        )
    with TestClient(create_app(service=service())) as client:
        requests: list[dict[str, Any]] = [
            {"json": {}},
            {"files": [("file", ("a.txt", b"text")), ("file", ("b.txt", b"text"))]},
            {"files": {"wrong": ("a.txt", b"text")}},
            {"files": {"file": ("a.txt", b"text")}, "data": {"extra": "field"}},
        ]
        for arguments in requests:
            assert client.post("/api/documents/upload", **arguments).status_code == 422
    assert events == []


def test_success_waits_for_index_and_concurrent_upload_is_rejected(
    ingestion, monkeypatch
):
    events, _ = ingestion
    entered, release = threading.Event(), threading.Event()
    original = pipeline.DocumentStore.put

    def hold(*args):
        entered.set()
        assert release.wait(5)
        original(*args)

    monkeypatch.setattr(pipeline.DocumentStore, "put", hold)
    with (
        TestClient(create_app(service=service())) as client,
        ThreadPoolExecutor() as executor,
    ):
        first = executor.submit(
            client.post,
            "/api/documents/upload",
            files={"file": ("guide.txt", b"Readable text.")},
        )
        assert entered.wait(5)
        try:
            assert not first.done() and "complete" not in events
            rejected = client.post(
                "/api/documents/upload", files={"file": ("guide.txt", b"text")}
            )
            assert rejected.status_code == 429
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 201
        assert (
            client.post(
                "/api/documents/upload",
                files={"file": ("guide.txt", b"Readable text.")},
            ).status_code
            == 201
        )


async def test_streamed_oversize_body_rejected_without_content_length(
    monkeypatch, ingestion
):
    from starlette import formparsers

    temporary_files = []
    temporary = formparsers.SpooledTemporaryFile

    def spool(*args, **kwargs):
        file = temporary(*args, **kwargs)
        temporary_files.append(file)
        return file

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", spool)
    monkeypatch.setattr("app.factory.UPLOAD_BODY_BYTES", 200)

    async def body():
        yield b'--test\r\nContent-Disposition: form-data; name="file"; filename="guide.txt"\r\n\r\n'
        yield b"a" * 150
        pytest.fail("The server must stop consuming oversized uploads")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(service=service())),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/api/documents/upload",
            content=body(),
            headers={"Content-Type": "multipart/form-data; boundary=test"},
        )
    assert (
        response.status_code == 413
        and response.json()["error"]["code"] == "document_too_large"
    )
    assert temporary_files and all(file.closed for file in temporary_files)


@pytest.mark.parametrize("size,status", [(10, 201), (11, 422)])
def test_backend_file_size_limit_applies_before_scan(
    ingestion, monkeypatch, size, status
):
    events, _ = ingestion
    monkeypatch.setattr(uploads, "MAX_FILE_BYTES", 10)
    with TestClient(create_app(service=service())) as client:
        result = client.post(
            "/api/documents/upload", files={"file": ("guide.txt", b"x" * size)}
        )
    assert result.status_code == status
    assert bool(events) is (status == 201)


async def test_slow_upload_receipt_has_deadline(monkeypatch):
    monkeypatch.setattr("app.factory.UPLOAD_RECEIVE_SECONDS", 0.01)

    async def body():
        await asyncio.sleep(1)
        yield b"data"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(service=service())),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/api/documents/upload",
            content=body(),
            headers={"Content-Type": "multipart/form-data; boundary=test"},
        )
    assert response.status_code == 408


@pytest.mark.parametrize("cancel", [False, True])
async def test_worker_timeout_or_cancel_kills_and_reaps_process(
    monkeypatch, tmp_path, cancel
):
    original = asyncio.create_subprocess_exec
    processes = []

    async def spawn(*args, **kwargs):
        process = await original(
            sys.executable, "-c", "import time; time.sleep(60)", **kwargs
        )
        processes.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(uploads, "UPLOAD_PROCESS_SECONDS", 0.1)
    task = asyncio.create_task(
        uploads.ingest_upload(tmp_path / "upload.txt", "guide.txt", DocumentSettings())
    )
    if cancel:
        while not processes:
            await asyncio.sleep(0.001)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        with pytest.raises(AppError) as caught:
            await task
        assert caught.value.code == "document_processing_timeout"
    assert processes[0].returncode is not None and processes[0].returncode != 0


def test_built_documents_route_and_upload_openapi(tmp_path):
    (tmp_path / "index.html").write_text('<html lang="en"><body>app</body></html>')
    with TestClient(create_app(service=service(), web_dist=tmp_path)) as client:
        assert client.get("/documents").status_code == 200
        assert client.get("/documents").content == client.get("/").content
    contract = create_app().openapi()["paths"]["/api/documents/upload"]["post"]
    assert contract["operationId"] == "uploadDocument"
    assert (
        contract["requestBody"]["content"]["multipart/form-data"]["schema"][
            "properties"
        ]["file"]["format"]
        == "binary"
    )
