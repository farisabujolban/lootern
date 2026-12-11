"""Shared validation, ClamAV scanning, original storage, and extraction."""

import hashlib
import io
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from pathlib import Path

from .documents import MAX_FILE_BYTES, MAX_PAGES, MAX_TEXT_CHARS, Page

WORKER_TESSERACT_ENV = "LOOTERN_WORKER_TESSERACT"


def validate_file(path: Path) -> tuple[bytes, str]:
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Import a regular file no larger than 25 MiB.")
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE_BYTES + 1)
    if not data or len(data) > MAX_FILE_BYTES:
        raise ValueError("Import a nonempty file no larger than 25 MiB.")
    suffix = path.suffix.lower()
    if suffix == ".pdf" and data.startswith(b"%PDF-"):
        return data, suffix
    if suffix in {".txt", ".md"}:
        text = data.decode("utf-8-sig")
        if any(ord(char) < 32 and char not in "\t\r\n\f" for char in text):
            raise ValueError("Text files must contain UTF-8 text without binary data.")
        return data, suffix
    raise ValueError("Supported formats are PDF, UTF-8 TXT, and Markdown.")


def scan(data: bytes, host: str, port: int) -> None:
    """Fail closed on detection, errors, limits, and incomplete clamd replies."""
    expires = time.monotonic() + 60
    with socket.create_connection((host, port), timeout=10) as connection:
        connection.settimeout(10)
        connection.sendall(b"zINSTREAM\0")
        for offset in range(0, len(data), 65536):
            if time.monotonic() >= expires:
                raise TimeoutError("ClamAV scan timed out.")
            block = data[offset : offset + 65536]
            connection.sendall(struct.pack("!I", len(block)) + block)
        connection.sendall(struct.pack("!I", 0))
        response = bytearray()
        while b"\0" not in response and len(response) < 4096:
            if time.monotonic() >= expires:
                raise TimeoutError("ClamAV scan timed out.")
            part = connection.recv(1024)
            if not part:
                break
            response.extend(part)
    verdict, terminator, trailing = response.partition(b"\0")
    if not terminator or trailing:
        raise OSError("ClamAV returned an incomplete or malformed reply.")
    if verdict == b"stream: OK":
        return
    if verdict == b"INSTREAM size limit exceeded. ERROR" or (
        verdict.startswith(b"stream: ")
        and verdict.removeprefix(b"stream: ").endswith((b" FOUND", b" ERROR"))
    ):
        raise ValueError("ClamAV did not report the file as clean.")
    raise OSError("ClamAV returned an unrecognized verdict.")


def store_original(data: bytes, suffix: str, root: Path) -> tuple[str, Path]:
    document_id = hashlib.sha256(data).hexdigest()
    root.mkdir(parents=True, exist_ok=True, mode=0o755)
    destination = root / f"{document_id}{suffix}"
    # Write to a new file and publish atomically without replacing an original.
    stream = tempfile.NamedTemporaryFile(dir=root, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        # Both the nonroot app and operator CLI can read scanned originals.
        temporary.chmod(0o644)
        try:
            destination.hardlink_to(temporary)
        except FileExistsError:
            if destination.read_bytes() != data:
                raise ValueError(
                    "Stored original does not match its content hash."
                ) from None
    finally:
        temporary.unlink(missing_ok=True)
    return document_id, destination


def ocr_pdf_page(data: bytes, index: int) -> str:
    import pypdfium2 as pdfium
    from PIL import Image

    executable = os.environ.get(WORKER_TESSERACT_ENV)
    if executable is None:
        executable = shutil.which("tesseract")
    if not executable:
        raise ValueError("Install Tesseract for scanned PDF pages.")
    with pdfium.PdfDocument(data) as pdf:
        page = pdf[index]
        try:
            width, height = page.get_size()
            scale = min(2, 3000 / max(width, height))
            bitmap = page.render(scale=scale)
            try:
                with tempfile.TemporaryDirectory(prefix="lootern-ocr-") as directory:
                    target = Path(directory) / "page.png"
                    image: Image.Image = bitmap.to_pil()
                    image.save(target)
                    image.close()
                    result = subprocess.run(  # noqa: S603
                        [executable, str(target), "stdout", "-l", "eng"],
                        capture_output=True,
                        check=True,
                        timeout=60,
                    )
                    return result.stdout.decode("utf-8").strip()
            finally:
                bitmap.close()
        finally:
            page.close()


def extract(data: bytes, suffix: str) -> list[Page]:
    if suffix != ".pdf":
        text = data.decode("utf-8-sig")
        if text.count("\f") >= MAX_PAGES:
            raise ValueError("Document exceeds page or extracted-text limits.")
        pages = [Page(i, value) for i, value in enumerate(text.split("\f"), 1)]
    else:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted or len(reader.pages) > MAX_PAGES:
            raise ValueError("PDF must be unencrypted and have at most 300 pages.")
        pages = []
        size = 0
        for index, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            ocr_text = ocr_pdf_page(data, index) if len(text.strip()) < 30 else ""
            text = ocr_text or text
            size += len(text)
            if size > MAX_TEXT_CHARS:
                raise ValueError("Extracted text exceeds 2 million characters.")
            pages.append(Page(index + 1, text, bool(ocr_text)))
    if len(pages) > MAX_PAGES or sum(len(page.text) for page in pages) > MAX_TEXT_CHARS:
        raise ValueError("Document exceeds page or extracted-text limits.")
    if not any(page.text.strip() for page in pages):
        raise ValueError("Document contains no extractable text.")
    return pages
