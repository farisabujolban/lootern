"""Neo4j page records, BM25 postings, and cosine vector search."""

import math
import threading
from collections import Counter
from pathlib import Path
from types import TracebackType
from typing import Any

from .documents import (
    DIMENSIONS,
    INDEX_VERSION,
    MODEL,
    REVISION,
    Chunk,
    DocumentSettings,
    Page,
    Passage,
    terms,
)
from .settings import ROOT

_encoder_lock = threading.Lock()
_encoder: Any = None


class Encoder:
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


SCHEMA = (
    "CREATE CONSTRAINT lootern_document_id IF NOT EXISTS "
    "FOR (n:LooternDocument) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT lootern_page_id IF NOT EXISTS "
    "FOR (n:LooternPage) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT lootern_chunk_id IF NOT EXISTS "
    "FOR (n:LooternChunk) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT lootern_term_key IF NOT EXISTS "
    "FOR (n:LooternTerm) REQUIRE n.value IS UNIQUE",
    "CREATE CONSTRAINT lootern_corpus_id IF NOT EXISTS "
    "FOR (n:LooternCorpus) REQUIRE n.id IS UNIQUE",
    "CREATE VECTOR INDEX lootern_chunk_vectors IF NOT EXISTS "
    "FOR (n:LooternChunk) ON (n.embedding) OPTIONS {indexConfig: {"
    "`vector.dimensions`: 384, `vector.similarity_function`: 'cosine'}}",
)

PROJECTION = """
RETURN c.id AS id, c.document_id AS document_id, d.title AS title,
       c.page AS page, c.start AS start, c.end AS end, c.text AS text, score
ORDER BY score DESC, c.id LIMIT $limit
"""

BM25 = (
    """
MATCH (corpus:LooternCorpus {id: 'documents', version: $version})
UNWIND $terms AS word
MATCH (term:LooternTerm {value: word})
WITH corpus, term, COUNT { (term)<-[:HAS_TERM]-(:LooternChunk) } AS df
MATCH (term)<-[posting:HAS_TERM]-(c:LooternChunk)<-[:HAS_CHUNK]-(d:LooternDocument)
WITH c, d, sum(
    log(1.0 + (corpus.chunks - df + 0.5) / (df + 0.5)) *
    (posting.frequency * 2.5) /
    (posting.frequency + 1.5 * (0.25 + 0.75 * c.length / corpus.average_length))
) AS score
"""
    + PROJECTION
)

VECTOR = (
    """
CALL db.index.vector.queryNodes('lootern_chunk_vectors', $limit, $vector)
YIELD node AS c, score
MATCH (d:LooternDocument {version: $version})-[:HAS_CHUNK]->(c)
"""
    + PROJECTION
)


