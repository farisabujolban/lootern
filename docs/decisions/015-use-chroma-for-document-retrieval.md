# ADR 015: Use Chroma for document retrieval

The first document store used Neo4j for page records, a cosine index, and
custom BM25 postings. It combined lexical and semantic ranks. The graph
relationships supported indexing and page lookup within individual documents.
See the [previous document retrieval design](https://github.com/farisabujolban/lootern/blob/29725ee57da450c99f66e0af1b62063db36ef2ed/docs/design/document-retrieval.md).

## Decision

Run one persistent local Chroma server for the API, upload worker, and CLI.
Use Chroma's native Python client, `chromadb.HttpClient`, for chunk writes and
dense cosine search. The application uses the existing local encoder to compute
chunk and query embeddings and passes those vectors explicitly to Chroma. Keep
full-page records in a separate collection for direct lookup. Chunk identities
and the citation contract carry forward.

Publish each document version only after all write batches succeed. Neo4j used
one transaction to replace a document. Chroma acknowledges each request, so
the importer stages records and publishes one version pointer when they are
complete. This adds a metadata lookup to each search and retains old versions
for readers with an earlier snapshot. See the [publication design](../design/document-retrieval.md#publication-and-retries).

## Tradeoffs

Retaining Neo4j would preserve the existing atomic replacement and lexical
ranking, along with the custom postings and corpus statistics. Dense search
in Chroma removes that maintenance. It also ranked some exact identifiers
and uncommon names lower in the PDF comparison. Revisit lexical retrieval if
those queries need better first-page ranking on the working corpus.
See the [comparison](../design/document-retrieval.md#dense-retrieval-comparison).

Operators rebuild the index from scanned originals. Keep the separate Neo4j
volume for rollback. See the [rebuild instructions](../../README.md#rebuild-from-scanned-originals).
