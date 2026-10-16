# Minimal integration proof of concept

The implemented fixture connects React, FastAPI, a LangChain AI agent, one
schema lookup tool, Psycopg 3, and PostgreSQL. Alembic creates and evolves a
small disposable schema containing one synthetic Game row.

A schema question calls `get_database_schema()` and displays an answer based on
actual database metadata. The implementation is merged into `main`. Follow the
[startup instructions](../../experiments/integration-poc/README.md); the
[chat design](chat-application.md) owns the evolving API, request admission,
settings, generated types, and broader application requirements.

## Scope and team boundary

This work covers integration infrastructure. Teammates continue the production schema, March mappings/imports, analytical queries, and reports. Do not replace their root SQL assets with the fixture schema.

Merged [PR #46](https://github.com/farisabujolban/lootern/pull/46) selects March 2025 CSV version 2 as the sole catalog. This experiment imports none of it. The original [PR #47 diagram](https://github.com/farisabujolban/lootern/blob/e2b0b2b07d59f82dfa95b0d72f7c5b3e742ad143/docs/diagrams/er-diagram-original.mmd) supplies the Game and HasDLC concepts; this fixture implements only that small subset. It does not finalize the team's relational design.

The scope is:

- One Game row with an invented identifier and title.
- An initial empty HasDLC table, removed by the second migration rehearsal.
- One agent tool, `get_database_schema()`.
- One chat endpoint with typed request and response models.
- One React screen with a message field, send button, and answer/error display.
- Minimal pnpm workspace and Turborepo task coordination, with uv managing the root Python environment.

Search, analytical SQL tools, joins/aggregates, the complete original schema, conversation history, a generated client SDK, broad fixture coverage, pooling, and public hosting are deferred. The real agent is part of this proof of concept; deterministic substitutes are used only in tests. Container delivery now also proves that the same pipeline runs from one built application image under ADR 010.

## Repository tooling and dependencies

Use the [shared application workflow](chat-application.md#repository-and-development-workflow)
and [ADR 008](../decisions/008-use-pnpm-uv-turborepo.md) for workspace structure,
dependency ownership, task wrappers, and caching. Follow the
[fixture README](../../experiments/integration-poc/README.md) for locked installs
and startup commands. Fixture migration and seed tasks remain explicit
maintenance actions outside application startup.

### Platform scope

The recorded local checks used macOS, with Linux/ARM64 application images.
Windows-specific setup and verification remain deferred. Docker Desktop on Windows can run the same Linux PostgreSQL container through its [WSL 2 backend](https://docs.docker.com/desktop/features/wsl/); teammates do not need to share one host operating system.

Windows portability is not an MVP acceptance requirement. Use the agreed uv and pnpm workflow; `uv run` already avoids manually selecting virtual-environment executables. Use Bash maintenance scripts if they are the simplest implementation on macOS, without adding portability wrappers. A later Windows teammate can try the project inside WSL 2 with its Linux toolchains and address issues found by a smoke test. Add no Windows test matrix or separate Windows container images to this MVP.

## Disposable schema and migration

Use a dedicated proof-of-concept database and `poc` namespace, with a separate Alembic configuration/history under `experiments/integration-poc/`. Verify the target database identity before maintenance writes. Never reset or reuse a teammate's database volume.

The initial revision creates:

| Table | Minimal definition |
| --- | --- |
| `poc.game` | `game_id BIGINT PRIMARY KEY` and `title TEXT NOT NULL`. |
| `poc.has_dlc` | `base_game_id` and `dlc_game_id`, a composite primary key, Game foreign keys, and a check against self-links. |

Seed only the explicitly synthetic `Fixture Game` row. HasDLC remains empty
until its removal, so no invented relationships are needed. Seed loading is explicit and repeatable, not part of API startup.

The second revision drops only HasDLC, rehearsing the structural effect of [the separately tracked DLC scope question](https://github.com/farisabujolban/lootern/issues/38). This tests DDL and revision ordering; it does not test recovery of populated DLC relationships. Apply migration SQL and revision tracking transactionally. A repeat upgrade is a no-op, and a failed upgrade must not record success.

Write SQL directly in immutable Alembic revisions as selected by [ADR 009](../decisions/009-use-alembic-sql-migrations.md). No ORM models or autogeneration are needed. Reject unsupported downgrades explicitly. Recreate only the disposable fixture for an earlier-state rehearsal. Production migrations and recovery plans remain separate work.

## Database access and the single tool

Migration connectivity uses a synchronous SQLAlchemy engine with Psycopg. Application tools use Psycopg directly, following [ADR 004](../decisions/004-use-psycopg3.md). Configure separate maintenance and restricted-reader credentials explicitly. The application must never fall back to administrator credentials.

The one-time driver check reads the synthetic row using parameter binding. It is an integration check, not another agent tool. Schema lookup reads metadata, so its answer will describe the table structure rather than return the made-up row.

`get_database_schema()` takes no arguments. Reviewed SQL inspects only permitted `poc` tables and returns their names, columns, types, primary keys, and foreign keys. Exclude Alembic's version table, other namespaces, sample rows, and credentials. Return a typed result with the explicit limitation that this is a synthetic fixture schema.

Open and close an async connection per invocation, use a read-only transaction, and do not cache metadata. A direct tool check before and after migration should show HasDLC disappearing while Game remains.

Use bounded connection, statement, and request timeouts. The fixture implements 5 seconds for connection, 5 seconds for a statement,
and 30 seconds for the agent request. These bounds are not measured service targets. Close resources on failures and cancellation. Do not add automatic retries or a pool.

Register only this tool in LangChain. For the demonstrated schema question, require one actual tool invocation before accepting the answer. Verify tool execution with a test spy or safe event record, rather than inferring it from plausible answer text. Bound the run to one schema-tool invocation and the model turns needed to request it and produce the answer. The configured model default is defined in settings and can be overridden;
[application settings](../../README.md#application-settings) owns its setup.

## Typed API and real request flow

The fixture implements the empty-history, plain-text subset of the
[chat contract](chat-application.md#proposed-chat-contract-and-conversation-state).
The [implemented type contract](chat-application.md#generated-frontend-types-and-validation)
defines request validation and generated request/response types; the frontend
retains runtime JSON validation. The
[admission design](chat-application.md#implemented-chat-request-admission)
defines request rejection and resource limits. For a runnable schema request,
use the [fixture README](../../experiments/integration-poc/README.md#start-and-try-the-pipeline).

The complete request follows this path:

```mermaid
flowchart LR
    UI[React] -->|Typed chat request| API[FastAPI]
    API --> Agent[LangChain and AI]
    Agent --> Tool[get_database_schema]
    Tool --> Driver[Psycopg 3]
    Driver --> DB[(Disposable PostgreSQL)]
    API -->|Typed answer or error| UI
```

The agent requests schema metadata, the tool reads it, and the agent explains the returned structure. The answer includes the fixture limitation. React displays a pending state, then the answer or a useful error, with a visible synthetic-data label. No row-search feature or persistent conversation is required.

## Minimum acceptance checks and handoff

Run a focused set of checks:

1. Apply the initial revision, insert the one fixture row, and retrieve it through Psycopg.
2. Call the schema tool, apply the DLC-drop revision, call it again, and verify the Game row survives.
3. Verify an invalid API request returns the documented error and an unavailable database produces a failure rather than a successful invented answer.
4. Verify the restricted application login cannot write fixture data.
5. Send the schema question from Swagger UI and React through the real agent. Confirm one tool call and an answer matching actual metadata.

Automated integration tests use the registered `integration` marker and create
uniquely named test databases. They apply both migrations, preserve the synthetic
row, verify failed-migration rollback and reader write denial, and exercise the
LangChain/schema-tool/API path with a deterministic model. Role checks verify
that only maintenance has CREATEDB and neither test role is a superuser. Missing
fixture setup fails tests rather than skipping them.

A deterministic model substitute can test error and contract handling without provider cost. The successful full-pipeline check must also run against the real configured provider. Record actual checks in the implementation PR; drafting this design establishes no passed runtime checks.

Preserve production SQL, March inputs, and existing database volumes. When teammates supply the real schema, adapt the schema tool's permitted namespace and rerun the same integration request. Do not stamp a production database with the fixture history or promote the synthetic row into real data.

## Container delivery for the same experiment

The fixture applies the [shared container design](chat-application.md#container-delivery)
under [ADR 010](../decisions/010-containerize-built-application.md), using the
isolated Compose file's `app` profile. Follow the
[container startup instructions](../../experiments/integration-poc/README.md#run-the-built-application-in-docker)
for networking, runtime settings, and explicit fixture preparation.

The fixture-specific acceptance check replaces only the app, then verifies the
same database identity, revision, synthetic row, and reader permissions. Check
page/assets/OpenAPI and a live schema-tool request, non-root execution, and
absence of maintenance credentials and host data from the image. Preserve the
normal project's Compose configuration, credentials, and volumes. This delivers
the synthetic fixture without implementing production catalog queries.

## Verification boundaries and historical evidence

The [current test commands](../../README.md#application-tests-and-production-startup-checks)
separate backend/frontend behavior tests, isolated PostgreSQL integration tests,
production-image startup checks, and opt-in live requests. The root README also
owns [the local and CI verification workflow](../../README.md#git-hooks-and-commit-messages).
Pydantic Settings has replaced the original dataclass loader. Current code and
configuration determine behavior, not old test counts or environment inventories.

The [dated verification record](https://github.com/farisabujolban/lootern/blob/0f0c7b205b25d33c659298deb84c66e5c1d7e54a/experiments/integration-poc/verification.md)
preserves the October 13 through October 16 checks, commands, platforms,
provider observations, and limitations. In particular:

- October 13 and 14 browser/Swagger checks exercised the real provider and one
  schema-tool call. Provider availability and timings describe those runs only.
- October 14 container checks used Linux/ARM64 and confirmed non-root serving,
  reader-only credentials, and fixture persistence after app replacement.
- Later deterministic tests used provider substitutes and disposable databases.
  The temporary broader hosted CI checks were later replaced by minimal CI.

The record does not establish Windows/WSL support, Linux/AMD64 runtime checks,
public deployment, current provider availability, or real-catalog tool behavior.
This documentation cleanup does not rerun or refresh historical runtime evidence.
Record new verification results in the relevant PR, identifying the tested
commit, commands, platform, live-provider use, and any untested boundaries.
