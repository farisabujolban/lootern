# Proof-of-concept verification

Verified locally on October 13, 2026, America/Phoenix, on macOS with Python 3.12.3, uv 0.12.23, Node 22.22.0, pnpm 10.29.2, Turborepo 2.11.8, and PostgreSQL 17.11.

| Check | Result |
| --- | --- |
| Locked Python and pnpm installation | Passed; Python runs in the root uv environment. |
| Root workspace checks | Ruff lint/format and TypeScript checks passed. |
| Focused automated tests | All 9 tests passed. |
| Initial fixture | Game and HasDLC were created; one synthetic row was read through parameterized Psycopg SQL. |
| DLC-drop migration | HasDLC disappeared; Game and its row survived. Repeat upgrade and seed checks passed. |
| Failed migration | Test DDL and revision changes rolled back together. |
| Reader role | Writes were denied; reads recovered after an error. |
| LangChain execution bounds | One schema tool succeeded; repeated tool requests stopped after two model calls. |
| Typed API and OpenAPI | Validated success/error envelopes, custom 422 response, docs routes, and request example passed. |
| Live React request | Real Gemini 3.1 Flash-Lite called the schema tool once and returned the Game structure through FastAPI to the page. |
| Live Swagger request | HTTP 200 with a real agent answer and synthetic-data limitation. |
| Built frontend serving | FastAPI served the built page and JavaScript; unknown API paths remained JSON 404 responses. |
| Credential exclusion | The configured key was absent from frontend JavaScript and tracked/unignored repository files. |
| Task shutdown | Stopping Turborepo closed both Vite and FastAPI. |

Google rejected Gemini 2.5 Flash for this new key. Gemini 3.8 Flash returned temporary high-demand errors. Gemini 3.1 Flash-Lite completed these October 13 live checks and was the default at that time. There is no automatic fallback or retry. Provider availability can still vary.

The test databases were independently named and removed. The dedicated proof-of-concept container and one-row fixture remain available for local use. The normal Compose setup, existing database volumes, production SQL placeholders, March inputs, and original diagram were preserved. Windows/WSL 2 and hosted CI execution were not verified.

The October 13 verification preceded publication of the proof of concept; no public deployment was performed.

## October 14 model update

Gemini 3.1 Flash-Lite returned repeated HTTP 503 high-demand errors, including on a tiny direct provider request independent of the application. An initial application attempt also hit a provider timeout. These observations establish current availability failures, not model retirement.

Gemini 3.5 Flash-Lite completed a direct request and the real LangChain schema-tool pipeline. A browser request through React and FastAPI returned HTTP 200 in approximately 1.6 seconds, with one actual schema-tool call and the Game columns and constraints. It is now the source default. `GEMINI_MODEL` still permits an explicit override; no automatic fallback or retry was added.

After changing the source default, normal `pnpm dev` startup without a model override selected Gemini 3.5 Flash-Lite. A fresh browser question completed with HTTP 200 in approximately 1.7 seconds and one schema-tool call. Ruff lint/format and frontend TypeScript checks passed; all 12 automated cases passed, including three settings cases for an unset model, an empty override, and an explicit model override. Existing credentials and database volumes were preserved.

## October 14 container delivery

The root multi-stage Dockerfile built `lootern-poc:local` from pinned official Node/Python/uv image digests and both lockfiles on Docker Engine 29.8.2, Compose 5.6.0, and Linux/ARM64. The build context contained only allowed dependency metadata and application source; host dependencies, existing build output, credentials, and datasets were excluded. The final image was approximately 279 MB and ran as UID/GID 10001 with one Uvicorn worker, built React assets, and no Node or uv executable.

The isolated Compose `app` profile ran on loopback port 8080 beside the existing fixture database. The app used `db:5432` and `lootern_poc_reader`; it received no owner password and contained no host environment files. The configuration/asset health probe made no model call. The built page, JavaScript, CSS, Swagger UI, ReDoc, and OpenAPI returned HTTP 200. Unknown API routes returned JSON 404 and blank requests returned typed 422 errors.

