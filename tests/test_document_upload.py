"""Upload contracts, ingestion failures, admission, and worker teardown."""

import asyncio
import hashlib
import signal
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from app import document_ingest
from app import document_pipeline as pipeline
from app import document_upload as uploads
from app.agent import ChatService
from app.contracts import AppError
from app.documents import DocumentSettings
from app.factory import create_app
from app.settings import Settings
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.types import Message, Scope

from tests.test_clarification_graph import GraphModel

SAME_ORIGIN_HEADERS = {"Origin": "http://testserver"}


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

        def put(self, identifier, title, suffix, pages, chunks, encoder):
            encoder.encode([chunk.text for chunk in chunks])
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
    with TestClient(
        create_app(service=service()), headers=SAME_ORIGIN_HEADERS
    ) as client:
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
    "origins",
    [
        pytest.param(["http://127.0.0.1:8001"], id="different-port"),
        pytest.param(["https://127.0.0.1:8000"], id="different-scheme"),
        pytest.param(["http://localhost:8000"], id="different-host"),
        pytest.param(["null"], id="opaque-origin"),
        pytest.param([], id="missing-origin"),
        pytest.param(
            ["http://127.0.0.1:8000", "http://127.0.0.1:8001"],
            id="duplicate-origin",
        ),
    ],
)
async def test_upload_requires_same_origin_before_reading_body(monkeypatch, origins):
    ingest = AsyncMock(
        return_value=uploads.DocumentUploaded(
            document_id="a" * 64, pages=1, chunks=1, status="indexed"
        )
    )
    monkeypatch.setattr(uploads, "ingest_upload", ingest)
    body_read = False

    async def body():
        nonlocal body_read
        body_read = True
        yield (
            b"--test\r\n"
            b'Content-Disposition: form-data; name="file"; filename="guide.txt"\r\n'
            b"\r\nReadable text.\r\n"
            b"--test--\r\n"
        )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(service=service())),
        base_url="http://127.0.0.1:8000",
    ) as client:
        response = await client.post(
            "/api/documents/upload",
            content=body(),
            headers=[
                ("Content-Type", "multipart/form-data; boundary=test"),
                *(("Origin", origin) for origin in origins),
            ],
        )

    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "document_upload_origin_forbidden"
    assert error["retryable"] is False
    assert not body_read
    ingest.assert_not_called()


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
    with TestClient(
        create_app(service=service()), headers=SAME_ORIGIN_HEADERS
    ) as client:
        response = client.post(
            "/api/documents/upload", files={"file": ("guide.txt", b"A readable guide.")}
        )
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    assert "private" not in response.text and "indexed" not in response.text
    assert config.originals.exists() is stored
    assert "complete" not in events


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param([b""], id="empty"),
        pytest.param([b"stream: OK", b""], id="truncated"),
    ],
)
def test_upload_can_retry_after_scanner_disconnect(ingestion, monkeypatch, reply):
    events, config = ingestion
    connection = Mock(recv=Mock(side_effect=[*reply, b"stream: OK\0"]))
    monkeypatch.setattr(pipeline, "scan", document_ingest.scan)
    monkeypatch.setattr(
        document_ingest.socket,
        "create_connection",
        Mock(return_value=nullcontext(connection)),
    )

    files = {"file": ("guide.txt", b"A readable guide.")}
    with TestClient(
        create_app(service=service()), headers=SAME_ORIGIN_HEADERS
    ) as client:
        response = client.post("/api/documents/upload", files=files)
        assert response.status_code == 503, response.text
        error = response.json()["error"]
        assert error["code"] == "document_scanner_unavailable"
        assert error["retryable"] is True
        assert not config.originals.exists()
        assert events == []

        retry = client.post("/api/documents/upload", files=files)
        assert retry.status_code == 201, retry.text
        assert retry.json()["status"] == "indexed"


@pytest.mark.parametrize(
    "clock_readings,socket_error",
    [
        pytest.param((0, 60), None, id="send-deadline"),
        pytest.param((0, 1, 60), None, id="receive-deadline"),
        pytest.param((0, 1, 2), TimeoutError, id="socket-timeout"),
    ],
)
def test_upload_scan_timeout_is_retryable(
    ingestion, monkeypatch, clock_readings, socket_error
):
    events, config = ingestion
    connection = Mock(recv=Mock(return_value=b"stream: OK\0", side_effect=socket_error))
    monkeypatch.setattr(pipeline, "scan", document_ingest.scan)
    monkeypatch.setattr(
        document_ingest.socket,
        "create_connection",
        Mock(return_value=nullcontext(connection)),
    )
    monkeypatch.setattr(
        document_ingest,
        "time",
        SimpleNamespace(monotonic=Mock(side_effect=clock_readings)),
    )

    with TestClient(
        create_app(service=service()), headers=SAME_ORIGIN_HEADERS
    ) as client:
        response = client.post(
            "/api/documents/upload", files={"file": ("guide.txt", b"A readable guide.")}
        )

    assert response.status_code == 503, response.text
    error = response.json()["error"]
    assert error["code"] == "document_scanner_unavailable"
    assert error["retryable"] is True
    assert not config.originals.exists()
    assert events == []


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
    with TestClient(
        create_app(service=service()), headers=SAME_ORIGIN_HEADERS
    ) as client:
        response = client.post("/api/documents/upload", files={"file": (name, data)})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_document"
    assert events == []


