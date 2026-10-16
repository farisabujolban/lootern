# Project Design

Lootern helps users explore Steam games through a Python web interface and an
LLM agent that retrieves PostgreSQL results. This page gives engineers reviewing the proposal and implementation
an overview of the architecture, current behavior, and remaining decisions.

## Intended request flow

User question → agent selects a database tool → backend retrieves PostgreSQL
results → agent explains the answer and coverage limitations. Schema lookup,
structured search, and analytical SQL are the proposed tools in the
[submitted proposal](proposal.md#proposed-tools). The backend must parameterize
search inputs and validate analytical SQL as read-only using a restricted role;
tool contracts and access controls remain #42/#43.

## Current decisions and implementation state

- The proposal specifies PostgreSQL and a Python web interface.
- The game catalog uses the March 2025 cleaned CSV, Kaggle version 2, as
  selected in [ADR 002](decisions/002-catalog-source.md). Fronkon JSON is
  excluded from the import and is not a fallback. The
  [catalog import design](design/catalog-import.md) defines planned parsing,
  failure handling, and first-import checks. No catalog loader is implemented.
- The prior Docker database setup is implemented, runtime-tested, and merged
  into `main`. The proposed Lootern project/volume naming update passed local
  runtime checks on October 11, 2026: default startup, authenticated connections,
  persistence across container recreation, and legacy-volume reattachment using
  a disposable database. Existing databases were preserved. See
  [the README](../README.md#verification) for the test scope and results.
- A [minimal integration proof of concept](design/database-access.md) connects
  React, FastAPI, a LangChain AI agent, one schema tool, Psycopg, and an isolated
  PostgreSQL fixture. [Setup](../experiments/integration-poc/README.md) and
  [verification](../experiments/integration-poc/verification.md) cover host
  development and one built FastAPI/React image. Production game SQL, imports,
  search, analytical SQL, and conversation history remain unimplemented.
- The submitted entity–relationship (ER) model is described in [the proposal](proposal.md#data-model-and-er-design). [ADR 001](decisions/001-metrics-model.md) and the [metrics design](design/metrics.md) separate catalog snapshots from monthly concurrent-player statistics. The full relational schema is not finalized; [schema.sql](../sql/schema.sql) is a placeholder.
- DLC relationships and DLC-focused analytics are deferred from the current
  implementation and database demonstration under accepted
  [ADR 003](decisions/003-defer-dlc.md). The [DLC scope design](design/dlc-scope.md)
  defines the model change and implementation boundaries. The original proposal
  and ER diagram remain historical records of the submitted scope.

## Application architecture and proof of concept

The records below document the framework and delivery choices for #41. The
[expanded chat design](design/chat-application.md) describes future behavior;
the [minimal integration design](design/database-access.md) defines the
implemented experiment. The proof of concept uses one synthetic Game row,
read-only schema inspection, and Gemini 3.5 Flash-Lite as the default. It does
not establish that the full application or production data model is complete.

| Record | Architectural choice |
| --- | --- |
| [ADR 004](decisions/004-use-psycopg3.md) | Psycopg 3 and explicit SQL. |
| [ADR 005](decisions/005-use-langchain.md) | LangChain for model/tool orchestration. |
| [ADR 006](decisions/006-use-fastapi.md) | FastAPI, typed chat/OpenAPI, and built assets. |
| [ADR 007](decisions/007-use-react-typescript-vite.md) | React, TypeScript, Vite, and selected shadcn/ui controls. |
| [ADR 008](decisions/008-use-pnpm-uv-turborepo.md) | One repository with pnpm, uv, and Turborepo. |
| [ADR 009](decisions/009-use-alembic-sql-migrations.md) | Alembic with handwritten SQL revisions. |
| [ADR 010](decisions/010-containerize-built-application.md) | One FastAPI/React image beside PostgreSQL. |

The fixture has its own migrations, restricted reader, and Compose volume.
Migrations and seed loading are explicit maintenance actions. The built app
runs through the isolated Compose `app` profile and receives only reader
credentials. Local developer commands, lockfiles, Tailwind styling, and frontend
lint/format checks are implemented. TypeScript strict checking is explicit in
the application and Vite configurations. Type-aware ESLint, React Hooks, and
JSX accessibility rules cover application and test files; tooling files have
separate Node.js handling. The chat uses shadcn/ui Button, Textarea,
ScrollArea, and Alert components with the existing green palette. The local
pre-push check runs frontend types, lint, and formatting checks, verifies
representative lint failures, then builds the static assets. Tailwind checks and Prettier class sorting remain
enabled. Backend unit and PostgreSQL integration tests run before pushing.
The integration runner creates an isolated temporary server with generated
credentials and separate maintenance/reader roles. Vitest tests the current
empty-history/plain-text UI behavior. The pre-push check also builds the production image and
checks page/assets, API documentation, validation, health, and required-startup
failures with dummy application credentials. These checks make no live provider
calls. See the [test commands](../README.md#application-tests-and-production-startup-checks)
and [verification record](../experiments/integration-poc/verification.md).
Python mypy checks cover application contracts, settings, API/tool boundaries,
fixture maintenance, verification scripts, migrations, and tests. Deptry checks direct
dependency ownership, including optional catalog-analysis imports. Ruff adds
naming, complexity, and security checks with a limit of 10 and reviewed narrow
exceptions. Root task wrappers and the pre-push check use the same
configuration and verify representative failures locally. CI has one job for
Ruff lint/format and backend unit tests, triggered by PR updates or manual
dispatch. It uses provider substitutes and needs no PostgreSQL or Docker. See the
[Python check scope and commands](../README.md#python-environment-and-quality-checks).
Knip checks unused JavaScript/TypeScript code and workspace dependencies in the
local pre-push suite, with a disposable enforcement probe. A pinned React Doctor
command runs separately in advisory mode. The
[frontend analysis record](design/frontend-analysis.md) covers entry points,
reviewed removals, the uv exception, and the React Doctor assessment. Its initial
Fast Refresh warning overlapped an unused export; the cleaned scan has no
remaining diagnostics. CI keeps the existing Ruff and backend unit-test job.
Pydantic Settings now loads backend configuration from explicit root/fixture
paths with process overrides. It preserves provider-key fallback, model defaults,
port bounds, reader/maintenance separation, and the fixture database-name guard.
Settings representations and validation error text hide credentials. Dedicated
settings tests and the pre-push image checks cover development availability and
required built-startup failures. See [application settings](../README.md#application-settings)
and [backend configuration](design/chat-application.md#backend-configuration-and-validation),
under ADRs 006, 008, and 010.
Application coverage reporting and Vulture now run in the local pre-push suite.
The coverage task runs the existing backend/frontend tests once with the disposable
PostgreSQL fixture. Reports include unimported application files and have no
percentage threshold. Vulture checks Python application, maintenance, migration,
and test code with reviewed explicit framework exceptions. The
[coverage and Python analysis record](design/coverage-and-unused-python.md)
documents scope, reports, findings, and measured gaps. The frontend now consumes
committed OpenAPI types from openapi-typescript 7.13.0, with credential-free
export and drift checking before package checks. Runtime JSON validation
remains in the fetch module. The backend enforces a rolling per-IP chat quota,
a bounded client table, and two concurrent runs per process by default.
The [chat design](design/chat-application.md#generated-frontend-types-and-validation)
defines generation, rejection responses, proxy trust, single-instance limits,
and the separate missing request-body byte-limit follow-up. CI retains Ruff
and backend unit tests.
Production tool policy and grants remain #42/#43; the original submitted data-scope questions remain independent.

## Decision tracking

Issues track unresolved work. Architecture Decision Records (ADRs) explain
the choices and their lasting rationale. ADR 001 records the initial metrics
contract, ADR 002 records the catalog choice,
and ADR 003 records the accepted DLC deferral;
other unresolved behavior remains in the linked issues. A recorded decision
does not establish implementation; current behavior is described above.

| Decision | Issue |
| --- | --- |
| March 2025 catalog — [ADR 002](decisions/002-catalog-source.md), [import design](design/catalog-import.md) | [#35](https://github.com/farisabujolban/lootern/issues/35) |
| Unmatched player-data AppIDs | [#36](https://github.com/farisabujolban/lootern/issues/36) |
| Snapshot metrics and monthly player statistics, [design](design/metrics.md) and [ADR 001](decisions/001-metrics-model.md) | [#37](https://github.com/farisabujolban/lootern/issues/37) |
| Accepted DLC deferral, [ADR 003](decisions/003-defer-dlc.md) and [design](design/dlc-scope.md) | [#38](https://github.com/farisabujolban/lootern/issues/38) |
| Initial price/review snapshot comparison, [design](design/price-review-comparison.md) | [#39](https://github.com/farisabujolban/lootern/issues/39) |
| Ranking, similarity, and free-to-play definitions | [#40](https://github.com/farisabujolban/lootern/issues/40) |
| Python framework and agent orchestration | [#41](https://github.com/farisabujolban/lootern/issues/41) |
| Agent tool contracts and execution limits | [#42](https://github.com/farisabujolban/lootern/issues/42) |
| Restricted application database role | [#43](https://github.com/farisabujolban/lootern/issues/43) |
| Review enforcement and branch protection | [#44](https://github.com/farisabujolban/lootern/issues/44) |

[March catalog evidence](catalog-selection.md) and the
[import design](design/catalog-import.md) guide the selected source's mappings
and coverage. [Dataset inspection](dataset-inspection.md) preserves the earlier
2019 catalog and monthly-source findings; its catalog mappings are historical.
The database demonstration needs schema definitions, inserted data, SQL demonstrations, and a
report. Finalize March field mappings and keys before implementing loaders and queries;
implement and verify them in PostgreSQL. Later web/agent choices do not block
that database work. No complete schema or loaded application is implied here.

The schema, data, and query implementation tasks are tracked in the
[Database implementation milestone](https://github.com/farisabujolban/lootern/milestone/1).
Keep the proposal as the record of submitted scope.

## Documentation structure

- `docs/design.md`: architecture, implementation status, and decision index.
- `docs/design/`: implementation contracts and source verification.
- `docs/decisions/`: rationale, alternatives, consequences, and revisit conditions.
- `docs/diagrams/`: original and revised diagram sources and comparisons.

Link specifications and ADRs without duplicating them. Preserve the submitted
proposal as the scope record; distinguish decisions from implemented behavior
and link successor ADRs when decisions are replaced.