A real browser question completed the LangChain/Gemini 3.5 Flash-Lite pipeline with HTTP 200 and one schema-tool call. Host Vite/FastAPI processes were then stopped. Only the app container was recreated and became healthy; the database container ID and mounted volume were unchanged, and the one synthetic row passed the Psycopg check. Another real browser request succeeded after replacement, confirming the pipeline did not depend on the host development servers.

Ruff lint/format and frontend TypeScript checks passed, and all 15 automated cases passed. Added cases cover reader-only container settings and service-network connectivity, missing-asset startup rejection, and health behavior without provider calls. The normal project Compose file, existing credentials, production SQL, raw inputs, and other projects' database containers were preserved. Application startup performed no migrations, seeding, or resets. Windows/WSL 2, Linux/AMD64, hosted CI, and public deployment were not exercised.

## Tailwind styling and checks, October 15, 2026

The page now uses Tailwind CSS 4 through Vite, following ADR 007. A frozen pnpm
install, root `pnpm check`, root `pnpm build`, hook configuration validation,
and the frontend pre-push hook passed. Deliberate class errors confirmed that
unknown, conflicting, duplicate, deprecated, and noncanonical classes fail lint.
The Prettier plugin sorted class lists and produced repeatable output.

Browser inspection covered the built page at desktop size and a 390-pixel
viewport, with no horizontal overflow at that width. A whitespace-only question
kept submission disabled. The existing Dockerfile built the Tailwind frontend
successfully for Linux/ARM64 in a separately tagged image. Running application
and database containers were preserved. Backend tests and live Gemini requests
were not rerun for this styling and tooling change.

## shadcn/ui controls, October 15, 2026

The chat now uses the selected Button, Textarea, ScrollArea, and Alert component
source from shadcn/ui's New York Tailwind 4 registry. Imports use the local
`cn()` helper and focused Radix dependencies. TypeScript and Vite resolve the
same `@/` alias. The semantic theme uses charcoal backgrounds, grey panels,
off-white text, and Lootern's gold accents.

Frozen pnpm installation, root `pnpm check`, root `pnpm build`, and hook
configuration validation passed. Temporary invalid utilities in both `cn()`
and nested `cva()` variants were rejected by the existing Tailwind lint rules;
the temporary probe was removed. Prettier checks include these shared helpers.

Headless Chrome exercised the built page at widths of 1440, 390, and 320 pixels.
Checks covered whitespace-only input, visible keyboard focus, native Enter
newlines, trimmed request payloads with empty history, disabled controls while
pending, duplicate-submit prevention, success and limitation notes, typed
failure alerts, preserved questions, and successful resubmission. HTML-like
answer text remained literal. There were no page JavaScript errors or horizontal
overflow. Short answers occupied their natural height; long multiline answers
and long unbroken strings stayed within the bounded scroll area, and keyboard
scrolling reached later content. Desktop and narrow-screen screenshots were
visually inspected.

These browser checks intercepted the chat request with deterministic success
and failure responses. They did not exercise the database or make provider
calls. The existing Dockerfile also built the updated frontend for Linux/ARM64
as the separate image `lootern-poc:pr55-shadcn`. Running containers and database
volumes were preserved. Backend tests, live Gemini requests, other browsers,
and a fresh container runtime check were not rerun for this frontend change.

## Frontend lint and strict settings, October 15, 2026

Step 1 of the development quality plan extends the checks under ADRs 007 and
008. A frozen pnpm install with strict peer dependency checking passed on
Node 22.22.0 and pnpm 10.29.2. Frontend `check`, `lint:verify`, and `build`
passed. Both TypeScript projects explicitly enable strict mode. Existing
Tailwind checks and Prettier class sorting remain enabled.

