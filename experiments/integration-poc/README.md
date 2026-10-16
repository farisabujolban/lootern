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

From the repository root after the locked installs:

```sh
pnpm check
pnpm test:coverage
pnpm build
pnpm start
```

`test:coverage` requires running Docker and provisions a disposable test server;
it does not use this experiment's persistent database. Use the root README for
[hook setup and required verification](../../README.md#git-hooks-and-commit-messages),
[targeted tests and image checks](../../README.md#application-tests-and-production-startup-checks),
and [coverage reports](../../README.md#application-coverage-and-unused-python-code).
The [frontend check instructions](../../docs/design/frontend-analysis.md#reproduce-the-checks)
cover lint, formatting, and analysis commands.

### Built serving

`build` builds only the web assets. `start` serves them with FastAPI at
[the built app](http://127.0.0.1:8000/). Stop an existing development API before
using `start` on the same port. The host `start` wrapper permits missing
credentials or assets so API docs remain accessible; `/` or `/health` can
report unavailable. The Docker image sets `LOOTERN_REQUIRE_WEB_BUILD=1` to
require both valid application settings and built assets at startup.
Turborepo coordinates development and checks; uv owns the root `.venv`.
All tasks are uncached in this MVP. Migrations and seed loading never run
at application startup.

### Frontend maintenance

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

### Fixture test boundary

For an explicitly configured disposable test server with the
[documented test roles](../../README.md#application-tests-and-production-startup-checks),
`uv run --locked pytest -m integration tests` selects the database group and
`pnpm test` runs both apps against that server. The ordinary developer Compose
owner is a bootstrap superuser, so use the temporary runner for role checks.
Do not point these commands at the normal Steam database. The test fixture
still enforces the `lootern_poc_test_` naming boundary.

Routine tests use provider substitutes. Live checks are manual and opt-in through
the browser or Swagger after explicit fixture setup. Record the tested commit,
commands, results, and limitations in the relevant PR. The
[integration design](../../docs/design/database-access.md#minimum-acceptance-checks-and-handoff)
owns the fixture's migration, role, and schema-tool acceptance checks.

macOS is the verified target. Windows and WSL 2 verification are deferred.
Keep production SQL, March inputs, and existing project volumes separate;
do not stamp production with fixture revisions. The
[verification boundaries](../../docs/design/database-access.md#verification-boundaries-and-historical-evidence)
separate dated observations from current checks.
