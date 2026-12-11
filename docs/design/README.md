# Architecture and design index

Lootern's submitted goal is Steam game discovery, comparison, and player-statistics
analysis through a Python web interface and PostgreSQL. This index directs
teammates to the designs and decisions that govern implementation. The
[proposal](../proposal.md) preserves submitted scope; it is not a description
of completed behavior.

## Current implementation and boundaries

An opt-in [document retrieval capability](document-retrieval.md) adds CLI imports
and a separate `/documents` upload page, ClamAV, page-preserving extraction/OCR,
Sentence Transformers embeddings,
Chroma cosine retrieval, and checked page citations.
The LLM chooses `search_documents`, PostgreSQL tools, or both through the same
bounded tool graph. RAG and analytical tools can be enabled independently.

React, FastAPI, a LangChain AI agent, and Psycopg connect to the normal PostgreSQL
database. The app supports schema inspection, opt-in ephemeral server-owned
conversation memory, empty client history, and Markdown
answer rendering. An opt-in mode adds typed game search, validated analytical SQL,
and bounded multi-tool orchestration. Its optional `display_table` tool selects
columns from current-request results; only selected tables accompany completed
text answers and snapshots. The [table contract](chat-application.md#table-attachments)
owns references, selection, publication, and limits. Root Alembic configuration implements the
[agreed ER diagram](../diagrams/README.md#full-proposed-diagram). Setup and migration commands are explicit and load no sample games.

The [chat design](chat-application.md) covers the API, admission, settings, and
planned search/analytics. The [database design](database-access.md) owns schema,
upgrade, and permission boundaries; root [setup](../../README.md#application-setup)
owns commands. March 2025 cleaned CSV version 2 is the sole catalog under
[ADR 002](../decisions/002-catalog-source.md).
Migrations create the schema; generated schema SQL is available. Seed SQL and demonstration queries remain placeholders. Migrated tables do not establish loaded catalog data.
DLC relationships and analytics are deferred under
[ADR 003](../decisions/003-defer-dlc.md). Preserve the original proposal and ER
source as historical records.

## Design documents

| Document | What it owns |
| --- | --- |
| [Chat application](chat-application.md) | Request flow, API/UI behavior, reusable local grammar input, tools, execution limits, settings, generated types, server-owned conversation checkpoints, delivery, optional local Semgrep analysis, optional local ZAP baseline scanning, opt-in Promptfoo agent and red-team smoke checks, and a standalone local Prompt Guard 2 check. |
| [Document retrieval](document-retrieval.md) | Operator imports, local originals, ClamAV/OCR, Chroma collections, dense search, follow-ups, evidence budgets, and verifiable page citations. |
| [Conversation clarification](conversation-clarification.md) | Backend clarification tool and graph boundaries, interrupt/resume, answer/cancellation transitions, budgets, replay, and restart limits. |
| [Voice in chat](voice.md) | LiveKit rooms, local speech models, dictation, read-aloud and deployment. |
| [Integration and database access](database-access.md) | Application schema, restricted access, migration history, and test boundaries. |
| [Catalog import](catalog-import.md) | March field mappings, loader failures, joins, and first-import validation. |
| [Metrics](metrics.md) | Snapshot and monthly measurements, keys, source evidence, and missing-value semantics. |
| [Price/review comparison](price-review-comparison.md) | Initial snapshot comparison and limits of historical claims. |
| [DLC scope](dlc-scope.md) | Deferred capabilities, model changes, and implementation boundaries. |
| [Frontend verification](frontend-analysis.md) | Current type/lint/component checks, Knip and advisory React Doctor; local Playwright/axe coverage and Lighthouse performance measurement. |
| [Coverage and unused Python](coverage-and-unused-python.md) | Coverage reports, Vulture exceptions, and historical generator assessment. |

[Catalog validation](../catalog-validation/README.md) owns measured source
quality and reproduction. [Diagrams](../diagrams/README.md) compare the original
and proposed conceptual models. [The root README](../../README.md) owns project
setup and check commands.

## Architecture decisions

| ADR | Decision |
| --- | --- |
| [001](../decisions/001-metrics-model.md) | Separate snapshot metrics from monthly player statistics. |
| [002](../decisions/002-catalog-source.md) | Use the March 2025 catalog as the sole game source. |
| [003](../decisions/003-defer-dlc.md) | Defer DLC relationships and analytics. |
| [004](../decisions/004-use-psycopg3.md) | Use Psycopg 3 and explicit SQL. |
| [005](../decisions/005-use-langchain.md) | Use LangChain for model/tool orchestration. |
| [006](../decisions/006-use-fastapi.md) | Use FastAPI and its typed OpenAPI contract. |
| [007](../decisions/007-use-react-typescript-vite.md) | Use React, TypeScript, Vite, and selected shadcn/ui controls. |
| [008](../decisions/008-use-pnpm-uv-turborepo.md) | Use pnpm, uv, and Turborepo in one repository. |
| [009](../decisions/009-use-alembic-sql-migrations.md) | Use Alembic with handwritten SQL revisions. |
| [010](../decisions/010-containerize-built-application.md) | Deliver one built FastAPI/React image beside PostgreSQL. |
| [011](../decisions/011-unmatched-player-appids.md) | Exclude unmatched monthly observations from PostgreSQL and preserve the original CSV. |
| [012](../decisions/012-browser-accessibility-testing.md) | Use Playwright and axe for maintained browser and accessibility verification. |
| [013](../decisions/013-validate-analytical-sql-with-pglast.md) | Validate analytical SQL with pglast and an application allowlist before restricted execution. |
| [014](../decisions/014-server-owned-conversation-checkpoints.md) | Keep conversation state on the server with bounded in-memory checkpoints; enabled in the supported 512 MiB single-worker Compose deployment. |
| [015](../decisions/015-use-chroma-for-document-retrieval.md) | Use Chroma for local document storage and dense retrieval. |

ADR 012 records the selected strategy. Its
[implementation design](frontend-analysis.md#browser-accessibility-and-performance-verification)
also specifies local pre-push Lighthouse performance audits. Browser/axe checks
and Lighthouse collection run in local pre-push, after the fresh build and
before image checks. The root README owns provisioning and report commands.
No browser/performance GitHub Actions workflow or upload is added.

ADR 013 records the analytical SQL policy for #42. The existing
[tool design](chat-application.md#tool-contracts-and-database-boundary) specifies
Pydantic contracts, parameterized search, configurable hard limits, errors, tests,
and rollout. Search and analytical SQL are implemented in an opt-in mode; every analytical
SQL call requires validation and effective-permission checks. The schema-only
agent remains the default. The driver,
framework, and maintenance choices in earlier ADRs are unchanged.

Analytical conversations use the new graph even while clarification is disabled.
`LOOTERN_CLARIFICATION_ENABLED` defaults to `false` in application settings. The bundled web client supports pending questionnaires,
validated submission, and same-tab recovery. Compose enables the gate for the
verified bundled web deployment; unsupported clients cannot pause because they
do not advertise the required client capability.
The [clarification rollout contract](conversation-clarification.md#server-rollout-and-client-compatibility)
defines explicit enablement, enforcement, and existing pending-attempt behavior.

ADR 014 replaces the browser-managed-history proposal with server-owned,
restart-ephemeral checkpoints. The [conversation design](chat-application.md#chat-contract-and-conversation-state)
specifies both agent paths, access, retention, retries, and rollout. Current
requests remain stateless unless `LOOTERN_CONVERSATION_MEMORY=true`; the supported
local Compose deployment enables this setting under a 512 MiB app limit.

## Decision tracking

Issues contain discussion and follow-up work; consult their current state on
GitHub. A recorded choice does not establish implementation.

| Decision | Issue |
| --- | --- |
| March 2025 catalog — [ADR 002](../decisions/002-catalog-source.md), [import design](catalog-import.md) | [#35](https://github.com/farisabujolban/lootern/issues/35) |
| Accepted unmatched player-data exclusion, [ADR 011](../decisions/011-unmatched-player-appids.md) | [#36](https://github.com/farisabujolban/lootern/issues/36) |
| Snapshot metrics and monthly player statistics, [design](metrics.md) and [ADR 001](../decisions/001-metrics-model.md) | [#37](https://github.com/farisabujolban/lootern/issues/37) |
| Accepted DLC deferral, [ADR 003](../decisions/003-defer-dlc.md) and [design](dlc-scope.md) | [#38](https://github.com/farisabujolban/lootern/issues/38) |
| Initial price/review snapshot comparison, [design](price-review-comparison.md) | [#39](https://github.com/farisabujolban/lootern/issues/39) |
| Ranking, similarity, and free-to-play definitions | [#40](https://github.com/farisabujolban/lootern/issues/40) |
| Python framework and agent orchestration | [#41](https://github.com/farisabujolban/lootern/issues/41) |
| Tool contracts and limits, [design](chat-application.md#tool-contracts-and-database-boundary) and [ADR 013](../decisions/013-validate-analytical-sql-with-pglast.md) | [#42](https://github.com/farisabujolban/lootern/issues/42) |
| Restricted application database role | [#43](https://github.com/farisabujolban/lootern/issues/43) |
| Review enforcement and branch protection | [#44](https://github.com/farisabujolban/lootern/issues/44) |

The [database implementation milestone](https://github.com/farisabujolban/lootern/milestone/1)
tracks schema, data, and query work for the
[midterm report and demonstration](../../README.md#midterm-report-and-database-demonstration). Finalize
March mappings and keys before loading real data. Later agent/tool decisions
do not block independent database work.

## Documentation ownership

Follow the root README's [documentation conventions](../../README.md#documentation-conventions)
for document ownership, allowed Markdown locations, and preservation of history.
