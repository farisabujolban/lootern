import hashlib
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from unittest.mock import Mock

import pytest
from app import document_pipeline as importer
from app.agent import ChatService
from app.contracts import AppError
from app.document_answer import (
    GroundedAnswer,
    publish,
)
from app.document_ingest import extract, scan, store_original, validate_file
from app.documents import (
    MAX_PAGES,
    DocumentSettings,
    Page,
    Passage,
    chunks,
    evidence_text,
    select_context,
)
from app.factory import create_app
from app.settings import Settings
from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field, SecretStr

DOCUMENT_ID = "a" * 64
GENERATION = "b" * 64
READER = SecretStr("test-reader")
SOURCE_ID = hashlib.sha256(b"one").hexdigest()


def passage(key="one", text="Hades supports a single player.", page=2, start=0):
    return Passage(
        hashlib.sha256(key.encode()).hexdigest(),
        DOCUMENT_ID,
        "Guide.pdf",
        page,
        start,
        start + len(text),
        text,
        GENERATION,
    )


class DocumentModel(BaseChatModel):
    replies: list[str]
    inputs: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "document-test"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.inputs.append(messages)
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content=self.replies.pop(0)))]
        )


def grounded(source=SOURCE_ID, quote="Hades supports a single player."):
    return {
        "claims": [
            {
                "text": "Hades has single-player support.",
                "citations": [{"source": source, "quote": quote}],
            }
        ]
    }


def test_validates_formats_and_content_before_scan(tmp_path):
    path = tmp_path / "guide.txt"
    path.write_text("A valid UTF-8 guide.", encoding="utf-8")
    assert validate_file(path) == (path.read_bytes(), ".txt")
    for name, data in (
        ("bad.exe", b"text"),
        ("fake.pdf", b"not a PDF"),
        ("binary.txt", b"a\x00b"),
        ("empty.md", b""),
        ("invalid.txt", b"\xff"),
    ):
        target = tmp_path / name
        target.write_bytes(data)
        with pytest.raises(ValueError):
            validate_file(target)


def test_limits_input_before_reading(monkeypatch, tmp_path):
    monkeypatch.setattr("app.document_ingest.MAX_FILE_BYTES", 5)
    path = tmp_path / "large.txt"
    path.write_bytes(b"x" * 6)
    with pytest.raises(ValueError, match="25 MiB"):
        validate_file(path)


@pytest.mark.parametrize(
    "reply,error",
    [
        (b"stream: malware FOUND\0", ValueError),
        (b"stream: error ERROR\0", ValueError),
        (b"INSTREAM size limit exceeded. ERROR\0", ValueError),
        (b"stream: OK", OSError),
        (b"stream: malware FOUND", OSError),
        (b"", OSError),
        (b"stream: OK\0extra", OSError),
        (b"unexpected reply\0", OSError),
    ],
)
def test_clamav_distinguishes_rejections_from_unusable_replies(
    monkeypatch, reply, error
):
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def settimeout(self, value):
            pass

        def sendall(self, data):
            pass

        def recv(self, size):
            nonlocal reply
            result, reply = reply, b""
            return result

    monkeypatch.setattr(
        "app.document_ingest.socket.create_connection",
        lambda *args, **kwargs: Connection(),
    )
    with pytest.raises(error, match="ClamAV"):
        scan(b"test", "127.0.0.1", 3310)


def test_originals_are_content_addressed_and_never_replaced(tmp_path):
    data = b"The original document."
    identifier, path = store_original(data, ".txt", tmp_path)
    assert identifier == hashlib.sha256(data).hexdigest()
    assert store_original(data, ".txt", tmp_path) == (identifier, path)
    assert path.read_bytes() == data
    assert path.stat().st_mode & 0o444 == 0o444
    path.write_bytes(b"modified")
    with pytest.raises(ValueError, match="hash"):
        store_original(data, ".txt", tmp_path)
    assert path.read_bytes() == b"modified"
    assert list(tmp_path.iterdir()) == [path]


