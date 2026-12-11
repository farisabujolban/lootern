"""Chroma cosine search and versioned publication of complete documents."""

import hashlib
import json
import math
import threading
from base64 import b64encode
from dataclasses import asdict
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any

from langchain_core.embeddings import Embeddings

from .documents import (
    DIMENSIONS,
    INDEX_VERSION,
    MODEL,
    REVISION,
    Chunk,
    DocumentSettings,
    Page,
    Passage,
)
from .settings import ROOT

if TYPE_CHECKING:
    from chromadb import Collection

CHUNK_COLLECTION = "lootern-document-chunks"
RECORD_COLLECTION = "lootern-document-records"
WRITE_BATCH_SIZE = 64

_encoder_lock = threading.Lock()
_encoder: Any = None


def _schema_has_embedding_function(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    # Chroma's default sparse index uses the encoder-free "unknown" marker.
    embedding = value.get("embedding_function")
    return embedding not in (None, {"type": "legacy"}, {"type": "unknown"}) or any(
        _schema_has_embedding_function(child) for child in value.values()
    )


def _validate_embedding_functions(collection: "Collection") -> None:
    # Both SDK properties, configuration and schema, can load models. Chroma
    # 1.5.9 only exposes the raw schema through the collection model.
    embedding = collection.configuration_json.get("embedding_function")
    if embedding not in (None, {"type": "legacy"}) or _schema_has_embedding_function(
        collection._model.serialized_schema
    ):
        raise ValueError(
            "Document collection has a server-supplied embedding function."
        )


def _validate_chunks(collection: "Collection") -> None:
    _validate_embedding_functions(collection)
    configuration = collection.configuration_json
    hnsw = configuration.get("hnsw")
    if (
        (collection.metadata or {}).get("index_version") != INDEX_VERSION
        or not isinstance(hnsw, dict)
        or hnsw.get("space") != "cosine"
        or configuration.get("spann") is not None
    ):
        raise ValueError("Document collection has an incompatible model or metric.")


class Encoder(Embeddings):
    def __init__(
        self,
        *,
        allow_download: bool = False,
        cache: Path = ROOT / ".tools/document-model/hub",
    ) -> None:
        global _encoder
        with _encoder_lock:
            if _encoder is None:
                from sentence_transformers import SentenceTransformer

                _encoder = SentenceTransformer(
                    MODEL,
                    revision=REVISION,
                    device="cpu",
                    trust_remote_code=False,
                    local_files_only=not allow_download,
                    cache_folder=str(cache),
                    model_kwargs={"use_safetensors": True},
                )
            self.model = _encoder

    def token_count(self, text: str) -> int:
        with _encoder_lock:
            return len(self.model.tokenizer.encode(text, add_special_tokens=True))

    def encode(self, texts: list[str]) -> list[list[float]]:
        with _encoder_lock:
            result: list[list[float]] = self.model.encode(
                texts,
                normalize_embeddings=True,
                show_progress_bar=False,
                batch_size=16,
            ).tolist()
        if len(result) != len(texts) or any(
            len(vector) != DIMENSIONS
            or any(not math.isfinite(value) for value in vector)
            or sum(value * value for value in vector) == 0
            for vector in result
        ):
            raise ValueError("Encoder returned invalid vectors.")
        return result

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.encode(texts)

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


class DocumentStore:
    def __init__(self, settings: DocumentSettings) -> None:
        from chromadb import HttpClient

        from .chroma_client import ChromaHTTPSettings

        headers = None
        if settings.chroma_password is not None:
            password = settings.chroma_password.get_secret_value()
            credentials = b64encode(f"lootern:{password}".encode()).decode("ascii")
            headers = {"Authorization": f"Basic {credentials}"}
        self.client = HttpClient(
            host=settings.chroma_host,
            port=settings.chroma_port,
            headers=headers,
            settings=ChromaHTTPSettings(anonymized_telemetry=False),
        )

    def __enter__(self) -> "DocumentStore":
        return self

    def __exit__(
        self,
        _kind: type[BaseException] | None,
        _error: BaseException | None,
        _trace: TracebackType | None,
    ) -> None:
        self.client.close()

    def setup(self) -> None:
        collection = self.client.get_or_create_collection(
            CHUNK_COLLECTION,
            embedding_function=None,
            metadata={"index_version": INDEX_VERSION},
            configuration={"hnsw": {"space": "cosine"}},
        )
        _validate_chunks(collection)
        # Pages and publication records are keyed lookups and have no text encoder.
        records = self.client.get_or_create_collection(
            RECORD_COLLECTION, embedding_function=None
        )
        _validate_embedding_functions(records)

    def _chunks(self) -> "Collection":
        collection = self.client.get_collection(
            CHUNK_COLLECTION, embedding_function=None
        )
        _validate_chunks(collection)
        return collection

    def put(
        self,
        document_id: str,
        title: str,
        suffix: str,
        pages: list[Page],
        chunks: list[Chunk],
        encoder: Encoder,
    ) -> None:
        vectors = self._chunks()
        records = self.client.get_collection(RECORD_COLLECTION, embedding_function=None)
        _validate_embedding_functions(records)
        # Equal imports share storage IDs, even if both start before publication.
        # Hash all indexed content so concurrent writes to the same IDs agree.
        payload = [
            INDEX_VERSION,
            document_id,
            title,
            suffix,
            [asdict(page) for page in pages],
            [asdict(chunk) for chunk in chunks],
        ]
        generation = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False).encode()
        ).hexdigest()
        current = records.get(ids=[document_id], include=["metadatas"])["metadatas"]
        if current and current[0]["generation"] == generation:
            return

        batch_size = min(WRITE_BATCH_SIZE, self.client.get_max_batch_size())
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            texts = [chunk.text for chunk in batch]
            vectors.upsert(
                documents=texts,
                embeddings=encoder.embed_documents(texts),
                metadatas=[
                    {
                        "source_id": chunk.id,
                        "document_id": document_id,
                        "title": title,
                        "page": chunk.page,
                        "start": chunk.start,
                        "end": chunk.end,
                        "ocr": chunk.ocr,
                        "generation": generation,
                    }
                    for chunk in batch
                ],
                ids=[f"{generation}:{chunk.id}" for chunk in batch],
            )
        for start in range(0, len(pages), batch_size):
            page_batch = pages[start : start + batch_size]
            records.upsert(
                ids=[f"{generation}:{page.number}" for page in page_batch],
                documents=[page.text for page in page_batch],
                metadatas=[{"ocr": page.ocr} for page in page_batch],
                embeddings=[[1.0] for _ in page_batch],
            )
        # Publish the active pointer and the citation's permanent manifest together.
        manifest = {
            "kind": "manifest",
            "generation": generation,
            "title": title,
            "suffix": suffix,
        }
        ids = [document_id, f"{document_id}:{generation}"]
        metadatas = [manifest, {**manifest, "kind": "version"}]
        if current:
            # Older indexes have only an active manifest. Preserve it before
            # replacing the pointer so their pages can still be cited.
            ids.append(f"{document_id}:{current[0]['generation']}")
            metadatas.append({**current[0], "kind": "version"})
        records.upsert(
            ids=ids,
            embeddings=[[1.0] for _ in ids],
            metadatas=metadatas,
        )

    def search(self, vector: list[float], limit: int) -> list[Passage]:
        vectors = self._chunks()
        records = self.client.get_collection(RECORD_COLLECTION, embedding_function=None)
        manifests = records.get(where={"kind": "manifest"}, include=["metadatas"])
        generations = [record["generation"] for record in manifests["metadatas"] or []]
        if not generations:
            return []
        matches = vectors.query(
            query_embeddings=[vector],
            n_results=limit,
            where={"generation": {"$in": generations}},
            include=["documents", "metadatas", "distances"],
        )
        passages = [
            Passage(
                id=metadata["source_id"],
                document_id=metadata["document_id"],
                title=metadata["title"],
                page=metadata["page"],
                start=metadata["start"],
                end=metadata["end"],
                text=text,
                generation=metadata["generation"],
                score=1.0 - distance,
                ocr=metadata["ocr"],
            )
            for text, metadata, distance in zip(
                matches["documents"][0],
                matches["metadatas"][0],
                matches["distances"][0],
                strict=True,
            )
            if text is not None
        ]
        return sorted(passages, key=lambda passage: (-passage.score, passage.id))

    def page(
        self, document_id: str, number: int, generation: str | None = None
    ) -> dict[str, Any] | None:
        records = self.client.get_collection(RECORD_COLLECTION, embedding_function=None)
        ids = [document_id]
        if generation is not None:
            ids.append(f"{document_id}:{generation}")
        manifests = records.get(ids=ids, include=["metadatas"])["metadatas"] or []
        manifest = next(
            (
                record
                for record in manifests
                if generation is None or record["generation"] == generation
            ),
            None,
        )
        if manifest is None:
            return None
        page = records.get(ids=[f"{manifest['generation']}:{number}"])
        if not page["ids"]:
            return None
        return {
            "document_id": document_id,
            "title": manifest["title"],
            "suffix": manifest["suffix"],
            "page": number,
            "text": page["documents"][0],
            "ocr": page["metadatas"][0]["ocr"],
        }
