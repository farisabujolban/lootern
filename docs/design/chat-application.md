# Chat application design

Lootern lets users search, compare, and analyze Steam games through one chat
page. This design connects the React interface, FastAPI endpoint, LangChain
agent, and PostgreSQL tools. It also defines how shadcn/ui, pnpm, uv, and
Turborepo fit into development and delivery.

Project overview: [Design index](../design.md).
Technology rationale: [Psycopg 3](../decisions/004-use-psycopg3.md),
[LangChain](../decisions/005-use-langchain.md),
[FastAPI](../decisions/006-use-fastapi.md),
[React and shadcn/ui](../decisions/007-use-react-typescript-vite.md),
[repository tooling](../decisions/008-use-pnpm-uv-turborepo.md),
[Alembic migrations](../decisions/009-use-alembic-sql-migrations.md), and
[container delivery](../decisions/010-containerize-built-application.md).

## Scope and current behavior

The [application proposal](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/docs/proposal.md#application-and-users)
describes natural-language game discovery, comparisons, player statistics,
and similarity using genres and tags. These functions share the chat entry
point. Database tools are internal Python functions, not public endpoints.

The [minimal integration proof of concept](database-access.md) now connects
React, FastAPI, LangChain/Gemini, Psycopg, and an isolated PostgreSQL fixture.
It implements schema inspection, typed requests, fixture migrations, and the
pnpm/uv/Turborepo workflow. Its [verification report](../../experiments/integration-poc/verification.md)
records local checks. It accepts empty history and returns plain-text answers.
The chat page uses Tailwind CSS through Vite and selected shadcn/ui Button,
Textarea, ScrollArea, and Alert components. Its checks validate utility classes
and formatting, including class lists in `cn()` and `cva()`.

This document describes the expanded application. Search, analytical SQL,
conversation history, and Markdown answers remain implementation work.
The fixture now also runs in one FastAPI/React image under
ADR 010; production database setup and full application delivery remain future work. Production SQL is still a
placeholder and no March loader exists. Proposed contracts and limits below
must not be confused with the narrower proof-of-concept behavior.

The initial design covers one chat page, read-only database analysis,
browser-memory conversation history, and local startup. Separate game pages,
accounts, durable chat storage, streamed responses, remote task caching, and
public-hosting infrastructure are outside the initial scope. Authentication
and public access controls would need a design response before public exposure.

## Responsibilities and request flow

React owns visible messages, input, pending state, and error presentation.
FastAPI validates the HTTP contract and owns request lifetime. LangChain
coordinates model and tool exchanges. Application tools validate database
operations, and Psycopg communicates with PostgreSQL. Gemini is the initial
model integration; database and UI behavior do not depend on direct Gemini
SDK calls.

The model provider is outside the local application. It receives the
question, permitted history, tool descriptions, and bounded tool results.
Credentials remain on the backend.

```mermaid
flowchart LR
    Browser[React chat and shadcn/ui] -->|POST /api/chat| API[FastAPI]
    API --> Agent[LangChain agent]
    Agent <-->|Model requests and tool results| Model[Gemini provider]
    Agent --> Tools[Validated Python tools]
    Tools --> Driver[Psycopg 3]
    Driver --> DB[(PostgreSQL)]
    API -->|Answer or error| Browser
```

A representative comparison request proceeds as follows:

1. The user submits a question. React preserves the text, shows a pending
   state, and disables another send until this request finishes.
2. FastAPI validates the message and history, assigns a request identifier,
   and starts a new agent run with the configured limits.
3. The agent obtains the approved schema and uses search or analytical SQL
   to retrieve the relevant game data. Multiple tool calls may contribute
   to one answer.
4. Each database call validates its arguments, executes a bounded read under
   the application role, and closes its connection before returning.
5. The agent produces an answer grounded in those results, including missing
   values, incomplete coverage, or unsupported portions of the question.
6. FastAPI returns the response. React shows the answer or an error and
   re-enables input. An error is not displayed as a successful empty result.

Use asynchronous model and database interfaces in the proposed implementation
so waiting for external I/O does not block the API event loop. Start with
short-lived database connections per tool call so connections are not held
while waiting for the model; add pooling only if measured connection overhead
warrants it. Calls within one answer do not share a
database snapshot. Run imports as a separate maintenance activity rather than
promising consistent answers across concurrent data replacement.

## Proposed chat contract and conversation state

`GET /` serves the built chat page. `POST /api/chat` accepts JSON with
`message: string` and `history: Message[]`. A history message contains
`role: "user" | "assistant"` and `content: string`; history excludes the
current message. Reject additional fields and client-supplied system or tool
messages. Validate sizes, nonempty content, and complete user/assistant pairs.

The backend creates a new agent state for every request. Browser history
provides conversational context, but is untrusted input, including prior
assistant text. Backend-owned instructions and current tool results govern
the answer. Previous claims must not substitute for database evidence.

For success, return HTTP 200 with `request_id`, `answer`, and
`limitations: string[]`. The answer is bounded Markdown text. Limitations
describe such conditions as truncated results, missing measurements, and
unsupported analysis; they are not internal stack traces. Validate the final
agent response against this structure before returning it. Initially return
one completed response. Streaming could show progress earlier, but would
require a separate event contract for partial answers and failures.

For failures, return `request_id` and
`error: {code, message, retryable}`. Use consistent exception handlers so
framework validation errors follow the same error envelope. The proposed
mapping is:

| HTTP status | Application condition |
| --- | --- |
| 422 | Invalid message, history, or input bounds. |
| 429 | The application has reached its configured concurrent-run limit. |
| 502 | Model-provider failure or unusable final response. |
| 503 | Database or required service unavailable. |
| 504 | Request deadline reached. |
| 500 | Unexpected application failure, with a generic user message. |

Unsupported questions are successful explanatory answers when the agent can
identify the limitation. SQL rejection is a typed tool failure; it may permit
the agent to revise its query within the run limits. Exhausting those limits
returns `execution_limit` as a non-retryable 502 response rather than a
fabricated answer.

History stays in browser memory and disappears on refresh or reset. Send
only the most recent complete turns within the history bounds. Label this
limited context in the interface; resetting a chat also clears the history
sent to the API. Store neither conversations nor agent checkpoints on the
server in the initial version.

Browser-managed history avoids a session store and retention/deletion workflow,
accepting that the client can alter history and that refresh loses context.
Server-owned sessions would provide authoritative stored history and support
cross-device continuity, at the cost of storage, session access controls, and
retention rules. Revisit when those capabilities become requirements.

There is no automatic request replay. On failure, preserve the user's text
for editing and manual retry; failed turns are excluded from subsequent
history. A network failure may occur after the server has started work.
Disconnect handling should cancel the run where supported, but cancellation
of a provider call is not guaranteed. The deadline must bound remaining work.
Manual retry can cause another provider charge even though database tools
are read-only.

### OpenAPI and interactive API documentation

Generate the OpenAPI specification from FastAPI routes and Pydantic input,
success, and error models. Use `/openapi.json` as the machine-readable
contract, with Swagger UI at `/docs` and ReDoc at `/redoc`, following
[FastAPI's built-in documentation support](https://fastapi.tiangolo.com/tutorial/first-steps/#openapi).
These support routes accompany the existing application entry points.

Give `/api/chat` a stable operation identifier, describe its fields and bounds,
and include representative request, answer, and failure examples. Explicitly
declare the HTTP 200 response and all errors in the mapping above through
[response metadata](https://fastapi.tiangolo.com/advanced/additional-responses/).
The documented 422 schema must reflect the custom error envelope rather than
FastAPI's default validation response. Metadata describes failures; exception
handlers must still produce the specified responses at runtime.

Keep the specification generated from code. Do not maintain a second manual
schema beside the implementation. OpenAPI describes the HTTP boundary; SQL
permissions, agent grounding, and other behavioral rules still require tests.
Serve the documentation routes independently of frontend static-file handling.

A [generated TypeScript client](https://fastapi.tiangolo.com/advanced/generate-clients/)
could reduce duplicated API types. Initially retain the small frontend API
module, with contract checks. Revisit generation once the implemented schema
is stable; choosing a generator, pinning it, and wiring regeneration into
Turborepo would add a separate build obligation. The
[step 7 reassessment](coverage-and-unused-python.md#generated-typescript-reassessment)
compares types-only generation, a generated SDK, and the current module. It
retains the module while implemented history and error behavior still differ
from this expanded design. Any future generator needs reproducible schema
export, task ordering, and drift checks in the local pre-push suite, with
runtime response validation preserved.

## Tool contracts and database boundary

Use validated Python input models and one tool-result envelope. Success
contains `data` and `metadata`, including returned row count, truncation,
and applicable coverage limitations. Failure contains a stable code and a
safe message. Unexpected exceptions reach the API handler; known SQL-policy,
timeout, and query errors return typed tool failures.

| Tool | Inputs | Success behavior |
| --- | --- | --- |
| `get_database_schema()` | None | Approved tables, columns, types, keys, relationships, and documented analytical meanings from the implemented schema. |
| `search_games(keywords, filters)` | Optional keywords and a validated filter object | Parameterized SQL returns bounded game records with Steam AppIDs and relevant metadata. |
| `execute_sql(query)` | One SQL string | Validated analytical query returns column names, JSON-compatible rows, and truncation metadata. |

Define filter names, types, ordering, and combinations against the finalized
schema under [#42](https://github.com/farisabujolban/lootern/issues/42).
Reject unknown filters and sort keys. Bind values separately; map any dynamic
identifier or sort direction through application allowlists. Normalize SQL
NULL to JSON null, dates to ISO strings, and exact decimal values to strings.
Do not silently convert missing values to zero.

For generated SQL, require a PostgreSQL-aware parser and fail closed on
unsupported syntax. Permit one SELECT query, including approved read-only
CTEs, joins, and aggregations. Inspect nested statements and expressions;
reject data-modifying CTEs, multiple statements, SELECT INTO, row-locking
clauses, unapproved relations, and unapproved function calls. Restrict casts
and operators to approved types and implementations as well. A SELECT prefix
or keyword denylist alone is insufficient.

Execute accepted queries in a
[read-only transaction](https://www.postgresql.org/docs/current/sql-set-transaction.html)
with database-enforced statement timeout and a fixed search path. Read-only
transactions are another control, not proof that arbitrary functions are
safe. Under [#43](https://github.com/farisabujolban/lootern/issues/43), provision
a separate role with access only to approved application relations. Verify
its effective privileges, including inherited and PUBLIC grants, before
connecting the agent. Do not use Docker bootstrap credentials for these tools.

Bound result retrieval by rows and serialized bytes. Detect and label
truncation instead of presenting partial rows as the entire catalog. Query
aggregation should occur in PostgreSQL, rather than computing global totals
from a truncated list. Roll back failed transactions and release connections.

Schema and tool descriptions must match actual supported data. Apply the
adopted metrics, similarity, ranking, price/review, and DLC rules linked from
the design index. Pending data proposals do not establish available features.
Missing historical observations must yield an explicit limitation rather than
invented trends or a false zero.

## Proposed execution bounds

These defaults are starting configuration proposals, not measured service
targets. Verify them against representative questions before integration.
Backend enforcement is authoritative; frontend restrictions improve feedback.

| Boundary | Initial proposal |
| --- | --- |
| Current message | 4,000 characters. |
| History | At most 20 messages and 20,000 characters, preserving complete turns. |
| HTTP JSON body | 64 KiB, enforced before unbounded body parsing. |
| Agent tool calls | At most 8 per request, including rejected calls. |
| Database statement | 5 seconds, through PostgreSQL `statement_timeout`. |
| Tool result | At most 50 rows and 64 KiB serialized data. |
| Final answer | At most 16,000 characters, plus at most 10 limitations of 512 characters each. |
| Agent request | 60-second backend deadline; 70-second browser timeout. |
| Concurrent agent runs | 2 per backend process, with immediate rejection above capacity. |

Use the remaining request deadline for provider waits and tool execution.
Meter calls before dispatch; a framework recursion setting alone does not
define the application's tool budget. Disable hidden automatic provider
retries initially, and verify the integration obeys configured timeouts.
Limits must stop new work and trigger resource cleanup. PostgreSQL's
[statement timeout](https://www.postgresql.org/docs/current/runtime-config-client.html)
bounds database execution independently of browser behavior.

## React and shadcn/ui interface

Use selected [shadcn/ui component source](https://ui.shadcn.com/docs) within
`apps/web/src/components/ui/`, with its
[Vite and Tailwind integration](https://ui.shadcn.com/docs/installation/vite).
Build the conversation, message rendering, and request state in
`src/components/chat/`. Initially use Button for send/reset/retry, Textarea
for input, ScrollArea for the conversation, and Alert for failures or context
limitations. A second shared UI package is unnecessary for one frontend.

The proof of concept now uses these four controls for submission, question
input, bounded answer scrolling, and failure/limitation messages. Shared source
is in `components/ui/`; `components/chat/` owns the question form and schema
answer layout. Limitations use a note role; failures retain the alert role.
The existing native textarea Enter/newline behavior and single-request state
are preserved. The expanded Enter-to-send, reset, retry, and history behavior
below remains future work.

Use an idle, pending, success, and failure state flow. Keep keyboard focus
predictable, provide an input label, announce progress and failures, and
support narrow screens. Preserve Enter/newline behavior explicitly: Enter
sends, Shift+Enter inserts a newline, and composition input must not trigger
an accidental send. Reset is disabled while a request is pending.

Render Markdown without raw HTML. Restrict link schemes and do not load
model-supplied remote images automatically. This prevents generated content
from introducing script execution or unexpected external requests. Keep
database and provider diagnostics out of the visible chat.

## Repository and development workflow

Implement the layout from ADR 008 without moving existing SQL or data assets:

```text
apps/
  web/
    src/components/{chat,ui}/
    src/App.tsx
    package.json
    components.json
    vite.config.ts
  api/
    app/{main,agent,tools,database}.py
    tests/
    package.json
sql/          # schema, seed, and example queries
migrations/   # Alembic environment and versioned SQL revisions
alembic.ini
scripts/      # data and repository scripts
data/         # existing ignored datasets
docs/
compose.yaml
Dockerfile
.dockerignore
pyproject.toml
uv.lock
package.json
pnpm-workspace.yaml
pnpm-lock.yaml
turbo.json
```

Keep Python metadata at the root. The API `package.json` contains only
private task wrappers; use explicit root-project selection and application
import paths when invoking [uv](https://docs.astral.sh/uv/concepts/projects/run/).
Verify command working directories rather than relying on import discovery.
Select compatible pinned Node, pnpm, and Turborepo versions during setup;
retain the existing Python version convention.

Implemented root commands are `pnpm dev`, `pnpm build`, `pnpm check`, and
`pnpm test`. They dispatch app scripts through Turborepo. The API's check
wrapper runs root Ruff, mypy, and deptry checks; its test wrapper runs backend
tests. Web scripts own TypeScript checks, frontend tests, and the Vite build.
The Python service has no synthetic JavaScript build step.
`pnpm knip` checks workspace dependencies and unused frontend code;
`pnpm knip:verify` checks representative failures. Both run in the local
pre-push suite. `pnpm react-doctor` is a separate advisory scan. The
[frontend analysis record](frontend-analysis.md) defines their scope, reviewed
findings, and upgrade checks under ADRs 007 and 008.
The [Python check instructions](../../README.md#python-environment-and-quality-checks)
record the checked scope and exceptions. The local pre-push check runs
these checks and disposable enforcement fixtures, application tests, frontend
builds, and production-image startup checks. CI has one job for Ruff lint/format
and backend unit tests on PR updates or manual dispatch, without a duplicate
push trigger. CI tests need no PostgreSQL or live provider calls.

The [security check instructions](../../README.md#security-checks) document
the implemented Gitleaks staged hook, full-history scan, and pip-audit command.
Pre-commit remains the sole hook coordinator. The pre-push suite runs staged
scanning, detection/redaction probes, full-history scanning, and the locked
Python dependency audit. The audit includes runtime dependencies, development
groups, and optional extras for the local Python/platform markers. Audit and
history results remain uncached. These checks require the pinned scanner, a
full Git checkout, and network access for advisories, and remain outside
application startup. CI retains Ruff lint/format and backend unit tests.

Development runs Vite and FastAPI as independent persistent tasks, with
`cache: false` and no dependency between their long-running `dev` tasks.
Vite forwards `/api` to FastAPI. The developer starts PostgreSQL separately;
application startup must not reset volumes or apply schema/seeds automatically.

For built delivery, Vite writes `apps/web/dist/`. FastAPI resolves that path
independently of the launch directory and serves `/` plus its assets. Missing
assets should produce a clear startup failure. API routes keep their JSON
behavior rather than falling back to frontend HTML. Deliver the built version
through the application image described below. The API start wrapper can
still run built assets locally for debugging; neither path needs a Vite server.

Initially leave checks and tests uncached. Enable local web-build caching
only after verifying source/configuration inputs, build-time environment,
and `dist/**` outputs. Python, database, and live-provider tasks remain
uncached. Remote caching is not part of this delivery.

### Backend configuration and validation

Backend configuration uses separate application database credentials and a
provider key. The fixture implementation uses Pydantic Settings with explicit
repository paths. It merges root `.env`, fixture `.env`, then process environment,
including empty overrides, before choosing a nonempty `GOOGLE_API_KEY` ahead of
`GEMINI_API_KEY`. This preserves Google-key priority across different sources.
Empty host/model values use their defaults, while empty or valueless ports fail.
The port must be an integer from 1 to 65535. Reader credentials are required;
owner credentials remain a separate maintenance requirement. Connections retain
the fixture database-name safety check.

Settings use secret fields, omit credentials from representations, and hide
input values in validation error text. Importing the backend loads no settings.
Development startup can expose API docs with unavailable chat/health when
configuration is missing; required built startup fails for invalid settings,
missing provider credentials, or missing assets. Settings tests and the local
pre-push image checks verify these boundaries. The
[setup instructions](../../README.md#application-settings) document the defaults
and commands. Pydantic Settings is a direct runtime dependency managed through
uv; python-dotenv remains transitive, with no direct application imports.

[Turborepo does not load environment files itself](https://turborepo.dev/docs/crafting-your-repository/using-environment-variables).
Pass required shell variables only to API tasks. Never put secrets in `VITE_*`
variables or expose backend environment files to the web build.

## Container delivery

[ADR 010](../decisions/010-containerize-built-application.md) selects one
application image plus the existing PostgreSQL service. Add a root Dockerfile
using the repository root as build context so both lockfiles and app manifests
are available. The proposed build separates frontend compilation, Python
dependency preparation, and the final runtime. It copies React's output to
the asset location FastAPI resolves, using compatible Python build/runtime
images for native dependencies.

Use locked pnpm and uv installs, with pinned tool and base-image versions.
Do not copy host `node_modules`, `.venv`, or `dist` into the image. Extend the
existing `.dockerignore` for these artifacts, task caches, Git metadata,
environment files, and datasets. The final image needs the application and
Python runtime dependencies, with no Node development server. Run Uvicorn
as a non-root user without reload, bound to the container network interface.
Use one server worker initially so the per-process agent-run limit retains
its documented meaning.

Add an `app` service to Compose alongside `db`. Preserve the existing project
identity, database configuration, volume, and host port mapping. Publish the
application on a loopback host address by default. Inside Compose, use
`db:5432` for database access; the host development and migration workflow
uses the existing loopback mapping instead. Supply the restricted application
connection and provider configuration at runtime, without copying the host
environment file into the image or supplying migration credentials to `app`.

Reuse the database health check for Compose's startup readiness condition.
It establishes server readiness, not schema or role readiness. Application
startup verifies required configuration and bundled assets. A lightweight
application probe must not call the model provider. Verify database permissions
and revision readiness through separate setup checks, and retain the specified
failure responses if the database later becomes unavailable.

The built application starts through Compose after explicit database setup.
`pnpm dev` remains the host development workflow, and `pnpm db:migrate` remains
the explicit host uv maintenance command. No migration or seed script runs
from the application container entry point. Replacing the application image
must not recreate or reset the database volume. Exact ports, probe command,
and image packaging details must be verified during implementation.

## Schema migrations

[ADR 009](../decisions/009-use-alembic-sql-migrations.md) selects Alembic for
handwritten SQL revisions. Place the environment and revision files in root
`migrations/`, with root configuration and dependencies managed through uv.
SQLAlchemy supplies the synchronous migration connection using Psycopg 3;
application tools continue to use Psycopg directly.

Versioned revisions own schema change history. The initial revision must
contain stable SQL rather than importing a mutable `sql/schema.sql` file.
Preserve that file as a consolidated schema snapshot, generated or checked
against a clean database upgraded to the current revision. A separate empty
database can validate the snapshot. The normal setup applies migrations
before running seed inserts; it does not apply both schema creation paths.

Provide an explicit `pnpm db:migrate` maintenance entry point that invokes
Alembic through uv with the root configuration and migration paths. It remains
uncached and independent of `dev`, `build`, and application startup. Load
migration-authorized credentials separately from the read-only application
credentials. Run one migrator at a time for each target database, and verify
the application role's grants after changes to permitted objects.

Retain applied revisions unchanged. Resolve competing revision heads before
delivery. Test an upgrade with existing rows as well as creation on an empty
database, and ensure a repeat upgrade at the current revision makes no changes.
Compare the consolidated schema snapshot with the migration result using
normalized schema objects rather than raw dump text alone.

Inspect existing database state before applying the initial revision. If data
already exists, establish a separately validated baseline; version stamping
alone does not establish schema equivalence. Destructive migrations need a
backup/restore or forward-repair plan. A downgrade must fail explicitly when
safe reversal is unsupported, and must never be described as recovering
deleted data.

## Validation, delivery, and recovery

The implementation must establish these outcomes; none is reported as passed
by publishing this document.

| Requirement | Verification |
| --- | --- |
| Grounded supported answers | Compare search, comparison, aggregation, and multi-tool answers against known SQL results; verify missing-data and unsupported-scope explanations. |
| Explicit chat contract | Exercise valid input, malformed JSON/history, size bounds, typed success/errors, and separation of concurrent conversations. |
| Accurate OpenAPI documentation | Inspect the generated chat operation and model references; verify request bounds, success schema, and every documented error status, including custom 422. Check `/docs`, `/redoc`, and `/openapi.json` alongside built frontend serving. |
| Safe database execution | Allow required joins/CTEs/aggregations; reject writes, modifying CTEs, multi-statements, unsafe functions, and unapproved relations. Verify denials using the restricted role directly. |
| Bounded failure behavior | Simulate provider/database failures, statement timeouts, excessive tool calls, overload, and oversized results; verify cleanup, safe messages, and truncation. |
| Usable chat | Check pending/duplicate-send prevention, manual retry, reset/history, keyboard composition, focus, small screens, and unsafe Markdown. |
| Reproducible delivery | Fresh-checkout installs with both lockfiles, app checks, development proxy, clean process shutdown, and built assets served through FastAPI. |
| Container delivery | Build from a clean context, run through Compose, verify `/`, assets, OpenAPI routes, and chat behavior, then replace the app container and confirm database data remains. Check shutdown, runtime configuration, and exclusion of secrets/datasets from the image. |
| Reproducible schema upgrades | Apply migrations on an empty test database and upgrade a previous revision with representative rows; verify preserved data, repeat-run behavior, one revision head, effective role grants, and snapshot equivalence. |
| Correct task caching | Change web source/configuration and build-time values to verify invalidation; confirm Python and live integration tasks execute rather than replay cached success. |

Use a deterministic model substitute for contract and orchestration tests,
then opt-in live Gemini checks against known questions. Run database integration
tests against a separate test database; do not reset developer data.

Use Swagger UI for manual endpoint exploration and a representative request
against a running backend. Use
[pytest with FastAPI's TestClient](https://fastapi.tiangolo.com/tutorial/testing/)
for repeatable API assertions, with model/provider substitutes and configured
application lifespan. The API test wrapper runs these checks through uv and
Turborepo. Postman is optional if saved request collections, environment
switching, or scripted request sequences become useful; it is not a prerequisite
for this one chat API.

Logs record request identifier, duration, tool count, and safe error code. Do not
log prompts, full results, generated SQL, credentials, or provider payloads
by default. Use provider usage metrics when available to assess run cost.

Deliver in stages: establish the workspace and UI controls; finalize schema,
its initial migration, tool policy, and restricted-role setup; implement/test
tools; connect the agent/API; then verify the complete chat and built serving
path and implement/test container delivery. Mock results
can support early UI work but must not be presented as real database answers.
Update setup instructions with commands actually verified at each stage.

Application delivery runs separately from explicit schema migration. Preserve
the existing Docker volumes and original proposal. If application code fails
validation, retain the prior working application and restore matching
frontend/backend code and lockfiles together only when compatible with the
database revision. For container delivery, retain the previous working image
and replace only the application service when that image is schema-compatible.
Schema recovery follows the migration's data preservation
plan; reverting code alone does not revert the database. Integration
responsibility follows the associated tasks; no individual owner or completed
approval is inferred here.

## Remaining decisions before implementation

- Final schema and adopted analytical definitions determine concrete filter
  fields, allowed relations/functions, and the capability descriptions.
- Under #42, select the PostgreSQL parser, specify the complete JSON tool
  schemas, and verify that validation covers the permitted SQL subset.
- Under #43, implement and test the effective role grants and application
  credential setup before allowing model-generated queries.
- Select the Gemini model and dependency versions, validate asynchronous
  timeout/cancellation behavior, and adjust proposed bounds using measured
  questions and provider constraints.

Streaming, persistent history, multiple independently released services, or
public hosting would justify revisiting this design. Until those needs arise,
keep the chat flow, UI, API, tools, and delivery in this one document.
