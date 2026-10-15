# Minimal integration proof of concept

Prove one complete request through React, FastAPI, a real LangChain/Gemini agent, one schema lookup tool, Psycopg 3, and PostgreSQL. Alembic creates and evolves a small disposable fixture schema. One made-up Game row is sufficient.

The proof of concept ends when a browser question causes the agent to call `get_database_schema()` and display an answer based on actual database metadata. The implementation is now available in the actual repository on `codex/minimal-integration-poc`. See the [startup instructions](../../experiments/integration-poc/README.md) and [local verification results](../../experiments/integration-poc/verification.md). This design replaces the broader fixture/search plan with the minimum needed to verify the full pipeline.

## Scope and team boundary

This work covers integration infrastructure. Teammates continue the production schema, March mappings/imports, analytical queries, and reports. Do not replace their root SQL assets with the fixture schema.

Merged [PR #46](https://github.com/farisabujolban/lootern/pull/46) selects March 2025 CSV version 2 as the sole catalog. This experiment imports none of it. The original [PR #47 diagram](https://github.com/farisabujolban/lootern/blob/e2b0b2b07d59f82dfa95b0d72f7c5b3e742ad143/docs/diagrams/er-diagram-original.mmd) supplies the Game and HasDLC concepts; this fixture implements only that small subset. It does not finalize the team's relational design.

The scope is:

- One Game row with an invented identifier and title.
- One empty HasDLC table for the migration rehearsal.
- One agent tool, `get_database_schema()`.
- One chat endpoint with typed request and response models.
- One React screen with a message field, send button, and answer/error display.
- Minimal pnpm workspace and Turborepo task coordination, with uv managing the root Python environment.

Search, analytical SQL tools, joins/aggregates, the complete original schema, conversation history, client generation, broad fixture coverage, pooling, and public hosting are deferred. The real agent is part of this proof of concept; deterministic substitutes are used only in tests. Container delivery now also proves that the same pipeline runs from one built application image under ADR 010.

## Build sequence

| Step | Work | Evidence |
| --- | --- | --- |
| 1 | Establish the minimal pnpm/Turborepo workspace and root uv environment; set up Alembic with Psycopg. | Locked installs work and the initial migration creates the disposable fixture. |
| 2 | Insert one synthetic Game row and perform one parameterized Psycopg read. | The expected row returns. |
| 3 | Apply a successor migration dropping the empty HasDLC table. | Revision advances, Game remains, and its row survives. |
| 4 | Implement and register the schema tool with the real agent. | A schema question triggers the tool and returns an answer grounded in its metadata. |
| 5 | Add FastAPI, typed models, and OpenAPI. | The same agent request works through Swagger UI. |
| 6 | Add the minimal React screen. | The browser completes the same request through every component. |
| 7 | Build the app image and run it beside the isolated PostgreSQL service. | The same live browser request succeeds, and replacing only the app preserves the fixture database. |

ADR 009 migration setup comes first, with Psycopg installed as its driver dependency. ADR 004 application access follows immediately. Keep reviews small, but consider the MVP complete only after the real browser-to-agent-to-database request passes.

## Repository tooling and dependencies

Follow [ADR 008](../decisions/008-use-pnpm-uv-turborepo.md) with `apps/api/` and `apps/web/`, root `package.json`, `pnpm-workspace.yaml`, `pnpm-lock.yaml`, and `turbo.json`. Each app has a unique private package manifest, following [Turborepo's workspace structure](https://turborepo.dev/docs/crafting-your-repository/structuring-a-repository). Keep this setup limited to the two apps; no shared packages are needed.

uv owns Python dependencies in the existing root `pyproject.toml` and `uv.lock`, and installs them into root `.venv`. This includes LangChain, its Gemini integration, FastAPI, the server, Psycopg, Alembic, and migration-only SQLAlchemy. Python test tools belong in the development dependency group. Commit metadata and lockfiles, not `.venv`.

pnpm owns frontend dependencies and Turborepo. The API's `package.json` supplies task scripts that invoke uv with the root project and explicit API import paths; it lists no Python libraries as JavaScript dependencies. Pin supported Node, pnpm, and Turborepo versions during implementation.

Provide root `pnpm dev`, `pnpm build`, `pnpm check`, and `pnpm test` commands. Turborepo dispatches the app scripts: development starts Vite and FastAPI; build produces the web assets; check runs the existing Python checks and frontend type checks; test runs the focused proof-of-concept checks. There is no artificial Python build task. This follows [Turborepo task configuration](https://turborepo.dev/docs/crafting-your-repository/configuring-tasks).

Development tasks are persistent and uncached. Initially leave build, checks, and tests uncached too, avoiding cache configuration work in this MVP. Live database/provider checks must execute each time. Backend settings are passed only to backend tasks and never exposed as frontend build variables. Migration and seed commands remain explicit maintenance actions outside `dev` and application startup.

Verify that task scripts select root `.venv`, both development servers start and stop together, and a clean locked install can build the frontend and run the API.

### Platform scope

Implement and verify the proof of concept on macOS first. Windows-specific setup and verification are deferred. Docker Desktop on Windows can run the same Linux PostgreSQL container through its [WSL 2 backend](https://docs.docker.com/desktop/features/wsl/); teammates do not need to share one host operating system.

Windows portability is not an MVP acceptance requirement. Use the agreed uv and pnpm workflow; `uv run` already avoids manually selecting virtual-environment executables. Use Bash maintenance scripts if they are the simplest implementation on macOS, without adding portability wrappers. A later Windows teammate can try the project inside WSL 2 with its Linux toolchains and address issues found by a smoke test. Add no Windows test matrix or separate Windows container images to this MVP.

## Disposable schema and migration

Use a dedicated proof-of-concept database and `poc` namespace, with a separate Alembic configuration/history under `experiments/integration-poc/`. Verify the target database identity before maintenance writes. Never reset or reuse a teammate's database volume.

The initial revision creates:

| Table | Minimal definition |
| --- | --- |
| `poc.game` | `game_id BIGINT PRIMARY KEY` and `title TEXT NOT NULL`. |
| `poc.has_dlc` | `base_game_id` and `dlc_game_id`, a composite primary key, Game foreign keys, and a check against self-links. |

Seed only one row, for example an explicitly synthetic title `Fixture Game`. HasDLC stays empty, so no additional games or invented relationships are needed. Seed loading is explicit and repeatable, not part of API startup.

The second revision drops only HasDLC, rehearsing the structural effect of [the separately tracked DLC scope question](https://github.com/farisabujolban/lootern/issues/38). This tests DDL and revision ordering; it does not test recovery of populated DLC relationships. Apply migration SQL and revision tracking transactionally. A repeat upgrade is a no-op, and a failed upgrade must not record success.

Write SQL directly in immutable Alembic revisions as selected by [ADR 009](../decisions/009-use-alembic-sql-migrations.md). No ORM models or autogeneration are needed. Reject unsupported downgrades explicitly. Recreate only the disposable fixture for an earlier-state rehearsal. Production migrations and recovery plans remain separate work.

## Database access and the single tool

Migration connectivity uses a synchronous SQLAlchemy engine with Psycopg. Application tools use Psycopg directly, following [ADR 004](../decisions/004-use-psycopg3.md). Configure separate maintenance and restricted-reader credentials explicitly. The application must never fall back to administrator credentials.

The one-time driver check reads the synthetic row using parameter binding. It is an integration check, not another agent tool. Schema lookup reads metadata, so its answer will describe the table structure rather than return the made-up row.

`get_database_schema()` takes no arguments. Reviewed SQL inspects only permitted `poc` tables and returns their names, columns, types, primary keys, and foreign keys. Exclude Alembic's version table, other namespaces, sample rows, and credentials. Return a typed result with the explicit limitation that this is a synthetic fixture schema.

Open and close an async connection per invocation, use a read-only transaction, and do not cache metadata. A direct tool check before and after migration should show HasDLC disappearing while Game remains.

Use bounded connection, statement, and request timeouts. Proposed starting values are 5 seconds for connection, 5 seconds for a statement, and 30 seconds for the whole agent request. These are review defaults, not measured service targets. Close resources on failures and cancellation. Do not add automatic retries or a pool.

Register only this tool in LangChain. For the demonstrated schema question, require one actual tool invocation before accepting the answer. Verify tool execution with a test spy or safe event record, rather than inferring it from plausible answer text. Bound the run to one schema-tool invocation and the model turns needed to request it and produce the answer. Select a supported Gemini model and pin compatible packages during implementation.

## Typed API and real request flow

Use the existing [chat design's](chat-application.md) `POST /api/chat` boundary. The minimal request is:

```json
{"message": "What tables and columns are available?", "history": []}
```

Define Pydantic request and response models. Require a nonblank message, propose a 4000-character limit, reject unknown fields, and accept only empty history for this stateless experiment. Success returns `request_id`, `answer`, and `limitations`. Errors use a consistent typed envelope.

FastAPI validates these models and generates OpenAPI, Swagger UI at `/docs`, and `/openapi.json`. Define validation, provider, database, and timeout errors in both runtime handling and response metadata. Use a small matching TypeScript contract in React and check it against OpenAPI in tests. Client generation is deferred. See [FastAPI request models](https://fastapi.tiangolo.com/tutorial/body/) and [response models](https://fastapi.tiangolo.com/tutorial/response-model/).

The complete request follows this path:

```mermaid
flowchart LR
    UI[React] -->|Typed chat request| API[FastAPI]
    API --> Agent[LangChain and Gemini]
    Agent --> Tool[get_database_schema]
    Tool --> Driver[Psycopg 3]
    Driver --> DB[(Disposable PostgreSQL)]
    API -->|Typed answer or error| UI
```

The agent requests schema metadata, the tool reads it, and the agent explains the returned structure. The answer includes the fixture limitation. React displays a pending state, then the answer or a useful error, with a visible synthetic-data label. No row-search feature or persistent conversation is required.

Use Vite for local frontend development and FastAPI for built assets. Run both development processes through the minimal Turborepo workflow above. Keep migrations and seed loading explicit and separate from application startup.

## Minimum acceptance checks and handoff

Run a focused set of checks:

1. Apply the initial revision, insert the one fixture row, and retrieve it through Psycopg.
2. Call the schema tool, apply the DLC-drop revision, call it again, and verify the Game row survives.
3. Verify an invalid API request returns the documented error and an unavailable database produces a failure rather than a successful invented answer.
4. Verify the restricted application login cannot write fixture data.
5. Send the schema question from Swagger UI and React through the real agent. Confirm one tool call and an answer matching actual metadata.

A deterministic model substitute can test error and contract handling without provider cost. The successful full-pipeline check must also run against the real configured provider. Record actual checks in the implementation PR; drafting this design establishes no passed runtime checks.

### Automated follow-up checks

The [development quality plan](development-quality.md#implementation-order)
extends this implemented fixture without broadening its data or tool scope.
Use its [test and startup criteria](development-quality.md#tests-and-built-startup)
to run the existing pytest suite in CI, add focused frontend tests, and verify
the built image. Routine CI uses deterministic provider substitutes; live
Gemini verification remains a separate explicit check.

Provision a disposable PostgreSQL instance with job-local owner and reader
credentials. The test owner must be able to create/drop the suite's temporary
databases; the application reader must remain unable to write. Setup,
migrations, grants, and seed loading are explicit test maintenance actions,
never application startup behavior. Fail on missing integration prerequisites
rather than reporting a pass from skipped database checks.

The [settings migration](development-quality.md#settings-migration) must preserve
root `.env`, fixture `.env`, then process-environment precedence, provider-key
fallback, database safety checks, and maintenance-only owner requirements.
Test those behaviors before changing the loader. Do not use developer secrets
or volumes for hosted tests or infer real-catalog readiness from `/health`.

Preserve production SQL, March inputs, and existing database volumes. When teammates supply the real schema, adapt the schema tool's permitted namespace and rerun the same integration request. Do not stamp a production database with the fixture history or promote the synthetic row into real data.

## Container delivery for the same experiment

[ADR 010](../decisions/010-containerize-built-application.md) is implemented by the root multi-stage Dockerfile and the `app` profile in the isolated experiment's Compose file. The image builds React with locked pnpm dependencies and prepares locked Python runtime dependencies with uv. Its final process is non-root Uvicorn serving the page, assets, and API from one origin, with no Node server.

The app uses `POC_DB_HOST=db` and port 5432 on the Compose network. Host development retains loopback and port 5443. Application settings require only the reader credential; maintenance calls require the owner credential separately. Container startup requires built assets and configured application settings. The `/health` probe checks these without calling Gemini or PostgreSQL.

Follow the [container startup instructions](../../experiments/integration-poc/README.md#run-the-built-application-in-docker). Fixture setup, migrations, and seeding remain explicit host actions. The normal project's Compose file, credentials, and volumes remain unchanged. Validate page/assets/OpenAPI, a live schema-tool request, non-root execution, absence of maintenance credentials and host data from the image, and preserved database identity/data after app replacement. Containerizing this fixture does not implement real catalog queries or production database delivery.
