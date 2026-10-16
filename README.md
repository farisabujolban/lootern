# Lootern

<img src="docs/assets/lootern-wordmark.png" alt="Lootern — lantern logo and wordmark" width="720">

Lootern is a planned AI-powered Steam game explorer for discovering hidden gems,
comparing games, and exploring player statistics through natural-language queries.
Its integration proof of concept connects a React interface to a Python LLM agent
and PostgreSQL; game search and analysis remain future work.

**Contributors:** Arsene Babin, Diego Gayosso Hernandez, Faris Abujolban, Caden Foley.

## Integration proof of concept

The repository includes a minimal React/FastAPI/LangChain integration using one
schema tool and an isolated PostgreSQL fixture with one synthetic row.
Follow the [proof-of-concept setup and commands](experiments/integration-poc/README.md).
The production game schema and March importer remain unimplemented.

## Project documents

- [Proposal](docs/proposal.md): submitted application scope, entities, data sources, and agent tools.
- [Design](docs/design/README.md): repository-contained navigation for all architecture
  records, data designs, implementation status, and decision issues.
- [Full chat design](docs/design/chat-application.md): conversation, tools,
  limits, interface, and container delivery. The
  [minimal integration design](docs/design/database-access.md) explains the
  narrower implemented proof of concept.
- [Catalog decision](docs/decisions/002-catalog-source.md): March 2025 cleaned CSV
  as the sole catalog, with [source evidence](docs/catalog-validation/README.md) and a
  [planned import design](docs/design/catalog-import.md). Fronkon JSON is excluded
  from the import and is not a fallback; no catalog loader is implemented.