def test_original_removes_temporary_file_after_partial_write(monkeypatch, tmp_path):
    def open_failing_file(**kwargs):
        stream = NamedTemporaryFile(**kwargs)
        write = stream.write

        def fail_write(data):
            write(data[:1])
            raise OSError("write failed")

        monkeypatch.setattr(stream, "write", fail_write)
        return stream

    monkeypatch.setattr(
        "app.document_ingest.tempfile.NamedTemporaryFile", open_failing_file
    )
    with pytest.raises(OSError, match="write failed"):
        store_original(b"The original document.", ".txt", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_original_removes_temporary_file_after_chmod_failure(monkeypatch, tmp_path):
    def fail_chmod(path, mode):
        raise PermissionError("chmod failed")

    monkeypatch.setattr(Path, "chmod", fail_chmod)
    with pytest.raises(PermissionError, match="chmod failed"):
        store_original(b"The original document.", ".txt", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_text_pages_preserve_form_feed_numbers_and_offsets():
    pages = extract(b"\xef\xbb\xbfPage one.\f\fPage three.\n", ".txt")
    assert [page.number for page in pages] == [1, 2, 3]
    result = chunks(DOCUMENT_ID, pages, len)
    assert [chunk.page for chunk in result] == [1, 3]
    assert result[1].text == pages[2].text[result[1].start : result[1].end]


def test_short_pdf_page_keeps_native_text_when_ocr_is_empty(monkeypatch):
    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(612, 792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    contents = DecodedStreamObject()
    contents.set_data(b"BT /F1 14 Tf 30 700 Td (Patch ID HDS-3186) Tj ET")
    page.replace_contents(contents)
    pdf = BytesIO()
    writer.write(pdf)
    data = pdf.getvalue()
    ocr = Mock(return_value="")
    monkeypatch.setattr("app.document_ingest.ocr_pdf_page", ocr)

    assert extract(data, ".pdf") == [Page(1, "Patch ID HDS-3186")]
    ocr.assert_called_once_with(data, 0)


@pytest.mark.parametrize("suffix", [".txt", ".md"])
def test_text_rejects_over_page_limit_before_building_pages(monkeypatch, suffix):
    def unexpected_page(*args):
        pytest.fail("Page constructed before checking the text page limit")

    monkeypatch.setattr("app.document_ingest.Page", unexpected_page)
    with pytest.raises(
        ValueError, match="Document exceeds page or extracted-text limits"
    ):
        extract(b"First page." + b"\f" * MAX_PAGES, suffix)


@pytest.mark.parametrize("suffix", [".txt", ".md"])
def test_text_accepts_exact_page_limit(suffix):
    pages = extract(b"First page." + b"\f" * (MAX_PAGES - 1), suffix)
    assert len(pages) == MAX_PAGES
    assert pages[-1] == Page(MAX_PAGES, "")


def test_chunking_preserves_all_page_text_and_token_budget():
    text = "Some text with punctuation. " * 200
    pages = [Page(1, text), Page(2, "Second physical page.", True)]
    result = chunks(DOCUMENT_ID, pages, len)
    assert len({chunk.id for chunk in result}) == len(result)
    for number in (1, 2):
        page_chunks = [chunk for chunk in result if chunk.page == number]
        assert page_chunks[0].start == 0
        assert page_chunks[-1].end == len(pages[number - 1].text)
        for left, right in zip(page_chunks, page_chunks[1:], strict=False):
            assert right.start <= left.end
    for chunk in result:
        assert chunk.text == pages[chunk.page - 1].text[chunk.start : chunk.end]
        assert len(chunk.text) <= 240
    assert result[-1].ocr is True
    assert result == chunks(DOCUMENT_ID, pages, len)


def test_context_removes_exact_and_overlapping_passages_and_counts_headers():
    first = passage(text="x" * 200)
    duplicate = passage("duplicate", "X" * 200, page=7)
    overlap = passage("overlap", "y" * 200, start=50)
    distinct = passage("distinct", "Other useful evidence.", page=4)
    result = select_context([first, duplicate, overlap, distinct], 1000)
    assert result == [first, distinct]
    assert select_context([first], len(first.text)) == []
    assert sum(len(evidence_text(p, f"S{i}")) for i, p in enumerate(result, 1)) <= 1000


@pytest.mark.parametrize(
    ("source", "quote"),
    [
        ("b" * 64, "Hades supports a single player."),
        (hashlib.sha256(b"one").hexdigest(), "An invented quotation."),
        (hashlib.sha256(b"one").hexdigest(), " " * 20),
    ],
)
def test_rejects_unknown_sources_and_fabricated_quotes(source, quote):
    with pytest.raises(AppError, match="verified"):
        publish(GroundedAnswer.model_validate(grounded(source, quote)), [passage()])


def test_citation_links_are_generated_from_evidence_and_include_quotes():
    result = GroundedAnswer.model_validate(grounded())
    result.claims[0].text = "Hades [download](https://evil.example) <script>"
    answer = publish(result, [passage()])
    assert f"/api/documents/{DOCUMENT_ID}/pages/2?generation={GENERATION}" in answer
    assert "Hades supports a single player." in answer
    assert "[download](https" not in answer
    assert "<script>" not in answer


def test_model_links_cannot_become_gfm_source_links():
    from app.document_answer import markdown_text

    text = "See https://evil.example, www.evil.example or person@evil.example"
    assert markdown_text(text) == (
        "See `https://evil.example,` `www.evil.example` or `person@evil.example`"
    )


def test_scan_failure_prevents_storage_and_extraction(monkeypatch, tmp_path):
    path = tmp_path / "guide.txt"
    path.write_text("Some guide content.")
    events = []

    def fail_scan(*args):
        events.append("scan")
        raise ValueError("scan failed")

    monkeypatch.setattr(importer, "scan", fail_scan)
    monkeypatch.setattr(
        importer, "store_original", lambda *args: events.append("store")
    )
    with pytest.raises(AppError) as caught:
        importer.import_document(
            path,
            DocumentSettings.model_construct(originals=tmp_path / "originals"),
        )
    assert caught.value.code == "document_scan_rejected"
    assert events == ["scan"]


def test_source_routes_reject_traversal_and_missing_originals(monkeypatch, tmp_path):
    service = ChatService(
        Settings(reader_password=READER, document_rag=True),
        model=DocumentModel(replies=[]),
    )
    assert service.document_settings is not None
    service.document_settings = DocumentSettings.model_construct(originals=tmp_path)
    monkeypatch.setattr(
        "app.document_routes.load_page",
        lambda *args: {
            "document_id": DOCUMENT_ID,
            "title": "Guide<script>bad</script>",
            "suffix": ".txt",
            "page": 1,
            "text": "Some source text.",
            "ocr": False,
        },
    )
    with TestClient(create_app(service=service)) as client:
        assert client.get("/api/documents/not-a-hash/original").status_code == 422
        assert client.get(f"/api/documents/{DOCUMENT_ID}/pages/0").status_code == 422
        assert client.get(f"/api/documents/{DOCUMENT_ID}/original").status_code == 404
        path = tmp_path / f"{DOCUMENT_ID}.txt"
        path.write_text("Some source text.")
        assert (
            client.get(f"/api/documents/{DOCUMENT_ID}/original").text
            == path.read_text()
        )
        page = client.get(f"/api/documents/{DOCUMENT_ID}/pages/1")
        assert path.read_text() in page.text
        assert f"/api/documents/{DOCUMENT_ID}/original#page=1" in page.text
        assert "<script>" not in page.text
        assert "&lt;script&gt;" in page.text
