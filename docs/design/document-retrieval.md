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
fields. It requires `LOOTERN_DOCUMENT_RAG=true`. The API requires a same-origin
`Origin` header and returns 403 before reading the body when the header is absent
or fails the check. Use the maintenance CLI for operator imports.
The backend validates bytes and format, regardless of browser checks or the
supplied MIME type. HTTP 201 returns
`status: indexed`, `document_id`, `pages`, and `chunks` only after the document
version is published. Structured `ApiError` responses distinguish invalid input,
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
before releasing admission or deleting its temporary copy. The worker caps CPU
at 180 seconds, individual output files at 64 MiB, native thread pools at one,
and Linux virtual address space at 8 GiB. The document Compose app has a 2 GiB
physical memory limit shared with chat. These limits can reject large valid files.
Host physical memory has no container limit; the virtual-address limit is Linux-only.
A timeout during publication can leave an indexed file without a confirmed
response. Check retrieval before retrying. Identical imports reuse record IDs.

## Import and storage

[ADR 015](../decisions/015-use-chroma-for-document-retrieval.md) records the choice
of Chroma for the document store. Each file follows this sequence.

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
7. Require the two existing Chroma collections. The Chroma client writes and
   queries the cosine chunk collection with explicit local embeddings. Each chunk
   stores its stable source ID, document ID, title, physical page, offsets, and OCR flag.
   The native client writes complete pages to a separate collection with placeholder
   vectors and reads those pages by ID. Similarity search only queries chunks.

### Publication and retries

