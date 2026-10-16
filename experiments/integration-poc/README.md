# Minimal integration proof of concept

This experiment connects React, typed FastAPI requests, a LangChain AI agent, one schema lookup tool, Psycopg 3, and PostgreSQL. It contains one synthetic Game row. It imports no March catalog data and does not define the team's production schema.

The [integration design](../../docs/design/database-access.md) explains this
experiment; the [full chat design](../../docs/design/chat-application.md)
distinguishes implemented behavior from the expanded application. The [container browser screenshot](../../docs/assets/poc-container-proof.jpg)
shows the successful October 14 live request after app replacement.

## First-time setup

Use Node 22.22.0, pnpm 10.29.2, uv, and running Docker. Python 3.12 is selected by the existing root project. Run commands from the repository root.

```sh
uv sync --locked
pnpm install --frozen-lockfile
pnpm db:setup
pnpm db:migrate 0001_initial
pnpm db:seed
pnpm db:check
pnpm db:migrate
pnpm db:check
```

Setup creates only the separate `lootern-integration-poc` Compose project, its persistent fixture volume, and a restricted reader. Local credentials are generated in the ignored `experiments/integration-poc/.env`. The default fixture host port is 5443. Existing root `.env` settings and the normal database are preserved. If this port is occupied, change `POC_DB_PORT` in the fixture environment file before starting it.

The first check reports `game, has_dlc`. The successor migration removes the empty HasDLC table. The second check reports `game` and verifies the synthetic row survived. These migrations use handwritten SQL and a separate revision history. Downgrades reject unsupported data recovery. Repeating an upgrade at head or the identical seed is a no-op.

For an already initialized fixture, omit the initial-revision upgrade and run `pnpm db:migrate`, `pnpm db:seed`, and `pnpm db:check`.

## Settings and credentials

Pydantic Settings loads the root `.env`, this fixture's `.env`, and process
environment in that order, independently of the working directory. Empty and
valueless entries override lower sources. Reader credentials are required;
owner credentials are needed only for explicit maintenance. The database name
safety check still restricts connections to `lootern_poc` or temporary
`lootern_poc_test_` databases.

After source merging, a nonempty `GOOGLE_API_KEY` wins over `GEMINI_API_KEY`.
An empty Google key allows the `GEMINI_API_KEY` fallback. Empty `GEMINI_MODEL` uses
`gemini-3.5-flash-lite`, and empty `POC_DB_HOST` uses `127.0.0.1`.
`POC_DB_PORT` defaults to 5443 only when absent and must be an integer from
1 to 65535. Empty or valueless ports are invalid. Unrelated root Compose
variables and lowercase Python field names are ignored.

Development startup can serve API docs without reader/provider credentials;
chat and health report unavailable. Built container startup requires valid
settings and assets. Importing backend modules never loads credentials.
Representations hide secrets, and validation error text omits input values.
`uv run --locked pytest tests/test_settings.py` runs isolated settings and
startup behavior tests without a database or live provider.

## Start and try the pipeline

Keep `GOOGLE_API_KEY` in the ignored root `.env`. The default model is `gemini-3.5-flash-lite`, verified through a live schema-tool request on October 14, 2026; `GEMINI_MODEL` can override it. No key is sent to the frontend.

```sh
pnpm dev
```

