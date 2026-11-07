"""Document settings and deterministic chunking, fusion, and context selection."""

import hashlib
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from .settings import ROOT

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
INDEX_VERSION = f"page-chunks-v1:{MODEL}:{REVISION}"
DIMENSIONS = 384
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_PAGES = 300
MAX_TEXT_CHARS = 2_000_000
MAX_CHUNKS = 10000


class DocumentSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env",
        extra="ignore",
        case_sensitive=True,
        populate_by_name=True,
        hide_input_in_errors=True,
        frozen=True,
    )
    uri: str = Field(default="bolt://127.0.0.1:7687", validation_alias="NEO4J_URI")
    database: str = Field(default="neo4j", validation_alias="NEO4J_DATABASE")
    user: str = Field(default="neo4j", validation_alias="NEO4J_USER")
    password: SecretStr = Field(
        default=SecretStr(""), validation_alias="NEO4J_PASSWORD", repr=False
    )
    originals: Path = Field(
        default=ROOT / "data/documents", validation_alias="DOCUMENT_ORIGINALS"
    )
    model_cache: Path = Field(
        default=ROOT / ".tools/document-model/hub",
        validation_alias="DOCUMENT_MODEL_CACHE",
    )
    clam_host: str = Field(default="127.0.0.1", validation_alias="CLAMAV_HOST")
    clam_port: int = Field(default=3310, ge=1, le=65535, validation_alias="CLAMAV_PORT")
    context_chars: int = Field(
        default=16000, ge=2000, le=16000, validation_alias="DOCUMENT_CONTEXT_CHARS"
    )
    search_limit: int = Field(
        default=20, ge=1, le=50, validation_alias="DOCUMENT_SEARCH_LIMIT"
    )


@dataclass(frozen=True)
class Page:
    number: int
    text: str
    ocr: bool = False


@dataclass(frozen=True)
class Chunk:
    id: str
    document_id: str
    page: int
    start: int
    end: int
    text: str
    ocr: bool


@dataclass(frozen=True)
class Passage:
    id: str
    document_id: str
    title: str
    page: int
    start: int
    end: int
    text: str
    score: float = 0


def terms(text: str) -> list[str]:
    return [word for word in re.findall(r"\w+", text.casefold()) if len(word) <= 100]


def chunks(
    document_id: str,
    pages: Sequence[Page],
    token_count: Callable[[str], int],
) -> list[Chunk]:
    """Keep exact page offsets and fit the encoder's 256-token input window."""
    result: list[Chunk] = []
    for page in pages:
        start = 0
        while start < len(page.text):
            end = min(start + 1200, len(page.text))
            while token_count(page.text[start:end]) > 240:
                end = start + (end - start) // 2
            if not page.text[start:end].strip():
                start = end
                continue
            identity = f"{document_id}:{page.number}:{start}:{end}:{INDEX_VERSION}"
            result.append(
                Chunk(
                    hashlib.sha256(identity.encode()).hexdigest(),
                    document_id,
                    page.number,
                    start,
                    end,
                    page.text[start:end],
                    page.ocr,
                )
            )
            if len(result) > MAX_CHUNKS:
                raise ValueError("Document exceeds the chunk limit.")
            if end == len(page.text):
                break
            start = max(start + 1, end - min(150, (end - start) // 5))
    return result


def fuse(*rankings: Sequence[Passage], k: int = 60) -> list[Passage]:
    scores: dict[str, float] = {}
    passages: dict[str, Passage] = {}
    for ranking in rankings:
        seen: set[str] = set()
        for rank, passage in enumerate(ranking, 1):
            if passage.id in seen:
                continue
            seen.add(passage.id)
            passages[passage.id] = passage
            scores[passage.id] = scores.get(passage.id, 0) + 1 / (k + rank)
    return [
        passages[key] for key in sorted(scores, key=lambda key: (-scores[key], key))
    ]


def evidence_text(passage: Passage, label: str) -> str:
    # Titles are metadata, never interpolated into model instructions.
    return json.dumps(
        {
            "source_id": label,
            "document_id": passage.document_id,
            "title": passage.title,
            "page": passage.page,
            "start": passage.start,
            "end": passage.end,
            "text": passage.text,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def select_context(ranked: Sequence[Passage], budget: int) -> list[Passage]:
    selected: list[Passage] = []
    fingerprints: set[str] = set()
    used = 0
    for passage in ranked:
        fingerprint = " ".join(passage.text.casefold().split())
        if fingerprint in fingerprints or any(
            passage.document_id == other.document_id
            and passage.page == other.page
            and max(0, min(passage.end, other.end) - max(passage.start, other.start))
            >= 0.5 * min(passage.end - passage.start, other.end - other.start)
            for other in selected
        ):
            continue
        cost = len(evidence_text(passage, passage.id))
        if used + cost > budget:
            continue
        selected.append(passage)
        fingerprints.add(fingerprint)
        used += cost
        if len(selected) == 8:
            break
    return selected
