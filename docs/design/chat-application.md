# Chat application design

Lootern lets users search, compare, and analyze Steam games through one chat
page. This design connects the React interface, FastAPI endpoint, LangChain
agent, and PostgreSQL tools. It also defines how shadcn/ui, pnpm, uv, and
Turborepo fit into development and delivery.

Project overview: [Design index](README.md).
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
React, FastAPI, a LangChain AI agent, Psycopg, and an isolated PostgreSQL fixture.
It implements schema inspection, typed requests, fixture migrations, and the
pnpm/uv/Turborepo workflow. Its [verification boundaries](database-access.md#verification-boundaries-and-historical-evidence)
link dated checks without treating them as current test results. It accepts
empty history and returns plain-text answers.
The chat page uses Tailwind CSS through Vite and selected shadcn/ui Button,
Textarea, ScrollArea, and Alert components with charcoal panels and gold
accents. Its checks validate utility classes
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
model integration; database and UI behavior do not depend on direct provider
SDK calls.

The model provider is outside the local application. It receives the
question, permitted history, tool descriptions, and bounded tool results.
Credentials remain on the backend.

```mermaid
flowchart LR
    Browser[React chat and shadcn/ui] -->|POST /api/chat| API[FastAPI]
    API --> Agent[LangChain agent]
    Agent <-->|Model requests and tool results| Model[AI provider]
    Agent --> Tools[Validated Python tools]
    Tools --> Driver[Psycopg 3]
    Driver --> DB[(PostgreSQL)]
    API -->|Answer or error| Browser
```

A representative comparison request proceeds as follows:

1. The user submits a question. React preserves the text, shows a pending
   state, and disables another send until this request finishes.
2. FastAPI assigns a request identifier and checks the client rate before
   parsing the body. After validating message and history, it admits the run
   only if a process slot is available.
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
| 429 | The client rate or application concurrent-run limit is exhausted. |
| 502 | Model-provider failure or unusable final response. |
| 503 | Database, required service, or admission key-table capacity unavailable. |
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

### Generated frontend types and validation

The implemented empty-history endpoint now uses types-only generation under
ADRs 006 through 008. FastAPI and Pydantic own the HTTP contract. The existing
fetch function and runtime parser remain handwritten; an SDK would add a
transport migration without a second endpoint to justify it. The
[PR 64 assessment](coverage-and-unused-python.md#generated-typescript-reassessment)
records why adoption was deferred at that time.

`openapi-typescript` 7.13.0 generates committed
`apps/web/src/generated/api.d.ts`. Its Node API uses `arrayLength: true` and
`defaultNonNullable: false`, equivalent to `--array-length` and
`--default-non-nullable false`. Other options retain their defaults. The root
pins TypeScript 5.9.3 for the generator's supported compiler peer; the web
package retains TypeScript 6. Generated output is formatted with the web
Prettier configuration and the target's `.editorconfig` settings.

`history?: []` preserves both omitted history and the supplied-empty-array
constraint. The frontend continues sending `history: []`. The compile-only
`apps/web/tests/api-types.typecheck.ts` accepts empty and omitted history and
uses `@ts-expect-error` to reject nonempty history. No outgoing-type fallback
is needed for this pinned generator.

The request, HTTP 200 response, and error types are aliases of operation
`chat`. Error responses 422, 429, 500, 502, 503, and 504 reference `ApiError`;
429 declares optional integer `Retry-After`. Received JSON remains `unknown`
until runtime checks validate each used field. The success parser constructs
an object checked against the generated response type, with no whole-response
assertion. A new required response field therefore requires a parser change.

Static types do not reproduce runtime rules. Pydantic enforces the message's
1 to 4000 character bounds and strips nonblank input. Whitespace-only input
fails its custom validator even though it meets the schema's length bounds.
A generated `string` enforces neither rule. Backend tests fix the 4000/4001
boundaries, including text without spaces, and reject blank input. Omitted
history defaults to empty; nonempty history remains invalid. No word-count
policy, generated runtime validators, or generated policy constants are added.

The workflow runs from the repository root:

| Command | Behavior |
| --- | --- |
| `pnpm api:types:generate` | Explicitly replaces committed types with fresh, formatted output. Regenerate instead of editing this file. |
| `pnpm api:types:check` | Exports and generates into an invocation-specific temporary directory, compares final formatted bytes, and fails for missing or stale output without writing the committed file. |
| `pnpm check` | Runs generation comparison first, then existing uncached package checks. Requires Python/uv as well as Node/pnpm. |
| `pnpm api:types:verify` | Runs isolated stale/missing/formatting/export-failure probes and required request/response field probes. Also runs before pushing. |

`scripts/export_openapi.py` calls `create_app().openapi()` without entering
lifespan, starting a server, contacting PostgreSQL or an AI provider, or requiring
credentials or built frontend assets. JSON uses sorted keys and fixed
indentation. Both commands share one generator and formatter implementation
in `scripts/api-types.mjs`, and remove temporary files on success and failure.
The pinned CLI's built-in `--check` compares raw printer output, which differs
from repository Prettier output, so the wrapper compares formatted output.
Export, generation, and formatting failures propagate as command failures.

The output is committed so the frontend Docker stage needs no Python. Neither
frontend production builds nor application startup generate types. A direct
web-package check consumes committed types but does not verify backend drift.
ESLint, Knip, and coverage exclude the generated declarations in addition to
their normal tooling/build exclusions; Prettier and TypeScript still consume
the declarations. Knip treats the compile-only check
as an entry and recognizes the generator import. Its root Prettier binary
exception refers to the web-owned formatter invoked from that directory.

`api:types:verify` uses disposable copies to demonstrate that a required
request field first fails comparison, then fails outgoing request typing
after regeneration until supplied. A required response field fails at the
parser's return object after regeneration until the parser validates and
supplies it. Repeated generation must be identical; failed comparison must
leave committed output unchanged and clean its temporary directory. These
probes do not detect every validation change; some schema constraints have
plain string/number types, and custom validators can leave OpenAPI unchanged.

The existing pre-push suite inherits comparison through `pnpm check` and also
runs the disposable workflow probes. All checks remain local and uncached.
CI and mandatory remote merge enforcement are unchanged under #44.

## Implemented chat request admission

Every `POST /api/chat` attempt receives an application request ID and a rate
check before body parsing, provider calls, or database calls. This includes
malformed input, service failures, and requests later denied a run slot.
Attempts are never refunded. Rate rejections do not refresh their lockout.
Health, assets, the page, and documentation remain outside the policy.

These positive integer settings are independent of credential-dependent
agent/database settings. They use root `.env`, then fixture `.env`, then
process overrides. Invalid values fail application construction/startup
clearly, including in development; export needs no secrets or limiter store.
Tests inject settings and a monotonic clock into fresh application state.
Direct ASGI HTTP tests cover rolling boundaries, atomic attempts, independent
and missing client keys, bounded expiration, malformed input, all rejection
envelopes, and cleanup while cancellation is pending. Controlled synchronization
events hold runs open without provider calls. Production-image checks exercise
rate rejection over the published HTTP port with spoofed forwarding headers,
and verify invalid admission settings fail required startup.

| Setting | Default | Meaning |
| --- | --- | --- |
| `CHAT_RATE_LIMIT_REQUESTS` | 10 | Counted attempts per client in any rolling window. |
| `CHAT_RATE_LIMIT_WINDOW_SECONDS` | 60 | Rolling window in seconds. |
| `CHAT_MAX_CONCURRENT_RUNS` | 2 | Active service invocations per process, with no waiting queue. |
| `CHAT_RATE_LIMIT_MAX_CLIENTS` | 10000 | Maximum retained client keys. |

These are starting policies, not measured production capacity. The controlled
demo tests admit two overlapping schema requests and reject a third, then
admit new work after completion. Provider throughput and real multiuser demo
traffic still need measurement before changing these defaults.

Each key holds at most the configured number of monotonic timestamps.
Timestamps expire at the exact window boundary. An ordered table tracks last
counted attempts; each rate check removes at most 64 expired keys, then trims
the current key's expired timestamps. This bounds per-request maintenance by
64 keys plus the configured per-key budget. A full table rejects new keys
rather than evicting an active quota. Expiration happens before insertion, so
an expired key makes room even if further expired keys await maintenance.
A lock protects all rate and run-count updates without holding it across I/O.

After body validation and service availability checks, a run acquires a slot
immediately or returns 429. A `finally` block releases the slot only after the
awaited service invocation exits, including success, exceptions, timeouts,
and cancellation cleanup. ASGI middleware avoids introducing a separate task
cancellation scope around that invocation. The service's existing 30-second
agent deadline, 25-second provider timeout, zero provider retries, two model
calls, and one schema-tool call remain unchanged. A disconnected browser
need not cancel server work immediately; continuing work retains its slot
until service completion or its deadline. Remote provider cancellation is
not guaranteed.

| Condition | HTTP status and code | Response details |
| --- | --- | --- |
| Client quota exhausted | 429 `rate_limited` | `retryable: true`; `Retry-After` is seconds until the oldest counted attempt expires, rounded up and at least 1. |
| Active runs at capacity | 429 `concurrency_limit` | `retryable: true`; busy message without an exact recovery estimate or retry header. |
| New key cannot fit | 503 `admission_capacity` | `retryable: true`; generic temporary-capacity message without a retry header. |

All admission failures use `ApiError`, matching envelope/header request IDs,
and `Cache-Control: no-store`. Middleware returns its own error response using
the route handlers' shared envelope constructor; it does not raise an error
and assume an inner handler will catch it. Logs contain request IDs and
rejection codes, without submitted text or credentials. The frontend displays
the server message, retains input, re-enables submission, and never retries
automatically.

### Client identity and deployment boundary

The client key is the server-provided address, with one shared `unknown` key
when the address is missing. The application never reads `X-Forwarded-For`
itself. The Docker command and host dev/start commands explicitly set
`--forwarded-allow-ips ""`, disabling Uvicorn proxy-header trust for direct
access. Vite forwards through loopback, so local browser users share the
proxy's quota. Behind a real reverse proxy, replace this launch option with
an explicit trusted peer IP/network allowlist and restrict direct backend
access to those peers. Never trust all senders or enable a client-selected
identity override. Re-test spoofed forwarding headers after deployment changes.

One worker and one instance are required for the current process-local
budgets. Docker explicitly runs one worker; host wrappers use the one-worker
default. Restarting resets state. Multiple workers/instances would each have
a budget and require shared enforcement or an enforcing gateway first. NAT
users can share a quota; distributed sources can each obtain one. Authenticated
quotas and network-level DDoS filtering remain separate future work.

There is no verified HTTP request-body byte limit in the current repository.
The 4000-character field bound runs after receiving and parsing JSON and does
not bound those resources. A separate follow-up must enforce a byte limit
before full buffering/parsing and reject oversized bodies with HTTP 413.
The 64 KiB body proposal below remains unimplemented. Connection limits and
upstream filtering are also separate controls. Rate and concurrency limits
reduce request flooding/resource exhaustion but do not establish complete
DoS or distributed DoS protection.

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
| Concurrent agent runs | Implemented default of 2 per process; configurable as described above. |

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

The implemented layout follows ADR 008 and keeps existing SQL and data assets:

```text
apps/
  web/
    src/components/{chat,ui}/
    src/App.tsx
    package.json
    components.json
    vite.config.ts
  api/
    app/      # API, agent, tools, database access, settings, and admission
    package.json
tests/        # Backend unit and PostgreSQL integration tests
experiments/integration-poc/
  migrations/ # Isolated fixture revisions
  alembic.ini
  compose.yaml
sql/          # Production schema, seed, and query placeholders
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
Use the pinned toolchains in the [setup instructions](../../experiments/integration-poc/README.md#first-time-setup)
and lockfiles; `.python-version` selects Python 3.12.

Implemented root commands are `pnpm dev`, `pnpm build`, `pnpm check`, and
`pnpm test`. Root `check` verifies generated types before dispatching app
scripts through Turborepo; the other commands dispatch directly. The API's check
wrapper runs root Ruff, mypy, deptry, and Vulture checks; its test wrapper runs
backend tests. Web scripts own TypeScript checks, frontend tests, and the Vite build.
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
independently of the launch directory and serves `/` plus its assets. The Docker
image requires assets at startup through `LOOTERN_REQUIRE_WEB_BUILD=1`.
The host `start` wrapper permits missing assets and configuration so API docs
remain available; `/` and `/health` report unavailable as applicable. API routes
keep their JSON behavior rather than falling back to frontend HTML. Deliver the built version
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
input values in validation error text. Importing the backend loads no
credential-dependent settings; the application factory validates independent
admission settings immediately.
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
application image beside PostgreSQL. The implemented root Dockerfile uses
the repository root as build context so both lockfiles and app manifests
are available. It separates frontend compilation, Python
dependency preparation, and the final runtime. It copies React's output to
the asset location FastAPI resolves, using compatible Python build/runtime
images for native dependencies.

Use locked pnpm and uv installs, with pinned tool and base-image versions.
The existing `.dockerignore` excludes host `node_modules`, `.venv`, `dist`,
task caches, Git metadata, environment files, and datasets. The final image
contains the application and Python runtime dependencies, with no Node
development server. Uvicorn runs as a non-root user without reload, bound to
the container network interface with one worker so the per-process agent-run
limit retains its documented meaning.

The isolated fixture's `experiments/integration-poc/compose.yaml` defines `app`
beside `db` behind the `app` profile. The app uses `db:5432` and publishes
`127.0.0.1:8080` by default; host development and maintenance use fixture port
5443. Runtime settings supply reader/provider credentials without copying host
environment files or passing owner credentials to `app`. Root `compose.yaml`
still defines only the normal Steam database. Full production database/app
integration remains future work and must preserve its database identity,
volume, and configured port.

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
must not recreate or reset the database volume. The
[fixture startup instructions](../../experiments/integration-poc/README.md#run-the-built-application-in-docker)
own current commands and settings; the [integration design](database-access.md#verification-boundaries-and-historical-evidence)
links dated container checks and their limits.

## Schema migrations

[ADR 009](../decisions/009-use-alembic-sql-migrations.md) selects Alembic for
handwritten SQL revisions. The fixture environment, configuration, and two
revisions live under `experiments/integration-poc/`; `pnpm db:migrate` targets
only that fixture. A production migration history remains unimplemented.
The proposed production layout uses root `migrations/` and `alembic.ini`,
with dependencies managed through the existing root uv project.
SQLAlchemy supplies the synchronous migration connection using Psycopg 3;
application tools continue to use Psycopg directly.

Versioned revisions own schema change history. The initial revision must
contain stable SQL rather than importing a mutable `sql/schema.sql` file.
Preserve that file as a consolidated schema snapshot, generated or checked
against a clean database upgraded to the current revision. A separate empty
database can validate the snapshot. The normal setup applies migrations
before running seed inserts; it does not apply both schema creation paths.

Establish an explicit production maintenance entry point that invokes Alembic
through uv with the production configuration and migration paths. The current
`pnpm db:migrate` must not be used to stamp or migrate production. Maintenance
remains uncached and independent of `dev`, `build`, and application startup. Load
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

The full application must establish the outcomes below. The fixture covers a
subset, as described in [scope and current behavior](#scope-and-current-behavior).
Publishing this document does not establish additional passed checks.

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
then opt-in live AI checks against known questions. Run database integration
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

## Remaining production work

- Final schema and adopted analytical definitions determine concrete filter
  fields, allowed relations/functions, and the capability descriptions.
- Under #42, select the PostgreSQL parser, specify the complete JSON tool
  schemas, and verify that validation covers the permitted SQL subset.
- Under #43, implement and test the effective role grants and application
  credential setup before allowing model-generated queries.
- The fixture pins dependencies and configures an initial model and deadlines.
  Reassess them for production questions, tool counts, and provider constraints;
  extend timeout/cancellation checks to the production tools before changing
  the proposed bounds.

Streaming, persistent history, multiple independently released services, or
public hosting would justify revisiting this design. Until those needs arise,
keep the chat flow, UI, API, tools, and delivery in this one document.