@pytest.mark.parametrize(
    "filename,charset",
    [
        (b"guide\x00.txt", "utf-8"),
        (b"folder\x00/guide.txt", "utf-8"),
        (b"C:\\folder\x00\\guide.txt", "utf-8"),
        (b"guide+AAA-.txt", "utf-7"),
    ],
)
def test_upload_rejects_nul_in_original_filename(monkeypatch, filename, charset):
    async def spawn(*args, **kwargs):
        raise AssertionError("Upload attempted to spawn the worker")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    body = (
        b"--test\r\n"
        b'Content-Disposition: form-data; name="file"; filename="%s"\r\n'
        b"\r\nReadable text.\r\n"
        b"--test--\r\n"
    ) % filename
    with TestClient(
        create_app(service=service()), headers=SAME_ORIGIN_HEADERS
    ) as client:
        response = client.post(
            "/api/documents/upload",
            content=body,
            headers={
                "Content-Type": f"multipart/form-data; boundary=test; charset={charset}"
            },
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_document"


def test_upload_disabled_and_multipart_shape(ingestion):
    events, _ = ingestion
    with TestClient(
        create_app(service=service(False)), headers=SAME_ORIGIN_HEADERS
    ) as client:
        assert (
            client.post(
                "/api/documents/upload", files={"file": ("guide.txt", b"text")}
            ).status_code
            == 404
        )
    with TestClient(
        create_app(service=service()), headers=SAME_ORIGIN_HEADERS
    ) as client:
        requests: list[dict[str, Any]] = [
            {"json": {}},
            {"files": [("file", ("a.txt", b"text")), ("file", ("b.txt", b"text"))]},
            {"files": {"wrong": ("a.txt", b"text")}},
            {"files": {"file": ("a.txt", b"text")}, "data": {"extra": "field"}},
        ]
        for arguments in requests:
            assert client.post("/api/documents/upload", **arguments).status_code == 422
    assert events == []


def test_upload_rejects_missing_closing_boundary_before_ingestion(monkeypatch):
    ingest = AsyncMock(
        return_value=uploads.DocumentUploaded(
            document_id="a" * 64, pages=1, chunks=1, status="indexed"
        )
    )
    monkeypatch.setattr(uploads, "ingest_upload", ingest)
    body = (
        b"--test\r\n"
        b'Content-Disposition: form-data; name="file"; filename="guide.txt"\r\n'
        b"\r\nReadable text.\r\n"
        b"--test\r\n"
    )
    with TestClient(
        create_app(service=service()), headers=SAME_ORIGIN_HEADERS
    ) as client:
        response = client.post(
            "/api/documents/upload",
            content=body,
            headers={"Content-Type": "multipart/form-data; boundary=test"},
        )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_document"
    ingest.assert_not_called()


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
        TestClient(
            create_app(service=service()), headers=SAME_ORIGIN_HEADERS
        ) as client,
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
        base_url="http://testserver",
        headers=SAME_ORIGIN_HEADERS,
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
    with TestClient(
        create_app(service=service()), headers=SAME_ORIGIN_HEADERS
    ) as client:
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
        base_url="http://testserver",
        headers=SAME_ORIGIN_HEADERS,
    ) as client:
        response = await client.post(
            "/api/documents/upload",
            content=body(),
            headers={"Content-Type": "multipart/form-data; boundary=test"},
        )
    assert response.status_code == 408


