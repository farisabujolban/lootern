"""Document uploads, evidence pages, and scanned originals."""

import asyncio
from html import escape
from typing import Annotated, Any

from fastapi import FastAPI, Query, Request
from fastapi import Path as PathParameter
from fastapi.responses import FileResponse, HTMLResponse

from .agent import ChatService
from .contracts import ApiError, AppError
from .document_store import DocumentStore
from .document_upload import DocumentUploaded, upload_document
from .documents import MAX_PAGES, DocumentSettings

DocumentId = Annotated[str, PathParameter(pattern=r"^[a-f0-9]{64}$")]
PageNumber = Annotated[int, PathParameter(ge=1, le=MAX_PAGES)]
Generation = Annotated[str | None, Query(pattern=r"^[a-f0-9]{64}$")]


def load_page(
    settings: DocumentSettings,
    identifier: str,
    page: int,
    generation: str | None = None,
) -> dict[str, Any]:
    try:
        with DocumentStore(settings) as store:
            record = store.page(identifier, page, generation)
    except Exception as error:
        raise AppError(
            "document_index_unavailable", "The document index is unavailable.", 503
        ) from error
    if record is None:
        raise AppError("document_not_found", "Document page was not found.", 404, False)
    return record


def register_document_routes(app: FastAPI) -> None:
    def settings() -> DocumentSettings:
        service = app.state.service
        if not isinstance(service, ChatService) or service.document_settings is None:
            raise AppError(
                "documents_disabled", "Document retrieval is disabled.", 404, False
            )
        return service.document_settings

    @app.post(
        "/api/documents/upload",
        operation_id="uploadDocument",
        status_code=201,
        response_model=DocumentUploaded,
        responses={
            status: {"model": ApiError}
            for status in (403, 404, 408, 413, 422, 429, 500, 503, 504)
        },
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "multipart/form-data": {
                        "schema": {
                            "type": "object",
                            "required": ["file"],
                            "additionalProperties": False,
                            "properties": {
                                "file": {"type": "string", "format": "binary"}
                            },
                        }
                    }
                },
            }
        },
    )
    async def upload(request: Request) -> DocumentUploaded:
        config = settings()
        scheme = request.url.scheme
        default_port = ":443" if scheme == "https" else ":80"
        authority = request.url.netloc.lower().removesuffix(default_port)
        if not authority or request.headers.getlist("origin") != [
            f"{scheme}://{authority}"
        ]:
            raise AppError(
                "document_upload_origin_forbidden",
                "Upload documents from this application's own origin.",
                403,
                False,
            )
        return await upload_document(request, config)

    @app.get("/api/documents/{identifier}/pages/{number}", include_in_schema=False)
    async def evidence_page(
        identifier: DocumentId, number: PageNumber, generation: Generation = None
    ) -> HTMLResponse:
        record = await asyncio.to_thread(
            load_page, settings(), identifier, number, generation
        )
        paragraphs = "".join(
            f"<p>{escape(line)}</p>" for line in record["text"].splitlines()
        )
        method = "OCR" if record["ocr"] else "Text extraction"
        return HTMLResponse(
            '<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{escape(record['title'])}: page {number}</title><main>"
            f"<h1>{escape(record['title'])}</h1><p>Page {number}. {method}.</p>"
            f"<p>Document SHA-256: <code>{identifier}</code></p>"
            f'<p><a href="/api/documents/{identifier}/original#page={number}">Open original document</a></p>'
            f"<h2>Extracted page text</h2>{paragraphs}</main></html>",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/documents/{identifier}/original", include_in_schema=False)
    async def original(identifier: DocumentId) -> FileResponse:
        config = settings()
        record = await asyncio.to_thread(load_page, config, identifier, 1)
        suffix = record["suffix"]
        if suffix not in {".pdf", ".txt", ".md"}:
            raise AppError("document_not_found", "Original was not found.", 404, False)
        path = config.originals / f"{identifier}{suffix}"
        if not path.is_file() or path.is_symlink():
            raise AppError("document_not_found", "Original was not found.", 404, False)
        return FileResponse(
            path,
            media_type="application/pdf" if suffix == ".pdf" else "text/plain",
            filename=f"{identifier}{suffix}",
            content_disposition_type="inline",
            headers={"Cache-Control": "no-store"},
        )
