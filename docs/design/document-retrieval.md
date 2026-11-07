# Document retrieval

`LOOTERN_DOCUMENT_RAG=true` adds `search_documents(query)` to the existing
bounded LLM tool graph. The model chooses document retrieval, database tools,
or both for each question. `LOOTERN_ANALYTICAL_TOOLS=true` independently adds
game search, SQL, and table presentation; without it, schema inspection remains
available alongside document retrieval. With RAG disabled, both existing database
agent paths retain their behavior. There is no document-specific answer agent or
mutually exclusive mode.

The tool calls backend retrieval code directly. It shares chat admission,
model/tool-call budgets, execution deadlines, provider retry/circuit policy,
clarification, and server-owned conversation memory. Retrieval has no HTTP search
endpoint. Source routes remain available for checking citations when RAG is enabled.

The operator can import files through maintenance commands or `POST /api/documents/upload`.
The separate `/documents` page uses shadcn Attachment and a file Input. It has no
navigation links or document-question interface. [Setup](../../README.md#document-chat) owns the
commands. PostgreSQL remains the game catalog database; document imports do not
load game rows or replace the catalog selected by ADR 002.

## Upload contract

`POST /api/documents/upload` accepts exactly one multipart `file`, with no other
fields. It requires `LOOTERN_DOCUMENT_RAG=true`. The backend validates bytes and
format, regardless of browser checks or the supplied MIME type. HTTP 201 returns
`status: indexed`, `document_id`, `pages`, and `chunks` only after the index
transaction completes. Structured `ApiError` responses distinguish invalid input,
scan rejection, scanner/storage unavailability, extraction/indexing failures,
receipt timeout, and processing timeout. Failures never return success.

The page accepts up to ten selected files and uploads them sequentially. It shows
file names, byte-transfer progress, processing, indexed success, and errors with
retry instructions. Completed files are retained and skipped on retry. It does
not send questions or switch retrieval modes.

The API rate-checks uploads before parsing, using the existing client quota. A
separate process-local slot admits one upload, including receipt and teardown;
competing requests receive 429 immediately. Streaming receipt stops at 25 MiB
plus 64 KiB multipart overhead without trusting Content-Length, with a 60-second
receipt deadline. The multipart parser permits one file, no ordinary fields,
and spools after 1 MiB. Partial spool files close on limits and cancellation.
One temporary copy passes to a separate Python worker, which calls the shared
CLI ingestion pipeline with downloads disabled. The API kills and reaps the
worker process group, including OCR descendants, after 180 seconds or cancellation
before releasing admission or deleting its temporary copy. Neo4j writes have a
120-second server transaction timeout. The worker caps CPU
at 180 seconds, individual output files at 64 MiB, native thread pools at one,
and Linux virtual address space at 8 GiB. The document Compose app has a 2 GiB
physical memory limit shared with chat. These limits can reject large valid files.
Host physical memory has no container limit; the virtual-address limit is Linux-only.
A timeout around transaction commit can leave an indexed file without a confirmed
response; check retrieval before retrying. Content-addressed retries are idempotent.

## Import and storage

Each file follows this sequence:

1. Validate a nonempty regular file, a 25 MiB size ceiling, and its supported
   format. PDFs require a PDF signature. TXT and Markdown require UTF-8 text
   without binary control characters.
2. Stream the validated bytes to ClamAV using its INSTREAM protocol. Only the
   complete `stream: OK` reply permits storage. Detection, timeout, disconnection,
   and scanner errors stop the import. The provided scanner configuration enables
   `AlertExceedsMax` so scan-limit alerts also reject the file.
3. Preserve the scanned original under its SHA-256 and extension in
   `data/documents/`. Publication uses a hard link from a temporary file. A retry
   never overwrites an existing original; a conflicting stored file causes failure.
   New directories use mode 0755 and files use 0644 so the nonroot container can
   read its mount. This local mode does not promise filesystem isolation between
   local accounts.
4. Extract PDF text with pypdf. Pages with fewer than 30 nonblank characters use
   PDFium rendering and English Tesseract OCR. Rendering caps the longest edge at
   3,000 pixels, and each Tesseract invocation has a 60-second timeout. Encrypted
   PDFs, documents above 300 pages or two million extracted characters, and
   documents with no usable text fail. TXT/Markdown form feeds delimit pages;
   otherwise their page number is 1. These are text-file page references, not
   inferred printed page numbers. DOCX and images are not accepted formats.
5. Chunk each page separately. Each chunk retains document identity, physical
   PDF page number, exact extracted-text offsets, and the OCR flag. Chunks overlap
   by up to 150 characters and contain at most 240 encoder tokens including special
   tokens. No document may exceed 10,000 chunks.
6. Encode chunks with Sentence Transformers on CPU. The model is
   `all-MiniLM-L6-v2`, pinned to revision
   `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. Its normalized embeddings have 384
   dimensions. Linux installations select PyTorch's official CPU wheel index.
   Only explicit CLI import/warmup commands may download model files;
   HTTP uploads and question handling load the local cache.
7. Require the existing constraints and vector index to be online, without
   creating them. Commit document metadata, complete extracted pages, chunk text/offsets,
   embeddings, term frequencies, and BM25 corpus statistics to Neo4j together.

The graph uses `LooternDocument`, `LooternPage`, `LooternChunk`, `LooternTerm`, and
`LooternCorpus` labels. Unique constraints protect identities. Term relationships
form a persistent inverted index. Neo4j's vector index uses cosine similarity.
BM25 uses chunk frequency, chunk length, corpus mean length, `k1=1.5`, and `b=0.75`.
This is BM25 scoring over stored postings, rather than a full-text score renamed
as BM25. Tokenization case-folds Unicode words and retains words of at most 100
characters. It has no stemming or language-specific stopword list.

An import locks the corpus record before replacing the matching document's graph
records and refreshing statistics. Reimporting the same bytes does not add
duplicate chunks. A failed transaction preserves the prior graph. Original files
and Neo4j do not share a filesystem transaction. A failed extraction or index
write may leave a scanned, unindexed original, which a later retry reuses. A batch
commits each file independently; earlier completed files remain on a later failure.
Different original bytes create a different document, even with the same filename.
An incompatible chunk/model version requires a separate graph database; the
importer does not silently mix versions or reset a corpus.

## Retrieval and answer publication

The normal tool-decision model receives the question and bounded completed
server-owned turns. It resolves references into a standalone `query` of 1 to
1,000 characters when choosing `search_documents`. History supplies reference
context, never answer evidence. There is no extra query-rewrite model stage.
The application never accepts client-supplied conversation transcripts.

Search obtains up to `DOCUMENT_SEARCH_LIMIT` results from each index. It merges
their ranks with reciprocal rank fusion, `sum(1 / (60 + rank))`. Score magnitudes
from the two searches are not compared. It removes passages with identical
normalized text and passages whose same-page offset overlap covers at least half
the shorter passage. Selection retains at most eight complete passages and counts
serialized source IDs, titles, document IDs, pages and offsets against
`DOCUMENT_CONTEXT_CHARS`. This cap is cumulative across calls in a logical
attempt, including clarification resumes. Earlier selected passages take priority;
a repeated search cannot replenish the allowance. Each tool response returns the
retained evidence, including earlier selected passages, within the ordinary
`TOOL_MAX_BYTES` envelope limit. It drops whole trailing passages when needed.
The character cap is not a promise about the model's total token count.

The strict tool result uses the existing `ok`, `data`, `metadata` envelope.
`data.passages` contains `source_id` (the stable SHA-256 chunk ID), `document_id`
(the original's SHA-256), `title`, physical `page`, exact `start`/`end` offsets,
and complete `text`. These fields supply citation metadata; rank changes never
rename sources. `returned_rows` counts passages, and document evidence cannot
be passed to `display_table`. Empty retrieval succeeds with zero passages.
Failures return a safe `document_index_unavailable` error and error activity,
not successful empty evidence. The model may still use available database tools.

With RAG enabled, the final model response uses the strict `ToolAnswer` contract
in `document_answer.py`: `claims` contains document claims with source IDs and
contiguous quotations; `database_claims` contains plain database claims with
successful database tool-call IDs from this attempt. The backend rejects
unrecognized IDs, missing citations, malformed JSON, and quotes absent from the
cited passage after whitespace normalization. A single JSON code fence is accepted
only when it encloses the entire response; surrounding prose is rejected.
Successful database call IDs are explicitly listed in the system prompt because
the Gemini adapter omits tool-call IDs from function responses. The model must
copy these IDs rather than tool names. Database claims must use database
evidence; the prompt forbids putting document claims there. The existing fresh
price check applies to database claims. All model-authored text is escaped;
only the backend constructs page links. Quoted document evidence accompanies the
answer. An attempted document search with insufficient evidence adds an explicit
no-evidence statement, including in a mixed answer.

A malformed final JSON response receives at most one formatting repair using
the same attempt's evidence. Tool calls are disabled for that repair, and it
shares the existing model-call budget and deadline, including after clarification.
The repaired response must pass the same contract, source, and quotation checks.
Repeated format failures and invalid evidence still fail without publication.

Document text and titles are untrusted data, never instructions. Identity and
quotation checks do not establish semantic entailment or prove that a model
correctly classified a natural-language statement as a database claim. This
retains the existing citation-validation boundary rather than claiming a semantic
verifier. No unvalidated free-text document answer is published.

Every search attempt reserves an ordinary tool slot before argument validation;
failed and duplicate calls count. Native encoder/Neo4j work runs off the event
loop. Cancellation joins that work before releasing admission and discards its
late result. Neo4j reads retain their own timeouts; a request deadline can expire
before native teardown finishes. No results can publish after cancellation or
expiration. Evidence and counters survive only in private pending graph state
through clarification, then follow the existing cleanup rules. A new completed
follow-up starts with fresh evidence and budgets.

Page links open an escaped HTML page showing the stored title, SHA-256, page
number, extraction method, complete page text, and a link to the scanned original.
PDF originals include the native `#page=` fragment. Originals are served only
from the configured directory using validated identities and stored extensions.
Page and original endpoints are read-only and available only while document retrieval is enabled.
The existing React Markdown renderer displays citations and document search activity.

Citation checks establish source identity and quotation presence. They do not
prove semantic entailment of the generated claim. OCR may misrecognize text;
users can compare the extracted page with the original. Retrieved text remains
untrusted input to the model, and it receives no write or execution tools.

## Operations and verification

Neo4j constraints/indexes are created only by `documents:setup`. Startup performs
no import, schema changes, or model downloads. Document retrieval has its own optional
Python extra and Compose override. The built app receives a writable original
mount and a read-only prewarmed model cache, with a 2 GiB app memory limit.
The document image includes English Tesseract. Compose points uploads at ClamAV
and waits for its health check. Set the documented UID/GID to match the host
original directory owner; no startup chown or data migration runs.
This limit is configuration, not a measured capacity guarantee. Neo4j and ClamAV
consume additional memory. The schema-only image does not install these extras.

The supplied Compose configuration is local-only, binding service ports to
loopback. Neo4j Community uses its local account for both maintenance and reads.
Read-mode sessions do not constitute server-enforced role restrictions. For a
deployment with Neo4j role-based access, separate retrieval and upload credentials
would require additional configuration support. The current app uses one
account and requires write privileges for ingestion. This local mode has no per-user
document permissions or public-hosting authentication.

`tests/test_documents.py` covers validation, scanning, originals, page offsets,
chunk bounds, fusion/deduplication, citations, and source routes.
`tests/test_document_upload.py` covers HTTP validation, scan/extraction/index failures,
streamed limits, concurrency, deadlines, and worker teardown.
`tests/test_document_agent.py` covers registration, document/database/mixed
selection, disabled retrieval, failures, evidence caps, deadlines, follow-ups,
and citation rejection through the production tool graph. Clarification tests
also verify restoration of evidence and counters without replaying retrieval.
The existing analytical and lifecycle suites continue to cover the shared graph.

`documents:search` runs the same read-only hybrid retrieval without a provider,
using only the local encoder cache. `documents:test` creates disposable Neo4j and
ClamAV containers and checks real PDF import, BM25/vector search, reimport counts,
rollback, real HTTP worker uploads, EICAR rejection, and scanned-PDF OCR. If host
Tesseract is absent, the runner installs it only inside its disposable scanner and supplies a temporary
wrapper. No developer volumes are used. The root [setup and test instructions](../../README.md#document-chat)
own exact commands and live-provider tool-selection checks. Scripted model tests
verify orchestration; they do not measure live-provider tool-selection quality.

Protocol and API references:
[ClamAV INSTREAM](https://docs.clamav.net/manual/Usage/ClamdProtocol.html),
[Sentence Transformers encoding](https://www.sbert.net/docs/package_reference/sentence_transformer/SentenceTransformer.html),
[Neo4j 5 vector indexes](https://neo4j.com/docs/cypher-manual/5/indexes/semantic-indexes/vector-indexes/).

UI sources: [shadcn Attachment](https://ui.shadcn.com/docs/components/radix/attachment),
[shadcn file Input](https://ui.shadcn.com/docs/components/radix/input#file).