- [Monthly metrics](docs/design/metrics.md#monthly-player-source-evidence): source
  findings and mappings; [dataset-profile.json](docs/dataset-profile.json) preserves
  the historical 2019 catalog/monthly inspection.
- [Midterm report](docs/midterm-report.md): implementation and verification template.
- [AI instructions](AGENTS.md): project context and working conventions.

## Project structure

```text
lootern/
├── apps/
│   ├── api/                      FastAPI, agent, schema tool, and database access
│   └── web/                      React/TypeScript/Vite frontend
├── experiments/integration-poc/   Isolated Compose fixture and Alembic history
├── package.json                  Root development/build/check/test commands
├── pnpm-workspace.yaml
├── pnpm-lock.yaml
├── turbo.json
├── pyproject.toml                Root uv-managed Python dependencies
├── uv.lock
├── compose.yaml                  Normal project PostgreSQL service
├── data/{raw,cleaned}/            Ignored inputs and generated outputs
├── scripts/                      Data validation and fixture tools
├── sql/                          Production schema/seed/queries, still placeholders
├── tests/test_poc.py              Focused backend proof-of-concept tests
└── docs/
    ├── decisions/                Catalog and application ADRs
    ├── design/                   Design index, application and data designs
    ├── diagrams/                 Original conceptual model
    └── midterm-report.md          Demonstration report template
```

Dataset files in `data/raw/` and `data/cleaned/` are excluded from Git.
Keep original inputs unchanged and write cleaning outputs separately. The
selected `games_march2025_cleaned.csv` belongs in `data/raw/`, with the pinned
fingerprint in [catalog evidence](docs/catalog-validation/README.md). Its availability
on disk does not establish a database import.

Cleaning, table mapping, insert generation, and application tools must follow
the final relational schema and the [March import design](docs/design/catalog-import.md).
The proof-of-concept Dockerfile and isolated Compose app service are implemented;
production game analysis remains separate work.

## Milestones

### Database demonstration - October 23

- `sql/schema.sql`: ER-to-relational DDL, including keys and constraints.
- `sql/seed.sql`: SQL INSERT statements to populate the database.
- `sql/queries.sql`: multiple SELECT queries and INSERT/UPDATE/DELETE examples supporting the proposal.
- `docs/midterm-report.md`: report explaining the design, data, and demonstrated results.

Demonstrate the SQL in a PostgreSQL console. This phase does not require a GUI.

### Application delivery

Implement the Python interface, agent, and database tools after agreeing on
the relevant design choices. Track remaining requirements and delivery dates in project issues. The submitted proposal is preserved separately
from evolving implementation decisions.

## Run the database

The Docker setup is merged into `main`. It uses the official PostgreSQL
17.11 Bookworm image with a persistent volume.
The Compose project identifier is `lootern`. New installations use
`lootern_postgres_data`; existing installations can select their current volume
with `POSTGRES_VOLUME_NAME` in `.env`. Follow the transition steps below before
starting an existing installation with this configuration.
This Compose file runs PostgreSQL for the normal project. The separate
[integration proof of concept](experiments/integration-poc/README.md) has its own
database and application startup.
This normal database setup needs no custom image and loads no schema or data
automatically. The separate proof of concept has a
[built app image](experiments/integration-poc/README.md#run-the-built-application-in-docker).

For AI-assisted startup, open this repository in Codex and ask to use
`$run-project`. The manual instructions follow.

### Requirements

Install and start Docker Desktop (or Docker Engine with Docker Compose).
Run all commands below from the repository root.

### First-time setup

```sh
test -e .env || cp .env.example .env
```

For a new `.env`, replace the example password with a local password.
Preserve existing `.env` settings when restarting the project.
The database is `steam`, the development user is `steamdev`, and the
default host port is `5433`. `.env` is ignored by Git. Each teammate gets
an independent local database and persistent volume.

```sh
docker compose config --quiet
docker compose up -d --wait
docker compose ps
```

The first startup downloads PostgreSQL. The health check waits for the
server to accept connections. PostgreSQL is exposed on `127.0.0.1` only.
If port 5433 is occupied, change POSTGRES_PORT in `.env` and run the startup
command again.

### Retain an existing database volume

Before starting this configuration on an existing installation, identify its
database container with `docker ps -a` and inspect its mounts with
`docker inspect <existing-db-container>`. Record the named volume mounted at
`/var/lib/postgresql/data`, back up important data, and set
`POSTGRES_VOLUME_NAME` in the existing `.env` to that exact volume name.
Stop the existing database container before starting the new Compose project
so two PostgreSQL servers cannot mount the same data directory. Preserve the
existing database credentials and port settings.

Run `docker compose config --quiet`, then the startup commands above. Verify
the mounted volume and expected tables through the console before using it.
If the volume setting is omitted, Compose creates a new empty database volume;
it does not migrate or delete the old one. To recover, stop the new container,
correct the setting, and restart. Do not delete either volume during this check.

### Open the PostgreSQL console

```sh
docker compose exec db sh -c 'exec psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Inside the console:

```sql
SELECT version();
SELECT current_database(), current_user;
\dt
\q
```

No application tables exist until the group implements and runs the schema.
This console is suitable for the database demonstration.

### Run agreed SQL files manually

Once schema, seed data, and queries are implemented, run them in order:

```sh
docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < sql/schema.sql
docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < sql/seed.sql
docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < sql/queries.sql
```

The current SQL files are placeholders. These commands do not reset the
database; rehearse completed scripts in a dedicated fresh database when needed.

### Connect the future local Python application

Use these connection parameters with the Python PostgreSQL driver:

| Parameter | Value |
| --- | --- |
| Host | `127.0.0.1` |
| Port | POSTGRES_PORT from `.env` (default `5433`) |
| Database | POSTGRES_DB from `.env` (default `steam`) |
| User | POSTGRES_USER from `.env` (default `steamdev`) |
| Password | POSTGRES_PASSWORD from `.env` |

The future application must explicitly load its environment settings;
Docker Compose's `.env` loading does not load them into local Python.
The image's bootstrap user has administrative privileges for development.
Create a separate restricted database role before connecting the LLM's
read-only query tool.

### Stop and restart

```sh
docker compose down
docker compose up -d --wait
```

The named volume preserves data across these commands and container
recreation. Avoid `docker compose down -v` unless intentionally deleting
this project's database data. Keep backups of important work.

Database name, user, and password initialize a new volume. Changing these
values in `.env` does not update an already-initialized database; use SQL to
change existing accounts, or intentionally initialize a fresh volume.

### Troubleshooting

- Cannot connect to Docker: start Docker Desktop and check `docker info`.
- Database startup fails: inspect `docker compose logs db`.
- Host connection fails: check `docker compose ps`, the configured port, and credentials.
- PostgreSQL version changes: agree as a group and plan any major-version migration; do not simply attach the old data directory to a different major version.

### Verification

The prior database configuration was verified locally on October 6, 2026:
configuration validation, healthy
PostgreSQL 17.11 startup, console and password-authenticated connections,
host access on port 5433, and data persistence across container recreation.
The disposable test database was removed; no application tables were loaded.
The Lootern project/volume naming update was verified locally on October 11,
2026 with Docker Engine 29.8.2, Compose 5.5.1, and PostgreSQL 17.11:

- The default `lootern` project and `lootern_postgres_data` volume started healthy.
- Console SQL, password-authenticated TCP, and access through a temporary
  published loopback port passed. No application tables loaded automatically.
- A marker table survived container removal and recreation on the default volume.
- A disposable database created with the prior Compose configuration was stopped,
  then reattached through `POSTGRES_VOLUME_NAME` under a different project name.
  The exact volume, marker data, database name, user, and credentials were retained.

The tested Compose file is identical across PRs #46, #47, and #49. Tests used
temporary ports and disposable volumes; they did not migrate the existing
project database. All test containers and volumes were removed, and existing
container identities, states, mounts, and volume names were unchanged.
Production game schema, data imports, and game queries remain unimplemented.
The separate synthetic integration application is described above.

### References

- [Official PostgreSQL image documentation](https://github.com/docker-library/docs/tree/master/postgres)
- [Official image tags](https://github.com/docker-library/official-images/blob/master/library/postgres)
- [Docker Compose environment settings](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)

## Application settings

The integration application uses Pydantic Settings with explicit repository paths.
It loads root `.env`, then `experiments/integration-poc/.env`, then the process
environment. Later values replace earlier ones, including empty values.
Only the existing uppercase configuration names are read. Unrelated database
and Compose variables do not configure the application.

A nonempty `POC_READER_PASSWORD` is required. `POC_DB_HOST` defaults to
`127.0.0.1`, `POC_DB_PORT` defaults to 5443 and must be an integer from 1 to
65535, and the database remains `lootern_poc`. After merging sources,
`GOOGLE_API_KEY` takes priority over `GEMINI_API_KEY`; an empty Google key
allows the `GEMINI_API_KEY` fallback. `GEMINI_MODEL` overrides `gemini-3.5-flash-lite`.
Empty host and model values use their defaults. Empty or valueless ports fail
validation. Maintenance commands additionally require `POC_DB_PASSWORD`;
the app container receives only reader/provider credentials.

Importing the backend requires no credentials. Development can start without
valid configuration and reports unavailable chat/health while keeping API docs
accessible. Required built startup rejects missing credentials, invalid settings,
and missing frontend assets. Settings hide credentials in representations and
omit input values from validation error text. Do not log raw connection options
or structured validation error inputs.

Run `uv run --locked pytest tests/test_settings.py` for the configuration tests.
The existing pre-push suite includes them through backend tests and also checks
production-image startup, rate-limit responses, ignored untrusted forwarding
headers, and credential-safe failure logs. Backend unit tests
remain in the existing single CI job. See the
[fixture setup](experiments/integration-poc/README.md) and
[verification boundaries](docs/design/database-access.md#verification-boundaries-and-historical-evidence).

## Chat admission and deployment

`POST /api/chat` has server-enforced limits, independent of the browser's
pending button. These are starting defaults, not measured service capacity:

| Environment setting | Default |
| --- | --- |
| `CHAT_RATE_LIMIT_REQUESTS` | 10 attempts per client IP |
| `CHAT_RATE_LIMIT_WINDOW_SECONDS` | 60 rolling seconds |
| `CHAT_MAX_CONCURRENT_RUNS` | 2 active agent runs per process |
| `CHAT_RATE_LIMIT_MAX_CLIENTS` | 10000 retained client keys |

All values must be positive integers. Set them in the root or fixture `.env`
or process environment; process values win. Admission settings need no
provider/database credentials. Invalid values fail startup, including in
development. The API development task receives shell overrides; the Compose
`app` service passes these four settings at runtime. Preserve existing `.env`
values when adding the examples.

Every attempted chat POST counts before JSON parsing, including malformed
input and concurrent-capacity rejections. Rate exhaustion returns 429
`rate_limited` and integer `Retry-After` seconds. Active-run exhaustion returns
429 `concurrency_limit` immediately, without a waiting queue or estimated
recovery time. A full client table returns 503 `admission_capacity` for new
keys. All use the existing request-ID error envelope and `Cache-Control:
no-store`. The UI retains the question and permits manual retry without
replaying automatically. Failed runs still count against the quota.

Run exactly one backend worker and one application instance. Limits are
process-local and reset on restart; additional workers/instances need shared
admission or an enforcing gateway first. Docker explicitly runs one worker.
The host wrappers use Uvicorn's single-worker default. Users behind a shared
NAT may share a quota, while distributed clients each receive one.

The Docker and host launch commands explicitly use `--forwarded-allow-ips ""`
so arbitrary `X-Forwarded-For` headers cannot select another client budget.
The Vite proxy makes development browser users share a loopback budget. For
a real reverse proxy, replace that launch option with an explicit list of
trusted proxy peer IPs/networks and restrict direct backend access to them.
Do not use a wildcard trust list. Re-test forwarded-header spoofing before
changing deployment. A missing client address uses one conservative shared
key. No anonymous client header or cookie overrides the server address.

The existing 4000-character message limit is validated after JSON parsing.
No request-body byte limit is verified in this repository. A separate
follow-up must reject oversized bodies with 413 before full buffering and
parsing. Request admission does not replace body/connection limits or upstream
DoS/DDoS filtering. See the [admission design](docs/design/chat-application.md#implemented-chat-request-admission)
for bounded state, cleanup, and provider deadlines.

## Generated API types

From a clean checkout, install the locked Python and JavaScript dependencies.
Use Python 3.12 via uv, Node 22.22.0, and pnpm 10.29.2:

```sh
uv sync --locked
pnpm install --frozen-lockfile
pnpm api:types:generate
pnpm api:types:check
pnpm check
pnpm api:types:verify
```

Export and generation require neither a running app nor PostgreSQL or an AI provider,
credentials, frontend assets, or external limiter storage. The commands use
FastAPI's generated schema without entering application lifespan. Keep
OpenAPI JSON temporary; commit `apps/web/src/generated/api.d.ts` with related
backend/frontend changes. Regenerate rather than editing declarations.

`openapi-typescript` 7.13.0 uses `arrayLength: true` and
`defaultNonNullable: false` through its Node API, then the web formatter.
The generated request has `history?: []`; the frontend still sends `[]`.
The root pins TypeScript 5.9.3 to satisfy the generator's compiler peer, while
the frontend retains its existing TypeScript 6 toolchain. The selected options
are shared by generate and check.

Checking fails for missing or stale output and never refreshes it. Recover
by running `pnpm api:types:generate`, reviewing the diff, adapting request
construction/runtime parsing if necessary, then rerunning `pnpm check`.
The wrapper also removes its temporary files if export/generation fails.
Root `pnpm check` requires both toolchains and verifies drift before package
checks. Direct frontend checks use committed types without comparing them
to Python. Frontend production builds and application startup do not generate
types, so the Docker web stage needs no Python.

Generated types describe structure; Pydantic still enforces length bounds,
nonblank messages, and other runtime rules. The frontend validates received
JSON before constructing its generated response type. Generation comparison,
static type checking, and runtime validation cover different failures. The
[chat design](docs/design/chat-application.md#generated-frontend-types-and-validation)
explains these boundaries and the generator CLI check's formatting limitation.

`api:types:verify` tests deterministic output, missing/stale/nonmutation and
cleanup behavior, and disposable required-field changes at outgoing-request
and response-parser boundaries. The pre-push suite runs these probes and
inherits drift comparison through `pnpm check`, with caching disabled. These
are local checks; CI and mandatory remote merge gates remain unchanged.

## Python environment and quality checks

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) once,
then run from the repository root:

```sh
uv sync --locked
```

uv creates and manages the ignored `.venv` automatically; manual creation
or activation is unnecessary. `.python-version` selects Python 3.12 for
local setup and CI, and uv can download it if needed. Dependencies are
listed in `pyproject.toml`, with resolved versions committed in `uv.lock`.
The framework choices from [#41](https://github.com/farisabujolban/lootern/issues/41)
are recorded in [ADRs 004 through 008](docs/design/README.md#architecture-decisions)
and implemented in the synthetic integration proof of concept.

Use Ruff for Python formatting, import sorting, and common error checks:

```sh
uv run ruff check . --fix
uv run ruff format .
```

Review the resulting changes. To check without modifying files:

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked deptry .
uv run --locked vulture
uv run --locked python scripts/verify_python_checks.py
```

The pre-push check validates the hook configuration and runs Python checks
and enforcement probes locally. The single GitHub job runs Ruff lint,
formatting, and backend unit tests on pull requests targeting `main`, or on
manual dispatch. It installs locked Python dependencies and uses deterministic
provider substitutes, without PostgreSQL, Node, or Docker. There is
no push trigger, so an update to an open PR starts only one job. Superseded
runs are cancelled and each job has a three-minute timeout. The Ruff
configuration targets Python 3.10-compatible syntax and
excludes downloaded data and Markdown; SQL is outside these checks.

Mypy 2.4.0 checks `apps/api/app`, fixture maintenance in `scripts/poc.py`, the
image/database/enforcement and security check scripts, fixture migrations, and `tests`.
It checks untyped function bodies and rejects partial annotations. Application
functions require annotations, parameterized generics, and typed returns.
Contracts, settings, the injectable chat service, database options, and tool
boundaries have explicit types. There are no missing-import or error
suppressions. LangChain middleware states and Psycopg/JSON values still use
localized `Any` types where library interfaces allow dynamic content.
The older `inspect_datasets.py` and `validate_catalogs.py` analysis scripts
remain outside this initial mypy scope.

Deptry 0.25.1 scans application, maintenance, migration, and analysis imports.
Its default test exclusion permits development-only test imports. `app` and
`scripts` are first-party modules. Pydantic and langchain-core are direct
runtime dependencies; uvicorn has a DEP002 exception because the package
scripts and Docker CMD invoke its CLI. The catalog validator's NumPy and
Matplotlib dependencies belong to the optional `analysis` extra. Install them
with `uv sync --locked --extra analysis` when running that script. Normal
installs and the application image omit this extra.

Ruff retains its existing rules and formatter and adds naming, McCabe
complexity, and security rules through `N`, `C90`, and `S`. The complexity
limit is 10. Startup and error-handler registration are separate functions so
the app factory meets that limit. The catalog audit's `validate` function has
one C901 exception pending a separate parsing/reporting refactor. S101 is
allowed only under `tests/`. Inline S603/S607 exceptions cover reviewed Docker
and explicit developer-command argument lists without a shell; S310 exceptions
cover the built-image check's loopback HTTP calls. The enforcement script also
has one S603 exception for its fixed checker modules and temporary fixtures.

The enforcement script verifies valid fixtures first, then requires expected
diagnostics for invalid application types, untyped function bodies, missing
annotations, all four dependency violation classes, naming, complexity, security, and
unused Python code. It removes its temporary application files even on failure.
These checks implement the Python contracts and workflow under ADRs
[006](docs/decisions/006-use-fastapi.md) and
[008](docs/decisions/008-use-pnpm-uv-turborepo.md).

To add an agreed dependency, use `uv add package-name`; use
`uv add --dev package-name` for development tools. Commit the updated
`pyproject.toml` and `uv.lock` together. Use `uv sync --locked` after pulling
changes; use `uv sync` when intentionally updating dependency metadata.

## Git hooks and commit messages

Python developer tools use uv. Frontend tools use Node.js and pnpm.
After cloning or pulling dependency changes, run the following. Frontend
checks require Node 22.22.0 and pnpm 10.29.2, as described in the
[integration setup](experiments/integration-poc/README.md#first-time-setup).

```sh
uv sync --locked
pnpm install --frozen-lockfile
pnpm secrets:install
uv run --locked --no-sync pre-commit install
```

The configuration installs pre-commit, pre-push, and commit-msg hooks.
Gitleaks scans staged changes before commits, with secrets redacted in its output.
The pre-push hook runs `pnpm verify:push` on every push, including changes to
tests, scripts, and configuration. It checks Python lint, formatting, types,
dependencies, and Vulture unused-code checks; frontend types, lint, formatting,
and Knip unused-code checks; Python and frontend enforcement probes; backend
and frontend coverage tests with a disposable PostgreSQL server; staged-secret scans, secret-detection probes, full-history scans, and
the locked Python dependency audit; the frontend build; and production-image
build and startup checks.
It stops at the first failure. Docker must be running. The image gets a unique
tag that is removed after the check. Existing images, databases, and volumes
are preserved. Tests use deterministic provider substitutes. The Docker build
can download base images and locked dependencies when they are absent from
the local build cache. See the
[frontend check and fix commands](experiments/integration-poc/README.md#checks-and-built-serving).
Commitizen checks commit messages, for example `feat(search): add genre filters`.
Use standard types such as `feat`, `fix`, `docs`, `test`, `refactor`, `ci`, and
`chore`. The previous CanCrops-specific `tests`, `types`, and `nit` aliases are
not used; use `test`, `refactor`, or `chore` as appropriate.

Hooks reuse installed uv, pnpm, and repository-local Gitleaks tools.
`pnpm secrets:install` downloads the checksum-pinned scanner into the ignored
`.tools/` directory. The pre-push runner disables
automatic uv syncing, including inside Turborepo tasks. Prepare dependencies
with the locked install commands before pushing. Docker builds use their own
locked dependency installs.
Refresh them with the locked install commands above when dependencies change. Each clone needs
its own one-time `pre-commit install`. To run the same quality checks manually:

```sh
uv run --locked --no-sync pre-commit run --all-files --hook-stage pre-push
```

Run `pnpm verify:push` directly for the same complete local check. It checks
the current working tree, so commit the intended changes and keep the tree
clean before pushing. Each clone needs its own hook installation. Hooks can
be bypassed and do not run for edits made in GitHub or dependency-bot branches.
For those PRs, check out the branch and run `pnpm verify:push` before merging.
If checks must be bypassed, document the skipped checks, reason, and alternative
verification in the PR description.
CI covers Ruff and backend unit tests. Frontend checks, PostgreSQL integration,
and production builds still require the local pre-push check.
Commit messages are checked locally; remote merge enforcement remains separate.

Frontend tests, builds, and lint-enforcement probes run in the local pre-push
check. Run `pnpm --filter @lootern/web lint:verify` to verify rule
enforcement separately. `pnpm knip` scans workspace dependencies, unused files,
and exports; `pnpm knip:verify` verifies unused-code and broken-import failures.
Both run before pushing. Run `pnpm react-doctor` for the separate pinned,
advisory React review. It keeps diagnostics visible without blocking on them
and runs outside the hook and CI. See the
[frontend analysis scope and reviewed findings](docs/design/frontend-analysis.md)
for entry points, the uv exception, React Doctor overlap, and upgrade checks.
These checks implement the frontend tooling under
[ADR 007](docs/decisions/007-use-react-typescript-vite.md) and the shared
workflow under [ADR 008](docs/decisions/008-use-pnpm-uv-turborepo.md).

## Security checks

After the locked uv and pnpm installs, install Gitleaks once per checkout and
run these checks individually from the repository root:

```sh
pnpm secrets:install
pnpm secrets:staged
pnpm secrets:verify
pnpm secrets:history
pnpm audit:python
```

Gitleaks 8.30.0 uses the upstream default rules through `.gitleaks.toml`.
The installer supports macOS and Linux on x64 and ARM64 and verifies the
release archive against a committed SHA-256 value before writing its binary.
Every scan requires this pinned version and redacts secret values. The staged
command is also the shared pre-commit hook. The verification command creates a
disposable Git repository, detects a synthetic token in staged changes, then
deletes it from the current files and verifies detection in history. It also
checks clean inputs and redaction without tracking the synthetic token.

The history command scans all locally available refs and rejects shallow
checkouts. The pre-push hook runs staged scanning, disposable detection and
redaction probes, the full-history scan, and the locked Python dependency audit
on every push. Install the scanner explicitly before pushing and use a full
Git checkout. These checks run locally rather than in CI.
No false-positive exceptions or historical baselines are currently needed.
Review any future exception narrowly against a specific synthetic finding;
do not exclude whole source or test directories to hide findings.

The API's `audit:python` wrapper runs pip-audit 2.10.0 against a temporary,
hashed `uv export --locked --all-extras --all-groups --no-emit-project`
requirements file. This covers locked runtime dependencies, all development
groups including the auditor, and optional analysis dependencies. It evaluates
environment markers for the running Python and platform, which the command
prints. The pre-push audit uses the local Python and platform. A single run
does not audit versions selected only by other Python/platform markers. The export retains their pins
for runs on those environments. It audits dependencies without installing
the optional analysis extra, resolving new versions, or changing `uv.lock`.

The audit queries PyPI advisories with strict collection and a fresh temporary
HTTP cache on every invocation. Findings, export errors, and scanner/network
failures return a failing status. There are no ignored vulnerabilities or
automatic fixes. The pre-push audit requires network access. A service outage
or collection failure blocks the push rather than counting as a clean result.
Advisory results are never Turborepo task outputs or cached proof of a clean audit.

History scans and network-dependent audits run in the pre-push hook and stay
outside `pnpm check` and application startup. These checks implement the repository
workflow under [ADR 008](docs/decisions/008-use-pnpm-uv-turborepo.md). Installed
hooks and passing CI do not establish remote merge enforcement, which remains
tracked in [#44](https://github.com/farisabujolban/lootern/issues/44).

## Application tests and production startup checks

After the locked uv and pnpm installs above, run from the repository root:

```sh
pnpm test:unit
pnpm --filter @lootern/web test
pnpm test:integration
pnpm test:isolated
pnpm test:coverage
pnpm build
docker build --tag lootern-poc:ci .
pnpm test:image
```

`test:unit` runs backend API, agent, and settings tests without a database or
provider. Web tests use Vitest, jsdom, and React Testing Library to check input,
pending/duplicate sends, plain-text answers, retry, and response validation.
`test:integration` needs running Docker and creates a new PostgreSQL 17.11
container with temporary storage, a random loopback port, generated credentials,
and separate owner/reader roles. It removes that container on success or failure.
It uses no developer volume or environment file. Missing Docker or PostgreSQL
fails the command. `test:isolated` provisions the same server and runs root
`pnpm test`, which dispatches both apps through Turborepo without caching.
Tests use deterministic provider substitutes and make no AI provider calls.

The local pre-push check runs backend and frontend tests, PostgreSQL
integration tests, the frontend build, and production-image startup checks.
Backend unit tests also run in the single CI job; frontend, database, and
production-image checks run locally. The image
check verifies the page and referenced assets, OpenAPI and interactive docs,
invalid-request errors, and `/health`. It checks non-root execution and startup
failures for missing assets, missing credentials, and invalid ports. Only dummy
application credentials reach the smoke-test container. Health does not establish
database or provider availability. Live AI checks remain manual and opt-in,
with results recorded in the relevant PR. The
[integration design](docs/design/database-access.md#verification-boundaries-and-historical-evidence)
links historical evidence and its limitations.

These checks implement the existing choices in ADRs [004](docs/decisions/004-use-psycopg3.md),
[005](docs/decisions/005-use-langchain.md), [006](docs/decisions/006-use-fastapi.md),
[007](docs/decisions/007-use-react-typescript-vite.md), [008](docs/decisions/008-use-pnpm-uv-turborepo.md),
[009](docs/decisions/009-use-alembic-sql-migrations.md), and
[010](docs/decisions/010-containerize-built-application.md).
See the [experiment check instructions](experiments/integration-poc/README.md#checks-and-built-serving)
for scope and optional use of an explicitly configured test server.

## Application coverage and unused Python code

Run `pnpm test:coverage` to collect backend unit/integration and frontend
coverage using the disposable PostgreSQL server. Docker must be running.
The pre-push suite uses this command once in place of `test:isolated`.
Python reports are in `coverage/python/html/index.html` and
`coverage/python/coverage.xml`. Web reports are in
`apps/web/coverage/index.html`, with LCOV and JSON summaries beside them.
Both tools print terminal summaries and include unimported application files.
Reports replace earlier results and remain ignored by Git. No coverage
percentage threshold is configured.

Run `uv run --locked vulture` or
`pnpm --filter @lootern/api unused:check` for the unused Python scan.
`pnpm check` includes it, and the existing Python enforcement command verifies
that an unused application function fails. Framework callbacks and serialized
fields have explicit reviewed exceptions in `vulture_allowlist.py`.

The [coverage and Python analysis record](docs/design/coverage-and-unused-python.md)
documents measured paths, exclusions, report formats, framework exceptions,
historical measurements, and test gaps. It preserves the earlier generator
assessment; [generated API types](#generated-api-types) now replace duplicated
static types while the fetch function and runtime response validation remain
handwritten.
Coverage and Vulture run locally before pushing. The existing CI job still runs
Ruff and backend unit tests.

## Dependency updates and pull requests

Dependabot proposes weekly updates for uv-managed Python dependencies and
GitHub Actions. Review these pull requests, run `pnpm verify:push` locally
on the PR branch, and wait for `lint-and-test` to pass before merging.
Bots do not run your local hooks. Dependency versions come from `pyproject.toml` and
`uv.lock`, so Ruff configuration does not duplicate a version constraint.

The recorded branch-protection check found enforcement unavailable for this
private repository on the account's plan. [#44](https://github.com/farisabujolban/lootern/issues/44)
tracks reconfirming support and configuring required reviews and checks.
Until enforcement is configured and verified, use pull requests and passing
checks as the team review procedure; installed local hooks do not enforce
remote merges.

## Documentation conventions

Markdown is allowed in:

- `.agents/skills/`, including supporting skill references.
- `docs/decisions/` for ADR rationale, alternatives, consequences, and history.
- `docs/design/` for implementation contracts, source evidence, and validation.
- `docs/templates/` for reusable templates.
- Files named `AGENTS.md`, `README.md`, `proposal.md`, or `midterm-report.md`.

AGENTS.md owns instructions for coding assistants; application-agent requirements
belong in the proposal and application design. READMEs should explain or navigate
their directory. Keep the architecture
index in [docs/design/README.md](docs/design/README.md) and setup commands in
the relevant README. Link to the owning document instead of repeating it.
Keep task plans and routine verification logs in issues or PRs; the templates
can be copied there. Add verification evidence with its tested commit,
commands, platform, and limits.

Before moving content, check it against implementation and configuration.
Correct stale current-state claims and remove duplication or obsolete guidance.
Keep historical observations dated, preserve submitted scope and decision
rationale, and link to a fixed commit when retiring detailed evidence.
Changing an architectural choice requires a successor ADR rather than silently
rewriting the earlier decision.

## Contributor workflow

1. Agree on database names and data mappings before finalizing SQL work.
2. Assign owners for database work, application features, verification, and reports.
3. Use branches and pull requests for teammate review.
4. Keep the design, diagrams, and reports consistent with the implementation.
5. Rehearse the completed SQL scripts in order on a fresh dedicated database.

Keep credentials and personal data out of Git. Use synthetic data where
appropriate and document the sources of imported records.