class DocumentStore:
    def __init__(self, settings: DocumentSettings) -> None:
        from neo4j import GraphDatabase

        if not settings.password.get_secret_value():
            raise ValueError("Configure NEO4J_PASSWORD for the document database.")
        self.database = settings.database
        self.driver = GraphDatabase.driver(
            settings.uri,
            auth=(settings.user, settings.password.get_secret_value()),
            connection_timeout=5,
            max_transaction_retry_time=5,
            max_connection_pool_size=4,
        )

    def __enter__(self) -> "DocumentStore":
        return self

    def __exit__(
        self,
        _kind: type[BaseException] | None,
        _error: BaseException | None,
        _trace: TracebackType | None,
    ) -> None:
        self.driver.close()

    def read(self, query: str, **parameters: Any) -> list[dict[str, Any]]:
        from neo4j import READ_ACCESS, Query

        with self.driver.session(
            database=self.database, default_access_mode=READ_ACCESS
        ) as session:
            return [
                record.data()
                for record in session.run(Query(query, timeout=10), parameters)
            ]

    def setup(self) -> None:
        with self.driver.session(database=self.database) as session:
            for statement in SCHEMA:
                session.run(statement).consume()
            session.run("CALL db.awaitIndexes(120)").consume()

    def put(
        self,
        document_id: str,
        title: str,
        suffix: str,
        pages: list[Page],
        chunks: list[Chunk],
        vectors: list[list[float]],
    ) -> None:
        from neo4j import unit_of_work

        required = {
            "lootern_document_id",
            "lootern_page_id",
            "lootern_chunk_id",
            "lootern_term_key",
            "lootern_corpus_id",
            "lootern_chunk_vectors",
        }
        indexes = self.read("SHOW INDEXES YIELD name, state RETURN name, state")
        online = {row["name"] for row in indexes if row["state"] == "ONLINE"}
        if not required <= online:
            raise ValueError(
                "Run documents:setup explicitly and wait for indexes to be online."
            )
        rows = []
        for chunk, vector in zip(chunks, vectors, strict=True):
            counts = Counter(terms(chunk.text))
            rows.append(
                {
                    **vars(chunk),
                    "embedding": vector,
                    "length": max(1, sum(counts.values())),
                    "postings": [
                        {"term": key, "frequency": value}
                        for key, value in counts.items()
                    ],
                }
            )
        with self.driver.session(database=self.database) as session:
            write = unit_of_work(timeout=120)(self._put)
            session.execute_write(write, document_id, title, suffix, pages, rows)

    @staticmethod
    def _put(
        tx: Any,
        document_id: str,
        title: str,
        suffix: str,
        pages: list[Page],
        rows: list[dict[str, Any]],
    ) -> None:
        # Serialize imports and update the BM25 corpus statistics in this transaction.
        record = tx.run(
            "MERGE (s:LooternCorpus {id: 'documents'}) "
            "SET s.lock = coalesce(s.lock, 0) + 1 RETURN s.version AS version"
        ).single()
        if record["version"] not in (None, INDEX_VERSION):
            raise ValueError("Document index version differs; use a separate database.")
        tx.run(
            "MERGE (d:LooternDocument {id: $id}) "
            "SET d.title=$title, d.suffix=$suffix, d.version=$version, "
            "d.imported_at=datetime()",
            id=document_id,
            title=title,
            suffix=suffix,
            version=INDEX_VERSION,
        ).consume()
        tx.run(
            "MATCH (d:LooternDocument {id: $id})-[:HAS_CHUNK]->(c) DETACH DELETE c",
            id=document_id,
        ).consume()
        tx.run(
            "MATCH (d:LooternDocument {id: $id})-[:HAS_PAGE]->(p) DETACH DELETE p",
            id=document_id,
        ).consume()
        tx.run(
            "MATCH (d:LooternDocument {id: $id}) UNWIND $pages AS page "
            "CREATE (d)-[:HAS_PAGE]->(:LooternPage {id: $id + ':' + toString(page.number), "
            "number: page.number, text: page.text, ocr: page.ocr})",
            id=document_id,
            pages=[vars(page) for page in pages],
        ).consume()
        tx.run(
            "MATCH (d:LooternDocument {id: $id}) UNWIND $rows AS row "
            "CREATE (d)-[:HAS_CHUNK]->(c:LooternChunk) "
            "SET c = row{.id, .document_id, .page, .start, .end, .text, .ocr, .embedding, .length} "
            "WITH c, row UNWIND row.postings AS posting "
            "MERGE (t:LooternTerm {value: posting.term}) "
            "CREATE (c)-[:HAS_TERM {frequency: posting.frequency}]->(t)",
            id=document_id,
            rows=rows,
        ).consume()
        tx.run(
            "MATCH (c:LooternChunk) WITH count(c) AS n, avg(c.length) AS avg_length "
            "MATCH (s:LooternCorpus {id: 'documents'}) "
            "SET s.chunks=n, s.average_length=avg_length, s.version=$version",
            version=INDEX_VERSION,
        ).consume()

    def search(
        self, query: str, vector: list[float], limit: int
    ) -> tuple[list[Passage], list[Passage]]:
        lexical = self.read(
            BM25,
            terms=list(dict.fromkeys(terms(query)))[:128],
            version=INDEX_VERSION,
            limit=limit,
        )
        semantic = self.read(VECTOR, vector=vector, version=INDEX_VERSION, limit=limit)
        return (
            [Passage(**row) for row in lexical],
            [Passage(**row) for row in semantic],
        )

    def page(self, document_id: str, number: int) -> dict[str, Any] | None:
        rows = self.read(
            "MATCH (d:LooternDocument {id: $id})-[:HAS_PAGE]->(p {number: $page}) "
            "RETURN d.id AS document_id, d.title AS title, d.suffix AS suffix, "
            "p.number AS page, p.text AS text, p.ocr AS ocr",
            id=document_id,
            page=number,
        )
        return rows[0] if rows else None
