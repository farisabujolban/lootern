# Architecture and design index

Lootern's submitted goal is Steam game discovery, comparison, and player-statistics
analysis through a Python web interface and PostgreSQL. This index directs
teammates to the designs and decisions that govern implementation. The
[proposal](../proposal.md) preserves submitted scope; it is not a description
of completed behavior.

## Current implementation and boundaries

The integration proof of concept connects React, FastAPI, a LangChain AI agent,
Psycopg, and an isolated PostgreSQL fixture with one synthetic Game row. It
supports schema inspection, empty conversation history, and plain-text answers.
The built React page and API run in one application image beside the fixture
database. Fixture migrations and seed loading remain explicit maintenance actions.

The [chat design](chat-application.md) distinguishes implemented API types,
request admission, settings, and delivery from proposed search, analytical SQL,
conversation history, and Markdown answers. The
[integration design](database-access.md) defines the fixture boundary; its
[README](../../experiments/integration-poc/README.md) owns setup commands.

The sole game catalog is March 2025 cleaned CSV version 2 under
[ADR 002](../decisions/002-catalog-source.md). No March loader or complete
production schema is implemented. Root [schema](../../sql/schema.sql),
[seed](../../sql/seed.sql), and [query](../../sql/queries.sql) files remain
placeholders. Source measurements do not establish loaded database contents.
DLC relationships and analytics are deferred under
[ADR 003](../decisions/003-defer-dlc.md). Preserve the original proposal and ER
source as historical records.

## Design documents

| Document | What it owns |
| --- | --- |
| [Chat application](chat-application.md) | Request flow, API/UI behavior, tools, execution limits, settings, generated types, and delivery. |
| [Integration and database access](database-access.md) | Synthetic fixture, restricted access, migration rehearsal, and verification boundaries. |
| [Catalog import](catalog-import.md) | March field mappings, loader failures, joins, and first-import validation. |
| [Metrics](metrics.md) | Snapshot and monthly measurements, keys, source evidence, and missing-value semantics. |
| [Price/review comparison](price-review-comparison.md) | Initial snapshot comparison and limits of historical claims. |
| [DLC scope](dlc-scope.md) | Deferred capabilities, model changes, and implementation boundaries. |
| [Frontend analysis](frontend-analysis.md) | Knip scope, reviewed exceptions, and advisory React Doctor use. |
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

## Decision tracking

Issues contain discussion and follow-up work; consult their current state on
GitHub. A recorded choice does not establish implementation. ADRs own rationale
and decision history; designs own detailed behavior and validation.

| Decision | Issue |
| --- | --- |
| March 2025 catalog — [ADR 002](../decisions/002-catalog-source.md), [import design](catalog-import.md) | [#35](https://github.com/farisabujolban/lootern/issues/35) |
| Unmatched player-data AppIDs | [#36](https://github.com/farisabujolban/lootern/issues/36) |
| Snapshot metrics and monthly player statistics, [design](metrics.md) and [ADR 001](../decisions/001-metrics-model.md) | [#37](https://github.com/farisabujolban/lootern/issues/37) |
| Accepted DLC deferral, [ADR 003](../decisions/003-defer-dlc.md) and [design](dlc-scope.md) | [#38](https://github.com/farisabujolban/lootern/issues/38) |
| Initial price/review snapshot comparison, [design](price-review-comparison.md) | [#39](https://github.com/farisabujolban/lootern/issues/39) |
| Ranking, similarity, and free-to-play definitions | [#40](https://github.com/farisabujolban/lootern/issues/40) |
| Python framework and agent orchestration | [#41](https://github.com/farisabujolban/lootern/issues/41) |
| Agent tool contracts and execution limits | [#42](https://github.com/farisabujolban/lootern/issues/42) |
| Restricted application database role | [#43](https://github.com/farisabujolban/lootern/issues/43) |
| Review enforcement and branch protection | [#44](https://github.com/farisabujolban/lootern/issues/44) |

The [database implementation milestone](https://github.com/farisabujolban/lootern/milestone/1)
tracks schema, data, and query work for the October 23 demonstration. Finalize
March mappings and keys before loading real data. Later agent/tool decisions
do not block independent database work.

## Documentation ownership

ADRs preserve decisions and their rationale. Designs describe detailed behavior,
implementation boundaries, source evidence, and validation. READMEs provide
navigation and setup. Keep task plans and routine verification in issues or PRs.
[Documentation conventions](../../README.md#documentation-conventions) define
allowed Markdown locations and the `pnpm docs:check` command.
