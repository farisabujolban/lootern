"""Bounded multipart uploads with a killable ingestion worker."""

import asyncio
import json
import os
import shutil
import signal
import sys
import tempfile
from pathlib import Path
from typing import Literal, TypeVar

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field
from python_multipart.multipart import parse_options_header
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .contracts import AppError
from .document_ingest import WORKER_TESSERACT_ENV
from .documents import MAX_FILE_BYTES, DocumentSettings
from .settings import ROOT

UPLOAD_BODY_BYTES = MAX_FILE_BYTES + 64 * 1024
UPLOAD_RECEIVE_SECONDS = 60
UPLOAD_PROCESS_SECONDS = 180
T = TypeVar("T")


class UploadParser(MultiPartParser):
    _saw_closing_boundary = False

    def on_headers_finished(self) -> None:
        # python-multipart can strip Windows paths while parsing Content-Disposition.
        disposition = self._current_part.content_disposition
        if disposition is not None and b"\x00" in disposition:
            raise AppError(
                "invalid_document",
                "The multipart Content-Disposition header contains a NUL byte.",
                422,
                False,
            )
        super().on_headers_finished()

    def on_end(self) -> None:
        self._saw_closing_boundary = True

    async def parse(self) -> FormData:
        try:
            form = await super().parse()
            if not self._saw_closing_boundary:
                raise MultiPartException("Missing closing multipart boundary.")
            return form
        except BaseException:
            # Close spool files on failures Starlette does not handle.
            for file in self._files_to_close_on_error:
                file.close()
            raise


class DocumentUploaded(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    document_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    pages: int = Field(ge=1, le=300)
    chunks: int = Field(ge=1, le=10000)
    status: Literal["indexed"]


async def start_worker(
    path: Path, title: str, settings: DocumentSettings
) -> tuple[asyncio.subprocess.Process, asyncio.Task[tuple[bytes, bytes]]]:
    config = settings.model_dump(mode="json")
    if settings.chroma_password is not None:
        # The worker receives the credential over its private stdin pipe.
        config["chroma_password"] = settings.chroma_password.get_secret_value()
    # Resolve OCR from the API's configured PATH, ignoring relative and empty entries.
    search_path = os.pathsep.join(
        directory for directory in os.get_exec_path() if Path(directory).is_absolute()
    )
    tesseract = shutil.which("tesseract", path=search_path)
    # The worker has document settings only, never provider or PostgreSQL secrets.
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.document_worker",
        str(path),
        title,
        env={
            "PATH": os.defpath,
            # Keep worker scratch files in the upload directory the API cleans up.
            "TMPDIR": str(path.parent),
            WORKER_TESSERACT_ENV: tesseract or "",
            "PYTHONPATH": str(ROOT / "apps/api"),
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "TOKENIZERS_PARALLELISM": "false",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
        },
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        start_new_session=True,
    )
    work = asyncio.create_task(process.communicate(json.dumps(config).encode()))
    return process, work


async def wait_for_teardown(task: asyncio.Future[T]) -> None:
    while not task.done():
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError:
            continue


async def ingest_upload(
    path: Path, title: str, settings: DocumentSettings
) -> DocumentUploaded:
    # A disconnect can arrive while asyncio is still opening the worker pipes.
    # Keep startup alive so teardown can signal the new process group.
    startup = asyncio.create_task(start_worker(path, title, settings))
    try:
        process, work = await asyncio.shield(startup)
        try:
            output, _ = await asyncio.wait_for(
                asyncio.shield(work), UPLOAD_PROCESS_SECONDS
            )
            if process.returncode != 0:
                raise ValueError("Upload worker failed")
            result = json.loads(output)
            if "code" in result:
                raise AppError(
                    result["code"],
                    result["message"],
                    result["status"],
                    result["retryable"],
                )
            return DocumentUploaded.model_validate(result)
        except asyncio.TimeoutError as error:
            raise AppError(
                "document_processing_timeout",
                "Processing exceeded 180 seconds. Try a smaller document. The scanned original may remain; check retrieval before retrying.",
                504,
            ) from error
        except (ValueError, OSError) as error:
            raise AppError(
                "document_processing_failed",
                "Processing stopped before confirmation. Ask an operator to check memory, model cache, and document services. Check retrieval before retrying.",
                503,
            ) from error
    finally:
        # Kill OCR descendants too. Hold upload admission and the temporary file
        # until the child is reaped, even under repeated cancellation.
        await wait_for_teardown(startup)
        if not startup.cancelled() and startup.exception() is None:
            process, work = startup.result()
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await wait_for_teardown(work)
            if not work.cancelled():
                work.exception()


async def upload_document(
    request: Request, settings: DocumentSettings
) -> DocumentUploaded:
    content_type, _ = parse_options_header(request.headers.get("content-type", ""))
    if content_type != b"multipart/form-data":
        raise AppError(
            "invalid_document",
            "Send one multipart file in the 'file' field.",
            422,
            False,
        )
    try:
        parser = UploadParser(
            request.headers,
            request.stream(),
            max_files=1,
            max_fields=0,
            max_part_size=MAX_FILE_BYTES,
        )
        form = await parser.parse()
        try:
            file = form.get("file")
            if len(form.multi_items()) != 1 or not isinstance(file, UploadFile):
                raise AppError(
                    "invalid_document",
                    "Send exactly one file in the multipart 'file' field.",
                    422,
                    False,
                )
            filename = file.filename or ""
            if "\x00" in filename:
                raise AppError(
                    "invalid_document",
                    "The filename contains a NUL character.",
                    422,
                    False,
                )
            title = filename.replace("\\", "/").rsplit("/", 1)[-1]
            suffix = Path(title).suffix.lower()
            if suffix not in {".pdf", ".txt", ".md"}:
                raise AppError(
                    "invalid_document",
                    "Supported formats are PDF, UTF-8 TXT, and Markdown.",
                    422,
                    False,
                )
            if not file.size or file.size > MAX_FILE_BYTES:
                raise AppError(
                    "invalid_document",
                    "Choose a nonempty file no larger than 25 MiB.",
                    422,
                    False,
                )
            with tempfile.TemporaryDirectory(prefix="lootern-upload-") as directory:
                path = Path(directory) / f"upload{suffix}"
                with path.open("wb") as stream:
                    while block := await file.read(65536):
                        stream.write(block)
                return await ingest_upload(
                    path, " ".join(title.split())[:200], settings
                )
        finally:
            await form.close()
    except MultiPartException as error:
        raise AppError(
            "invalid_document",
            "Send one multipart file with no extra fields, up to 25 MiB.",
            422,
            False,
        ) from error