Open [React](http://127.0.0.1:5173/) and ask "What tables and columns are available?" The real agent must call `get_database_schema()` once before answering. It reads database metadata, not game rows. The one made-up row is checked independently through Psycopg.

Open [Swagger UI](http://127.0.0.1:8000/docs) to try `POST /api/chat`, or inspect [OpenAPI](http://127.0.0.1:8000/openapi.json). The request is:

```json
{"message": "What tables and columns are available?", "history": []}
```

History must be empty. Messages must be nonblank strings of at most 4000 characters; extra fields are rejected. Success returns `request_id`, `answer`, and `limitations`. Errors use `request_id` and a typed `error` object. Responses render as plain text.

Each request permits one tool call and at most two model calls, with a 30-second deadline, a 1024-token model output setting, low reasoning effort, and no automatic retries. Connection and SQL statement timeouts are 5 seconds. These controls bound individual requests, not the project's total bill. Use Google AI Studio's project spend controls separately.

The AI provider can temporarily reject requests under high demand. The page retains the question for manual retry and returns an error instead of a fabricated answer. Only schema inspection is supported in this experiment.

## Run the built application in Docker

The root Dockerfile implements [ADR 010](../../docs/decisions/010-containerize-built-application.md) for this experiment. One image contains FastAPI and the built React assets; PostgreSQL retains its separate container and fixture volume. Node and pnpm run only in the build stage. The application runs as a non-root user.

Complete the explicit fixture setup and migrations above first, and keep the provider key in the ignored root `.env`. From the repository root:

```sh
docker compose --env-file .env --env-file experiments/integration-poc/.env -f experiments/integration-poc/compose.yaml --profile app config --quiet
docker compose --env-file .env --env-file experiments/integration-poc/.env -f experiments/integration-poc/compose.yaml --profile app up -d --build --wait --wait-timeout 60 app
```

Open [the containerized app](http://127.0.0.1:8080/) and ask the same schema question. Its [Swagger UI](http://127.0.0.1:8080/docs) is served by the same container. `POC_APP_PORT` can change the published port if 8080 is occupied. The default model is Gemini 3.5 Flash-Lite; `GEMINI_MODEL` can override it.

The `app` profile keeps ordinary fixture setup limited to PostgreSQL. The app connects to `db:5432` inside Compose using only the restricted reader password. The database owner password and host environment files are not passed or mounted into the app. Configuration is supplied at runtime; credentials, datasets, local dependencies, and existing build output are excluded from the image build context.

`/health` checks that the application is configured and its built page exists. It makes no model or database request and does not establish schema readiness; explicit fixture checks and a real schema question verify that separately. Container startup fails if required settings or built assets are missing. Startup performs no migration, seed, or reset.

To replace only the app after rebuilding:

```sh
docker compose --env-file .env --env-file experiments/integration-poc/.env -f experiments/integration-poc/compose.yaml --profile app up -d --build --force-recreate --no-deps --wait app
```

To stop only the app:

```sh
docker compose --env-file .env --env-file experiments/integration-poc/.env -f experiments/integration-poc/compose.yaml stop app
```

The fixture database and data remain available. `pnpm dev` remains the local editing workflow, and migrations/seeding remain explicit host maintenance commands. The root Compose setup for the normal project database is unchanged. Restoring an older app image is appropriate only when it is compatible with the fixture schema; it does not undo migrations or recover deleted data.

## Checks and built serving

```sh
pnpm check
pnpm test:isolated
pnpm test:coverage
pnpm build
pnpm start
```

`check` first verifies committed OpenAPI-generated types, then runs root Ruff,
mypy, deptry, and Vulture checks plus frontend TypeScript,
type-aware ESLint, React Hooks, JSX accessibility, Tailwind class, and formatting checks. Both
application and Vite TypeScript configurations explicitly enable `strict`.
Run `pnpm --filter @lootern/api typecheck`, `pnpm --filter @lootern/api deps:check`,
or `pnpm --filter @lootern/api check:verify` for the individual Python checks.
The [root Python instructions](../../README.md#python-environment-and-quality-checks)
record the initial type-checking scope, optional analysis dependencies, and
reviewed Ruff/deptry exceptions. The local pre-push check runs these
configurations and verifies that representative violations fail. One CI job
runs Ruff lint/format and backend unit tests on PR updates or manual dispatch.
CI tests use provider substitutes and need no PostgreSQL or Docker.
Run `pnpm secrets:install` before installing commit hooks. The pre-push suite
also runs staged-secret scans, detection/redaction probes, full-history scans,
and the locked Python dependency audit. See the
[security check instructions](../../README.md#security-checks) for setup and scope.

`pnpm test:coverage` runs the backend and frontend tests with the same disposable
PostgreSQL server as `test:isolated`. The pre-push suite uses coverage instead
of repeating the non-coverage run. Python HTML/XML reports go to root
`coverage/python/`; web HTML/LCOV/JSON reports go to `apps/web/coverage/`.
There is no coverage threshold. The
[coverage and unused Python record](../../docs/design/coverage-and-unused-python.md)
lists measured paths, exclusions, Vulture exceptions, and current test gaps.
Run `pnpm --filter @lootern/api unused:check` for Vulture separately.

The frontend uses Tailwind CSS through its Vite plugin,
following [ADR 007](../../docs/decisions/007-use-react-typescript-vite.md).
Colors are defined in `apps/web/src/index.css`; layout and interaction styles
use utility classes in the React components. The chat uses shadcn/ui Button,
Textarea, ScrollArea, and Alert components. Short answers take their natural
height; long answers scroll within half the viewport, capped at 24 rem. Error
alerts preserve the question for resubmission, and limitations use a note role.

`apps/web/components.json` configures shadcn/ui, and the `@/` alias resolves to
`apps/web/src/` in TypeScript and Vite. Shared component source lives in
`src/components/ui/`; the question form and answer presentation live in
`src/components/chat/`. The source starts from the official shadcn/ui
[New York Tailwind 4 registry](https://ui.shadcn.com/r/styles/new-york-v4/button.json),
with local `cn()` imports, focused Radix packages, and canonical Tailwind classes.
`src/lib/utils.ts` combines conditional classes with `clsx` and resolves utility
overrides with `tailwind-merge`. The semantic colors in `src/index.css` use
charcoal backgrounds, grey panels, off-white text, and Lootern's gold accents.

To add another selected component, follow the
[existing Vite project instructions](https://ui.shadcn.com/docs/installation/vite)
and run `pnpm dlx shadcn@latest add <component> --cwd apps/web` from the root.
Review generated source, theme changes, and dependency/lockfile updates together;
keep only components the interface needs. No additional shared UI package is needed.

`pnpm --filter @lootern/web lint` checks application and test TypeScript with
typescript-eslint's recommended type-aware rules, React's recommended Hooks
rules, and recommended JSX accessibility rules. It also rejects unknown,
conflicting, duplicate, deprecated, and noncanonical classes. JavaScript tooling
uses general correctness rules with Node.js globals; TypeScript tooling gets
type-aware checks through the Vite configuration project. `dist/`, `coverage/`,
and `src/generated/` are excluded from linting. Keep TypeScript tests in `src/`
or `tests/`, which are included in the application project.

ESLint and `@eslint/js` are pinned to 9.39.5 because JSX accessibility plugin
6.10.2 declares support through ESLint 9. The registry marks ESLint 9 deprecated;
revisit ESLint 10 when that plugin declares compatibility. typescript-eslint
8.71.2 supports TypeScript 6.0 and ESLint 9; Hooks 7.1.1 and Tailwind 4.9.1 also
declare ESLint 9 support. These checks extend the tooling selected in
[ADR 007](../../docs/decisions/007-use-react-typescript-vite.md) and
[ADR 008](../../docs/decisions/008-use-pnpm-uv-turborepo.md).

`pnpm --filter @lootern/web lint:fix`
applies available fixes. `pnpm --filter @lootern/web format` formats frontend
source and sorts classes using the official Tailwind Prettier plugin, including
shared `cn()` and `cva()` class definitions.
Run `pnpm --filter @lootern/web check` after fixing. Class names must be complete
strings rather than concatenated fragments so Tailwind can detect them.

The installed pre-push hook runs `pnpm verify:push` on every push, including
frontend checks, tests, builds, and enforcement probes. It runs
`pnpm --filter @lootern/web lint:verify`, which creates disposable source and
test fixtures, confirms the ESLint command fails for unsafe type assignments,
conditional Hooks, missing effect dependencies, missing image descriptions, and
duplicate classes, and removes the fixtures. It also verifies a valid component,
JavaScript configuration checks, and generated-output exclusions. Run the same
command locally after changing lint configuration. These checks need no provider
key or database. Static accessibility rules supplement keyboard and browser
checks; they do not establish that customized components are accessible.

The local pre-push suite runs `pnpm knip` and `pnpm knip:verify`.
Knip 6.41.0 checks workspace dependencies, files, exports, and imports, including
application, test, and tooling entries. The probe confirms that unused code and
broken imports fail and removes its disposable fixtures. `pnpm react-doctor`
runs React Doctor 0.9.18 as a separate full-source advisory scan, with telemetry,
remote scoring, and the separate dependency service disabled. Findings do not
block pushes or CI. The
[frontend analysis record](../../docs/design/frontend-analysis.md) documents
entry points, retained exceptions, reviewed findings, overlap with ESLint,
and upgrade obligations.

`pnpm test:isolated` requires running Docker and provisions a uniquely named
PostgreSQL 17.11 container using the pinned image digest in
`scripts/test_database.py`, temporary memory-backed storage, and a random
loopback host port. It generates fresh bootstrap, maintenance, and reader
credentials in memory, creates a nonsuperuser owner with CREATEDB and a reader
without write/role/database creation privileges, then runs root `pnpm test`.
Turborepo dispatches pytest and the non-watch web test script, both uncached.
The runner overrides database connection settings for the child tests and
removes only its own container afterward, including on test failure. It does
not read host environment files to provision PostgreSQL, mount a developer
volume, modify local credentials, or call `db:setup`.

Backend tests are split explicitly. `pnpm test:unit` runs API/agent/settings
checks without PostgreSQL, while `pnpm test:integration` provisions the temporary
server and selects the registered `integration` marker. Integration tests create
and drop uniquely named test databases, apply both migrations, preserve the
synthetic row, verify failed-migration rollback and reader write denial, and
exercise LangChain/schema-tool/API behavior with a deterministic model. Role
checks verify that only maintenance has CREATEDB and neither test role is a
superuser. Missing fixture setup fails tests rather than skipping them.

For an explicitly configured disposable test server with these same roles,
`uv run --locked pytest -m integration tests` selects the database group and
`pnpm test` runs both apps against that server. The ordinary developer Compose
owner is a bootstrap superuser, so use the temporary runner for role checks.
Do not point these commands at the normal Steam database. The test fixture
still enforces the `lootern_poc_test_` naming boundary.

`pnpm --filter @lootern/web test` uses Vitest 5.0.5, jsdom 29.0.0, and React
Testing Library with user-event. It covers empty/blank input rejection, pending
controls, duplicate sends, successful answers, typed errors and manual retry,
malformed JSON/responses, and network errors. Every request has empty history;
answers render as literal text, including Markdown and HTML-like strings.
The test configuration reuses Vite plugins and aliases. Vitest 5 supports the
pinned Vite 8 and Node 22.22.0. jsdom 29 supports that Node version; jsdom 30.1.3
requires a newer Node release. Dependencies are pinned in the web manifest and
pnpm lockfile. Tests and setup files receive the existing type-aware lint checks.

The local pre-push check runs backend unit, PostgreSQL integration, frontend,
and built-startup checks. Docker must be running. To run production-image
checks separately:

```sh
docker build --tag lootern-poc:ci .
pnpm test:image
# Or check an existing image tag:
pnpm test:image lootern-poc:local
```

The Dockerfile installs locked dependencies and builds the production assets.
The smoke check starts a separate app container, verifies HTML and its referenced
JavaScript/CSS, `/openapi.json`, `/docs`, `/redoc`, typed invalid-request responses,
and `/health`, then removes the container. It verifies non-root execution and
absence of owner credentials. Separate starts must fail for missing built
assets, missing reader/provider credentials, and invalid required port settings.
Only dummy application credentials are supplied. No valid chat request or
provider/database connection is needed by this startup check. Health checks
configuration and assets only.

All routine tests use deterministic substitutes. Live AI checks remain
manual and opt-in through the browser or Swagger after explicit fixture setup;
record their tested commit, commands, results, and limitations in the relevant PR.

`build` builds only the web assets. `start` serves them with FastAPI at
[the built app](http://127.0.0.1:8000/). Stop an existing development API before
using `start` on the same port. The host `start` wrapper permits missing
credentials or assets so API docs remain accessible; `/` or `/health` can
report unavailable. The Docker image sets `LOOTERN_REQUIRE_WEB_BUILD=1` to
require both valid application settings and built assets at startup.
Turborepo coordinates development and checks; uv owns the root `.venv`.
All tasks are uncached in this MVP. Migrations and seed loading never run
at application startup.

The reader sees only the permitted fixture relations. Schema lookup excludes other namespaces, row values, and Alembic's version table. Logs include request identifiers, timing, safe error codes/types, and tool counts rather than keys, prompts, or raw provider exceptions.

macOS is the verified target. Windows and WSL 2 verification are deferred. The original diagram, production SQL, March inputs, and existing project volumes remain separate. Adopt the team's actual schema and its own migration history later; do not stamp production with fixture revisions.

[Verification boundaries and historical evidence](../../docs/design/database-access.md#verification-boundaries-and-historical-evidence)
separate dated observations from current checks.