The enforcement check invokes the actual ESLint command on temporary files in
both `src/` and `tests/`. Unsafe JSON assignments, conditional Hooks, missing
effect dependencies, missing image descriptions, and duplicate Tailwind classes
produced their expected rule diagnostics and a failing exit status. Valid
components passed; JavaScript configuration correctness and generated-output
exclusions also passed. The frontend workflow runs this same check in CI.

Parsed API JSON now starts as `unknown` and is narrowed before access. A local
deterministic smoke check passed for valid success, malformed success bodies,
typed server errors, and fallback errors. No database or provider was needed.
Browser accessibility, backend tests, container startup, and live provider
requests were not rerun for this lint increment. Frontend behavior tests remain
in step 2.


## Tests and built startup, October 15, 2026

Step 2 of the development quality plan adds test and startup checks under
ADRs 004 through 010. Work started at `0bae9f8`, the merge of frontend quality
step 1. The submitted proposal, production SQL, existing fixture revisions,
developer credentials, running application, and database volumes were preserved.

Verified locally on macOS with Node 22.22.0, pnpm 10.29.2, Python 3.12.3, uv
0.12.23, and Docker Desktop:

- Locked `uv sync` and frozen pnpm install with strict peer checks passed.
- Root `pnpm check`, `pnpm build`, and frontend `lint:verify` passed.
- Backend unit selection passed 13 tests without PostgreSQL or Gemini.
- `pnpm test:isolated` provisioned PostgreSQL and executed root `pnpm test`
  through Turborepo.
  Both apps ran without caching: 20 pytest tests and 12 Vitest tests passed.
  Seven backend tests require PostgreSQL, including maintenance/reader role
  privileges, migration upgrades and rollback, preserved rows, reader write
  denial, schema-tool invocation, API integration, and execution limits.
- With the database port deliberately unavailable, an integration test failed
  with a fixture error and no skip. A deliberately failing child command
  retained its exit status and the runner removed its temporary container.
- `docker build --tag lootern-poc:step2 .` passed with the existing Dockerfile
  and locked dependency installs, producing the Linux/ARM64 app image.
- `uv run --locked python scripts/check_image.py lootern-poc:step2` passed.
  The image served HTML, its referenced JavaScript/CSS, OpenAPI, Swagger UI,
  ReDoc, typed 422 errors with matching request identifiers, and ready health.
  It ran non-root without an owner credential. Separate containers exited
  unsuccessfully with the expected reason for missing assets, missing reader
  credentials, missing provider credentials, and an invalid database port.

The integration runner uses PostgreSQL 17.11 with a pinned multi-platform image
digest, random job-local credentials, a nonsuperuser maintenance role with
CREATEDB, a restricted reader, and memory-backed storage on a random loopback
port. Both successful and failing checks removed their own temporary containers.
No developer database was used. The smoke check supplied dummy application
credentials only and made no valid chat request or database/provider call.
Health establishes configuration and asset availability only.

GitHub-hosted CI passed on October 15, 2026, America/Phoenix, for commit
`f8ea0eb9f52a14ada5ff4a6f877360795e309470`:

