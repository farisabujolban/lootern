# Application coverage and unused Python checks

These checks extend ADRs [006](../decisions/006-use-fastapi.md),
[007](../decisions/007-use-react-typescript-vite.md), and
[008](../decisions/008-use-pnpm-uv-turborepo.md). The local pre-push suite runs
them through the existing task wrappers. The single CI job still runs Ruff
and backend unit tests without coverage or Vulture.

## Coverage scope and reports

`pnpm test:coverage` starts the existing disposable PostgreSQL fixture and
dispatches both applications' coverage tasks through Turborepo. It runs the
same backend unit/integration and frontend behavior tests as `test:isolated`.
The pre-push suite uses this command instead of running those tests twice.
Coverage tasks are uncached, and only the backend task receives the generated
fixture credentials. Tests use deterministic provider substitutes.

| Application | Measured source | Reports |
| --- | --- | --- |
| Python, pytest-cov 7.1.0 | `apps/api/app`, including unimported modules; branch coverage enabled | Terminal missing lines, `coverage/python/html/index.html`, `coverage/python/coverage.xml`; measurement data in `coverage/python/.coverage` |
| Web, Vitest and V8 provider 5.0.5 | `apps/web/src/**/*.{ts,tsx}`, including unimported modules | Terminal summary, `apps/web/coverage/index.html`, `lcov.info`, and `coverage-summary.json` in that directory |

Both configurations measure application code. Tests, maintenance and analysis
scripts, migrations, dependencies, build output, and tooling configuration are
outside that scope. Frontend CSS, images, and declaration files are also outside
the TypeScript measurements. Explicit exclusions reserve `apps/api/app/generated/`
and `apps/web/src/generated/` for generated artifacts; the web directory now contains OpenAPI declarations.
Handwritten shadcn/ui components and the untested browser entry point remain
included. Coverage output is ignored by Git and excluded from the Docker build
context. Each run replaces its application's previous report, without appending
earlier data. No coverage percentage or merge threshold is configured.

For a frontend-only report, run `pnpm --filter @lootern/web test:coverage`.
The API's `test:coverage` wrapper requires an explicitly configured disposable
fixture; prefer the root command to provision one safely. Ordinary `pnpm test`
and `pnpm test:isolated` remain available without coverage. A failed test or
coverage tool still fails the command and blocks the push.

## Vulture scope and reviewed exceptions

`uv run --locked vulture`, also exposed as
`pnpm --filter @lootern/api unused:check`, scans application code, every Python
script, fixture migrations, tests, and `vulture_allowlist.py`. It runs at the
default 60% confidence so unused functions and attributes remain visible.
`pnpm check` includes it in the backend task, so the pre-push suite runs it.
`scripts/verify_python_checks.py` checks a clean disposable application file,
then requires a failing result naming an unused function added to that file.

The initial scan found no code to remove after reviewing these dynamic uses:

| Code | Why it remains |
| --- | --- |
| FastAPI's nested exception handlers, middleware, chat and health handlers | Decorator registration invokes them without direct Python calls. API, validation, and startup tests exercise them. |
| Pydantic configuration, request/schema fields, validators, and source-hook arguments | Pydantic reads and serializes them or supplies the method's keyword arguments. Contract and settings tests cover those behaviors. |
| `ConnectionOptions` keys | The application unpacks them into Psycopg connection keyword arguments. Database tests use the restricted reader and maintenance credentials separately. |
| Alembic revision metadata and `downgrade` | Alembic discovers these names dynamically. Integration tests rehearse revisions and rejected rollback. |
| `Assets.handle_starttag` | `HTMLParser.feed` dispatches this override during the image asset check. |
| Fake LangChain model overrides and their `stop`/`run_manager` parameters | LangChain calls the model protocol, including keyword arguments; deterministic agent and integration tests use these substitutes. |
| `pytestmark` | Pytest reads the module-level integration marker during collection. |

The allowlist names each exception and its caller. It is static Vulture input,
not an executable module or an application import. There are no wildcard name,
decorator, or source-file suppressions. Vulture matches names across files,
even for qualified attributes, so these exceptions can also hide unrelated
definitions with the same spelling. Review the list when changing framework
entry points; a clean scan does not prove every remaining definition is used.
[Vulture's upstream guidance](https://github.com/jendrikseipp/vulture#handling-false-positives)
describes this exception mechanism and its static-analysis limits.

## Generated TypeScript reassessment

At PR 64, the assessment retained `apps/web/src/api.ts`. The implemented API
accepted only empty history and returned plain-text schema answers. The
[expanded chat contract](chat-application.md#proposed-chat-contract-and-conversation-state)
called for typed conversation turns, Markdown answers, and a concurrency
429 response that the baseline did not yet enforce. Production tool behavior
was also unfinished. Existing OpenAPI tests verified the operation identifier
and custom error envelope; web tests verified success/error handling and
malformed response rejection.

| Option | Effect on this application |
| --- | --- |
| Handwritten API module | Retains the small fetch function, empty-history request type, and runtime validation. Request/success types remain duplicated between Python and TypeScript. |
| [openapi-typescript](https://openapi-ts.dev/introduction), types only | Could replace duplicate static types while keeping the existing fetch and runtime checks. Adds a pinned generation command, schema export, task ordering, output ownership, and drift verification. |
| [Hey API generated SDK](https://heyapi.dev/docs/openapi/typescript/get-started) | Could replace types and request functions and configure a client. For the current single endpoint, adapting its transport and error behavior would add work beyond the duplicated types. Runtime response validation would still need to be retained or explicitly generated and tested. |

PR 64 deferred adoption until the implemented request/success/error
contract stabilized. That increment added no generator or generated files.
It established that `create_app().openapi()` could export the schema without
starting lifespan or contacting PostgreSQL or an AI provider. Subsequent adoption needed
a pinned generator, output ownership, export/generation/check ordering, and
reproducible drift checks in the local pre-push suite. Remote enforcement
remained separate under #44.

The subsequent types-only adoption and request-admission implementation are
specified in the [current chat design](chat-application.md#generated-frontend-types-and-validation).
They retain the fetch function and runtime validation while replacing static
request/response definitions with committed generated declarations. The
comparison above preserves the earlier assessment's reasoning; expanded
history, Markdown, and production tools remain separate work.

## Verification and measured gaps

On October 16, 2026, with Python 3.12.3, Node 22.22.0, pnpm 10.29.2, and
Docker Engine 29.8.2, locked installs and `pnpm test:coverage` passed 85 backend
tests, including seven PostgreSQL integration tests, and 12 frontend tests.
Python reported 277/290 covered lines, 95.52%, and 32/40 branches, 80%.
Web reported 42/43 covered lines, 97.67%, and 39/43 branches, 90.69%.
These measurements describe deterministic tests, not live-provider coverage.

Use the reports to prioritize subsequent behavior tests. Python gaps include
agent timeout/provider-busy/unusable-result paths, unavailable database/schema
errors, and several built-serving branches. The separate production image
checks exercise built serving in another process and are outside these
percentages. Web gaps include the browser bootstrap and alternate error/class
branches. No source paths were excluded to raise these measurements.

The complete `pnpm verify:push` suite passed, including Vulture, checker
enforcement probes, Knip, security scans and the locked dependency audit,
coverage tests, the static build, and production-image serving/startup checks.
Disposable probes confirmed that unimported Python and TypeScript application
files appear at zero coverage, generated files stay out of both reports, and
non-application files stay out of Python measurements. The probes and their
reports were removed. Credential-free `create_app().openapi()` export also
passed without starting application services.