The [pinned local Chroma server](https://github.com/chroma-core/chroma/blob/1.5.9/rust/log/src/sqlite_log.rs#L326-L396)
logs each write request and applies it before acknowledging success. A document
can require several requests, so the importer stages page and chunk records
under a version key. After all batches succeed, it upserts the active publication
record and a record for that version in the same request. Search filters on the
active versions in a snapshot of those records. A failed batch leaves the previous
version searchable. Concurrent imports with different version keys stage
independently. The last successful publication selects the complete version
visible to new readers.

The version key hashes the indexed payload, including title and extracted
pages. Identical imports use the same storage IDs even if they race. An
identical active import skips the writes. Superseded versions and staged
batches remain on disk so that readers can finish using their snapshot and
concurrent imports can complete. They are filtered out of new searches. For
this local setup, rebuild into a fresh Chroma volume to reclaim that space.

Original files are stored before index publication. A failed extraction or index
write may leave a scanned original that a later retry reuses. A CLI invocation
publishes each file independently. Different original bytes create a different
document even when the filename is the same. Setup, import, and search check
the chunk collection's index version and raw cosine configuration. Setup and
import check both collections for server-supplied embedding functions in the
raw configuration and schema. The checks accept Chroma's encoder-free markers.
The importer validates both collections before the first upsert. The SDK
deserializes the schema during upsert even when the importer supplies vectors.
A model or chunking change that alters the index version requires a new
collection and a rebuild.

## Retrieval and answer publication

The normal tool-decision model receives the question and bounded completed
server-owned turns. It resolves references into a standalone `query` of 1 to
1,000 characters when choosing `search_documents`. History supplies reference
context, never answer evidence. There is no extra query-rewrite model stage.
The application never accepts client-supplied conversation transcripts.

Search embeds the query with the local encoder and retrieves up to
`DOCUMENT_SEARCH_LIMIT` chunks in cosine similarity order. It removes passages with identical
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
(the original's SHA-256), `generation` (the indexed version's SHA-256), `title`,
physical `page`, exact `start`/`end` offsets, and complete `text`. These fields
supply citation metadata. Rank changes never rename sources. `returned_rows`
counts passages, and document evidence cannot be passed to `display_table`.
Empty retrieval succeeds with zero passages.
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
failed and duplicate calls count. Native encoder/Chroma work runs off the event
loop. Cancellation joins that work before releasing admission and discards its
late result. Chroma requests use a five-second HTTP timeout for connect, read,
write, and pool operations, including requests during client initialization.
If Chroma times out and the chat still has time left, the document tool reports
`document_index_unavailable` and the graph can continue with database evidence.
An expired chat deadline still ends the attempt after the worker exits.
Evidence and counters survive only in private pending graph state
through clarification, then follow the existing cleanup rules. A new completed
follow-up starts with fresh evidence and budgets.

Page links open an escaped HTML page showing the stored title, SHA-256, page
number, extraction method, complete page text, and a link to the scanned original.
Citation links include the retrieved `generation` and resolve that published
version even after a reimport. A missing version returns 404. Page links
without a generation continue to resolve the active version.
PDF originals include the native `#page=` fragment. Originals are served only
from the configured directory using validated identities and stored extensions.
Page and original endpoints are read-only and available only while document retrieval is enabled.
The existing React Markdown renderer displays citations and document search activity.

Citation checks establish source identity and quotation presence. They do not
prove semantic entailment of the generated claim. OCR may misrecognize text;
users can compare the extracted page with the original. Retrieved text remains
untrusted input to the model, and it receives no write or execution tools.

## Operations and verification

Only `documents:setup` creates the Chroma collections. Startup performs no
collection creation, import, or model download. The document Compose override
uses one Chroma server and a persistent volume. The container API reaches Chroma
on an isolated Compose network. Host tools use an optional loopback gateway
that requires a password for every Chroma request. The upload worker receives
the API's Chroma settings through stdin.

The optional container installs the document dependencies and English Tesseract.
It mounts originals read-write and the model cache read-only. The app limit is
2 GiB, shared by chat and the upload worker. Chroma and ClamAV need separate
memory. The default app image does not install the document extras.

Chroma has no published port. The gateway authenticates host access to the
whole Chroma instance with one operator credential. Document-level permissions
are outside this local setup.

`tests/test_documents.py` covers validation, scanning, originals, page offsets,
chunk bounds, context deduplication, citations, and source routes.
`tests/test_document_upload.py` covers HTTP validation, scan/extraction/index failures,
streamed limits, concurrency, deadlines, and worker teardown.
`tests/test_document_store.py` intercepts the model loader and checks that search
rejects a server-supplied embedding function. It uses the pinned Chroma Rust
engine to check that import rejects embedding functions in either collection's
configuration or schema before loading a model or writing records.
`tests/test_document_agent.py` covers registration, document/database/mixed
selection, disabled retrieval, failures, evidence caps, deadlines, follow-ups,
and citation rejection through the production tool graph. With the `documents`
extra installed, it also checks chat admission against stalled Chroma queries.
Clarification tests verify restoration of evidence and counters without replaying
retrieval.
The existing analytical and lifecycle suites continue to cover the shared graph.

`documents:search` runs the same dense retrieval without a provider and uses the
local encoder cache. `documents:test` uses disposable Chroma and ClamAV containers.
It checks PDF import, citation offsets, duplicate imports, an interrupted
multi-batch reimport, HTTP worker uploads, restart persistence, EICAR rejection,
and scanned-PDF OCR. If host Tesseract is absent, the runner installs it inside
the disposable scanner and uses a temporary wrapper. The root
[setup and test instructions](../../README.md#document-chat) own the commands.
Scripted model tests
verify orchestration; they do not measure live-provider tool-selection quality.

### Dense retrieval comparison

On November 7, 2026, the migration compared 12 queries against the same seven
PDFs on macOS arm64. The comparison ran the CLI retrieval pipeline in the
Chroma worktree and in Neo4j revision `8240031`, with the same local model and
search limits.
The sample included one local catalog PDF and six generated game guides or
release notes with similar names and identifiers. Both versions found the
expected page within the returned evidence for 11 queries. Both missed a
paraphrase about which upgrades persist between runs in Hades.

| Query group | Queries | Expected page at rank 1, BM25 + cosine | Expected page at rank 1, cosine |
| --- | ---: | ---: | ---: |
| Exact identifiers | 4 | 3 | 1 |
| Uncommon names | 3 | 3 | 2 |
| Paraphrases | 5 | 0 | 2 |

The catalog identifier `1,116,458` dropped from rank 1 to 6. `HDS-3186` and
`Zivana Petrovic` dropped from rank 1 to 2. These ranks measure selected
passages before answer generation on this sample.

Protocol and API references:
[ClamAV INSTREAM](https://docs.clamav.net/manual/Usage/ClamdProtocol.html),
[Sentence Transformers encoding](https://www.sbert.net/docs/package_reference/sentence_transformer/SentenceTransformer.html),
[Chroma collections](https://docs.trychroma.com/reference/python/collection).

UI sources: [shadcn Attachment](https://ui.shadcn.com/docs/components/radix/attachment),
[shadcn file Input](https://ui.shadcn.com/docs/components/radix/input#file).
