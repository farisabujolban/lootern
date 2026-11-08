"""Chroma cosine search and versioned publication of complete documents."""

import hashlib
import json
import math
import threading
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
    from langchain_chroma import Chroma

CHUNK_COLLECTION = "lootern-document-chunks"
RECORD_COLLECTION = "lootern-document-records"
WRITE_BATCH_SIZE = 64

_encoder_lock = threading.Lock()
_encoder: Any = None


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
        from chromadb.config import Settings

        self.client = HttpClient(
            host=settings.chroma_host,
            port=settings.chroma_port,
            settings=Settings(anonymized_telemetry=False),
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
        from langchain_chroma import Chroma

        Chroma(
            client=self.client,
            collection_name=CHUNK_COLLECTION,
            collection_metadata={"index_version": INDEX_VERSION},
            collection_configuration={"hnsw": {"space": "cosine"}},
        )
        # Pages and publication records are keyed lookups and have no text encoder.
        self.client.get_or_create_collection(RECORD_COLLECTION, embedding_function=None)
        self._chunks()

    def _chunks(self, encoder: Encoder | None = None) -> "Chroma":
        from langchain_chroma import Chroma

        collection = self.client.get_collection(
            CHUNK_COLLECTION, embedding_function=None
        )
        if (collection.metadata or {}).get(
            "index_version"
        ) != INDEX_VERSION or collection.configuration.get("hnsw", {}).get(
            "space"
        ) != "cosine":
            raise ValueError("Document collection has an incompatible model or metric.")
        return Chroma(
            client=self.client,
            collection_name=CHUNK_COLLECTION,
            embedding_function=encoder,
            create_collection_if_not_exists=False,
        )

    def put(
        self,
        document_id: str,
        title: str,
        suffix: str,
        pages: list[Page],
        chunks: list[Chunk],
        encoder: Encoder,
    ) -> None:
        vectors = self._chunks(encoder)
        records = self.client.get_collection(RECORD_COLLECTION, embedding_function=None)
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
            vectors.add_texts(
                [chunk.text for chunk in batch],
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
        # Publish only after all batches succeed. Keep old rows for readers that
        # already took a snapshot of the publication records.
        records.upsert(
            ids=[document_id],
            embeddings=[[1.0]],
            metadatas=[
                {
                    "kind": "manifest",
                    "generation": generation,
                    "title": title,
                    "suffix": suffix,
                }
            ],
        )

    def search(self, vector: list[float], limit: int) -> list[Passage]:
        vectors = self._chunks()
        records = self.client.get_collection(RECORD_COLLECTION, embedding_function=None)
        manifests = records.get(where={"kind": "manifest"}, include=["metadatas"])
        generations = [record["generation"] for record in manifests["metadatas"] or []]
        if not generations:
            return []
        matches = vectors.similarity_search_by_vector_with_relevance_scores(
            vector, k=limit, filter={"generation": {"$in": generations}}
        )
        passages = [
            Passage(
                id=doc.metadata["source_id"],
                document_id=doc.metadata["document_id"],
                title=doc.metadata["title"],
                page=doc.metadata["page"],
                start=doc.metadata["start"],
                end=doc.metadata["end"],
                text=doc.page_content,
                score=1.0 - distance,
                ocr=doc.metadata["ocr"],
            )
            for doc, distance in matches
        ]
        return sorted(passages, key=lambda passage: (-passage.score, passage.id))

    def page(self, document_id: str, number: int) -> dict[str, Any] | None:
        records = self.client.get_collection(RECORD_COLLECTION, embedding_function=None)
        manifests = records.get(ids=[document_id], include=["metadatas"])["metadatas"]
        if not manifests:
            return None
        manifest = manifests[0]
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