- [Application tests](https://github.com/farisabujolban/lootern/actions/runs/38835932113)
  passed backend unit tests, PostgreSQL integration tests, and the production-image
  build and HTTP/startup checks on the hosted Ubuntu runner.
- [Frontend quality](https://github.com/farisabujolban/lootern/actions/runs/38835932257)
  passed type, lint, formatting, lint-enforcement, Vitest, and build checks.
- [Python quality](https://github.com/farisabujolban/lootern/actions/runs/38835932174)
  passed hook configuration validation and the shared quality hooks.

These hosted results supplement the local macOS and Linux/ARM64 checks above.
No live Gemini calls, browser visual review, Windows, or WSL checks were performed
for this increment. The earlier live-provider verification above remains separate
from these deterministic results.

## Python types and dependencies, October 15, 2026

Step 3 started from `892e145`, the merge of application-test step 2. It implements
checks under ADRs 006 and 008 using mypy 2.4.0, deptry 0.25.1, and the existing
Ruff 0.17.0. The [root Python instructions](../../README.md#python-environment-and-quality-checks)
record the checked scope and exceptions. The two older dataset-analysis scripts
remain outside the initial mypy scope; deptry includes their imports. NumPy and
Matplotlib are optional analysis dependencies and stay out of normal app installs.

Verified locally on macOS with Python 3.12.3, uv 0.12.23, Node 22.22.0,
pnpm 10.29.2, and Docker Desktop:

- Locked uv and frozen pnpm installs passed.
- Root `pnpm check` passed, including mypy on 19 source files, deptry on 16
  application/maintenance/analysis files, Ruff lint/format, and frontend checks.
- Hook configuration validation and both pre-commit and pre-push hook stages
  passed with the new Python checks and existing frontend checks.
- `pnpm --filter @lootern/api check:verify` passed. Valid fixtures passed first.
  Wrong contract arguments, invalid assignments in untyped bodies, and missing
  application annotations failed mypy. Missing, unused, transitive-only, and
  development-only imports failed the corresponding deptry checks. Invalid
  naming, complexity over 10, application assertions, and `eval` failed Ruff.
  Temporary fixture files were removed.
- `pnpm test:isolated` passed all 20 pytest and 12 Vitest tests. A separate
  backend integration run also passed all seven PostgreSQL cases. Both runs
  created and removed their own temporary database servers.
- `docker build --tag lootern-poc:python-quality-step3 .` built the Linux/ARM64
  image with frozen pnpm and locked runtime-only uv dependencies.
- `uv run --locked python scripts/check_image.py lootern-poc:python-quality-step3`
  passed HTTP serving, referenced assets, API documentation, validation, health,
  non-root execution, and missing-asset/credential/invalid-port startup checks.

These checks used synthetic data and dummy provider credentials, with no live
Gemini calls. They preserved developer environment files, databases, and volumes.
The settings loader remains a dataclass; its Pydantic Settings migration is
still step 6. No browser visual review, Windows, or WSL checks were performed
for this increment. Hosted CI results are reported separately in the draft PR.


## Local checks and minimal CI, October 15, 2026

This change is based directly on main at `655288b`, independently of the
pending security-tooling PR. Verified on macOS ARM64 with Python 3.12.3,
Node 22.22.0, pnpm 10.29.2, and Docker Desktop:

- Locked uv and frozen pnpm installs passed without changing either lockfile.
- `pnpm verify:push` passed Python and frontend checks, both enforcement
  probes, all 26 pytest tests including seven PostgreSQL cases and six
  push-runner failure/cleanup cases, all 12 Vitest tests, the frontend build,
  and production-image build/startup checks.
- Configuration inspection confirmed exactly one PR/manual CI job, no push
  trigger, and one unconditional pre-push hook.

The test runners removed their temporary containers and the generated image
tag. No live provider calls or developer database changes were needed.
Hosted execution of the reduced workflow is reported separately in the PR.


The single CI job also runs backend unit tests with locked Python dependencies.
The CI command `uv run --locked --no-sync pytest -m "not integration" tests`
passed all 19 selected tests locally, with seven database integration tests
excluded by the marker. Ruff lint/format and Python enforcement probes passed.
Configuration inspection confirmed one Linux job, no duplicate push trigger,
and no Node, PostgreSQL, Docker, or live-provider step. Hosted timing for this
expanded job is recorded in the PR.

## Frontend unused-code and React review, October 15, 2026

Step 5 started from `ea033eb`, after the step 4 merge and the move to local
pre-push checks. The [frontend analysis record](../../docs/design/frontend-analysis.md)
documents Knip's workspace entries, reviewed removals, the uv exception, and
React Doctor's advisory assessment under ADRs 007 and 008.

Verified on macOS ARM64 with Python 3.12.3, Node 22.22.0, pnpm 10.29.2,
and Docker Engine 29.8.2:

- Locked uv setup and a forced frozen pnpm install passed. The production
  image also installed the final pnpm lockfile successfully on Linux/ARM64.
- `pnpm knip` passed without findings or configuration hints. The disposable
  `pnpm knip:verify` probe passed its reachability, unused-file/export/type,
  undeclared-dependency, and unresolved-import cases.
- `pnpm react-doctor` completed all 18 supported web files with zero errors
  and zero warnings after the unused export cleanup. Its JSON report marked
  the scan complete with no skipped checks. A temporary non-component function
  export produced a visible warning with advisory exit 0 and exit 1 when
  explicitly run with `--blocking warning`; the fixture was removed.
- `pnpm verify:push` passed Python and frontend checks, all enforcement probes,
  staged and historical secret scanning, and the locked Python dependency
  audit with no known vulnerabilities. It passed all 48 pytest and 12 Vitest
  tests using an isolated PostgreSQL server, then built the frontend and
  production image. Image checks passed page/assets, API documentation,
  validation, health, non-root execution, and required-startup failure cases.
- The hook tests confirm that either Knip command's failure stops the suite
  before image building and that React Doctor stays outside the blocking suite.
  Local documentation link checks passed for all 109 links inspected before
  adding this verification entry.

The test runners removed their temporary containers and generated image tag.
No live provider calls, browser visual review, Windows/WSL checks, or hosted
CI execution were performed for this increment. Existing developer environment
files, database containers, and volumes were preserved. CI configuration is
unchanged; the new enforced checks run locally before pushing.

## Pydantic Settings migration, October 16, 2026

Step 6 started from `bb23092`, after the merge of step 5. It implements the
settings migration under ADRs 006, 008, and 010. Pydantic Settings replaces the
manual dataclass loader and is a direct runtime dependency in `pyproject.toml`
and `uv.lock`. Python-dotenv remains transitive; no application code imports it.
This supersedes the dataclass status in the October 15 step 3 record.

Verified on macOS ARM64 with Python 3.12.3, Pydantic Settings 2.16.0,
uv 0.12.23, Node 22.22.0, pnpm 10.29.2, Docker Engine 29.8.2, and Compose 5.6.0:

- Before migration, 34 new settings/startup characterization cases passed
  against the original loader. After migration, those cases and five additional
  validation/path-isolation cases passed. Tests use temporary dotenv files and
  restored process overrides, without reading developer credentials.
- Locked uv and frozen pnpm installs passed. Explicit constructor credentials
  also took priority over process environment values in a separate probe.
- `pnpm verify:push` passed the full local suite. Python Ruff lint/format,
  mypy on 24 source files, deptry on 18 files, frontend checks, Knip, hook
  configuration validation, and Python/frontend/Knip enforcement probes passed.
- Staged and full-history secret scans, synthetic detection/redaction probes,
  and the locked Python dependency audit passed. The audit covered runtime,
  development, and optional dependencies for the current Python/platform markers
  and reported no known vulnerabilities.
- All 84 pytest tests passed, including seven PostgreSQL integration cases;
  all 12 Vitest tests passed. The database runner used its own temporary server,
  generated credentials, and separate maintenance/reader roles.
- Frontend and production-image builds passed. Image checks passed page/assets,
  API documentation, validation, health, non-root execution, and absence of owner
  credentials. Required startup rejected missing assets, missing reader/provider
  credentials, an out-of-range port, and a non-integer port. Failure logs contained
  neither supplied credentials nor the invalid port sentinel.

The pre-push suite remains the full local check. The existing single CI job
continues to run Ruff and backend unit tests; this change adds no CI jobs.
Tests made no live Gemini calls and performed no developer database maintenance.
The runners removed their temporary containers and image tag. Existing environment
files and database volumes were preserved. Python 3.10, Windows, WSL, and browser
visual review were not exercised in this increment. Hosted CI results are
reported separately in the draft PR.
