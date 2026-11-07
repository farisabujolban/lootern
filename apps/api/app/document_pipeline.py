"""Shared scanned ingestion for explicit CLI imports and HTTP uploads."""

from pathlib import Path

from .contracts import AppError
from .document_ingest import extract, scan, store_original, validate_file
from .document_store import DocumentStore, Encoder
from .documents import DocumentSettings, chunks


def import_document(
    path: Path,
    settings: DocumentSettings,
    *,
    allow_download: bool = True,
    title: str | None = None,
) -> tuple[str, int, int]:
    try:
        data, suffix = validate_file(path)
    except ValueError as error:
        raise AppError(
            "invalid_document",
            "Use a nonempty PDF, UTF-8 TXT, or Markdown file up to 25 MiB.",
            422,
            False,
        ) from error
    try:
        scan(data, settings.clam_host, settings.clam_port)
    except ValueError as error:
        raise AppError(
            "document_scan_rejected",
            "ClamAV did not report the file as clean. Do not retry this file until an operator checks it.",
            422,
            False,
        ) from error
    except OSError as error:
        raise AppError(
            "document_scanner_unavailable",
            "ClamAV is unavailable. Ask an operator to check the scanner, then retry.",
            503,
        ) from error
    try:
        identifier, _original = store_original(data, suffix, settings.originals)
    except (OSError, ValueError) as error:
        raise AppError(
            "document_storage_unavailable",
            "The original could not be stored. Ask an operator to check document storage permissions and space.",
            503,
        ) from error
    try:
        pages = extract(data, suffix)
    except Exception as error:
        raise AppError(
            "document_extraction_failed",
            "Text extraction failed. Use an unencrypted PDF with at most 300 pages, or UTF-8 text. Scanned PDFs require Tesseract.",
            422,
            False,
        ) from error
    try:
        encoder = Encoder(allow_download=allow_download, cache=settings.model_cache)
        passages = chunks(identifier, pages, encoder.token_count)
        vectors = encoder.encode([chunk.text for chunk in passages])
        title = " ".join((title or path.name).split())[:200]
        with DocumentStore(settings) as store:
            store.put(identifier, title, suffix, pages, passages, vectors)
    except Exception as error:
        raise AppError(
            "document_indexing_failed",
            "Indexing failed. Ask an operator to check the prewarmed model cache and Neo4j indexes, then retry. The scanned original may remain.",
            503,
        ) from error
    return identifier, len(pages), len(passages)