async def test_disconnect_after_receipt_holds_upload_slot_until_worker_exit(
    monkeypatch,
):
    started, killed, allow_exit = asyncio.Event(), asyncio.Event(), asyncio.Event()
    paths: list[Path] = []

    class Process:
        pid = 123

        def __init__(self, first: bool) -> None:
            self.first = first
            self.returncode: int | None = None

        async def communicate(self, _input: bytes) -> tuple[bytes, bytes]:
            if self.first:
                started.set()
                await allow_exit.wait()
                self.returncode = -signal.SIGKILL
                return b"", b""
            self.returncode = 0
            result = uploads.DocumentUploaded(
                document_id="a" * 64, pages=1, chunks=1, status="indexed"
            )
            return result.model_dump_json().encode(), b""

    async def spawn(_exe, _flag, _module, path, *args, **kwargs):
        paths.append(Path(path))
        return Process(first=len(paths) == 1)

    def kill_group(pid: int, sig: int) -> None:
        assert pid == Process.pid and sig == signal.SIGKILL
        killed.set()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(uploads.os, "killpg", kill_group)
    app = create_app(service=service())
    url = "/api/documents/upload"
    scope: Scope = {
        "type": "http",
        "method": "POST",
        "path": url,
        "headers": [
            (b"host", b"testserver"),
            (b"origin", b"http://testserver"),
            (b"content-type", b"multipart/form-data; boundary=test"),
        ],
        "query_string": b"",
    }
    messages: asyncio.Queue[Message] = asyncio.Queue()
    messages.put_nowait(
        {
            "type": "http.request",
            "body": b'--test\r\nContent-Disposition: form-data; name="file"; filename="guide.txt"\r\n\r\n',
            "more_body": True,
        }
    )
    messages.put_nowait(
        {
            "type": "http.request",
            "body": b"Readable text.\r\n--test--\r\n",
            "more_body": False,
        }
    )

    async def send(_message: Message) -> None:
        pytest.fail("The disconnected upload sent a response")

    first = asyncio.create_task(app(scope, messages.get, send))
    try:
        await asyncio.wait_for(started.wait(), 2)
        messages.put_nowait({"type": "http.disconnect"})
        await asyncio.wait_for(killed.wait(), 2)
        assert paths[0].read_bytes() == b"Readable text."
        assert not first.done()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers=SAME_ORIGIN_HEADERS,
        ) as client:
            files = {"file": ("guide.txt", b"Next upload.")}
            busy = await client.post(url, files=files)
            assert busy.status_code == 429
            assert busy.json()["error"]["code"] == "concurrency_limit"
            assert len(paths) == 1

            allow_exit.set()
            await asyncio.wait_for(first, 2)
            assert not paths[0].exists()
            accepted = await asyncio.wait_for(client.post(url, files=files), 2)
            assert accepted.status_code == 201
            assert len(paths) == 2
    finally:
        allow_exit.set()
        if not first.done():
            first.cancel()
            await asyncio.gather(first, return_exceptions=True)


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


async def test_cancelled_upload_removes_worker_scratch_files(monkeypatch, tmp_path):
    ready = tmp_path / "ocr-ready"
    original = asyncio.create_subprocess_exec
    worker = """
import os
import sys
import tempfile
import time
from pathlib import Path

ready = Path(sys.argv[1])
os.environ.setdefault("TMPDIR", str(ready.parent))
with tempfile.TemporaryDirectory(prefix="lootern-ocr-") as directory:
    page = Path(directory) / "page.png"
    page.write_bytes(b"rendered page")
    marker = ready.with_suffix(".pending")
    marker.write_text(str(page))
    marker.rename(ready)
    time.sleep(60)
"""

    async def spawn(*args, **kwargs):
        return await original(sys.executable, "-c", worker, str(ready), **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(service=service())),
        base_url="http://testserver",
        headers=SAME_ORIGIN_HEADERS,
    ) as client:
        upload = asyncio.create_task(
            client.post(
                "/api/documents/upload", files={"file": ("guide.pdf", b"%PDF-")}
            )
        )

        async def wait_for_scratch() -> None:
            while not ready.exists():
                if upload.done():
                    pytest.fail(
                        "Upload ended before the worker created OCR scratch data."
                    )
                await asyncio.sleep(0.01)

        try:
            await asyncio.wait_for(wait_for_scratch(), timeout=5)
            page = Path(ready.read_text())
            assert page.is_file()
        finally:
            upload.cancel()
            with pytest.raises(asyncio.CancelledError):
                await upload

    assert not page.parent.exists()


def test_built_documents_route_and_upload_openapi(tmp_path):
    (tmp_path / "index.html").write_text('<html lang="en"><body>app</body></html>')
    with TestClient(create_app(service=service(), web_dist=tmp_path)) as client:
        assert client.get("/documents").status_code == 200
        assert client.get("/documents").content == client.get("/").content
    contract = create_app().openapi()["paths"]["/api/documents/upload"]["post"]
    assert contract["operationId"] == "uploadDocument"
    assert contract["responses"]["403"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ApiError"
    }
    assert (
        contract["requestBody"]["content"]["multipart/form-data"]["schema"][
            "properties"
        ]["file"]["format"]
        == "binary"
    )
