# Development quality and implementation plan

This design guides contributors implementing frontend and backend checks for
Lootern. Extend the existing pnpm, uv, Turborepo, pre-commit, and GitHub Actions
workflow so a clean checkout can check types, test behavior, and build and
start the application reproducibly. Adding this document implements none of
the remaining tools or checks.

The [design index](../design.md) records overall implementation state. The
[chat design](chat-application.md) defines application behavior; the
[integration design](database-access.md) defines the narrower synthetic fixture.
This plan does not block independent production schema, import, or report work.

## Existing implementation and remaining work

The October 15, 2026 inspection used
[main at eefeab4](https://github.com/farisabujolban/lootern/tree/eefeab46132467eb7300e4c2d94c9994629b412a)
and the separate, unmerged
[PR #55 at f536dd0](https://github.com/farisabujolban/lootern/tree/f536dd0e5c6d3bd72fa9f46ef7f91e41d4c44eca).
This is a code/configuration inventory, not a fresh runtime verification.
Recheck the target branch before implementation, especially if #55 changes.

| Area | On inspected main | Additional work |
| --- | --- | --- |
| Dependency management | pnpm and uv, committed lockfiles, Turborepo task wrappers | Retain these tools and update metadata with its lockfile. |
| TypeScript | Type-check and build scripts; TypeScript 6 enables strict checks by default | Make `strict: true` explicit in both app and Vite configurations. |
| Frontend lint and format | No ESLint or Prettier setup | #55 supplies Tailwind ESLint rules, Prettier, a pre-push hook, and frontend CI. Add general TypeScript, Hooks, and JSX accessibility rules afterward. |
| Frontend tests and analysis | No web test script | Add Vitest, then Knip and an advisory React Doctor scan. |
| Python lint and format | Ruff locally and in CI; selected rules are `E4`, `E7`, `E9`, `F`, `I`, and `B` | Review selected naming, complexity, and security rules; add mypy and deptry. |
| Backend tests | pytest API, agent, and database checks in `tests/test_poc.py` | Run them in CI with an isolated PostgreSQL fixture. |
| Runtime validation | Pydantic API and schema-result models; dataclass settings with manual validation | Declare directly imported dependencies; migrate settings to Pydantic Settings with behavior tests. |
| Security checks | No pip-audit or Gitleaks jobs | Add dependency vulnerability and secret scans. |
| Built delivery | Build commands, Dockerfile, and `/health` exist | Automate image, asset, API-documentation, and startup checks. |
| Later checks | No Vulture, coverage reporting, or generated TypeScript API types | Add when their prerequisites below are met. OpenAPI generation already exists. |

Sources: [Python dependencies and Ruff](../../pyproject.toml),
[web scripts](../../apps/web/package.json),
[API task wrappers](../../apps/api/package.json),
[hooks](../../.pre-commit-config.yaml),
[Python CI](../../.github/workflows/python-quality.yaml),
[tests](../../tests/test_poc.py), and
[settings](../../apps/api/app/settings.py).
The parser in [#55's ESLint configuration](https://github.com/farisabujolban/lootern/blob/f536dd0e5c6d3bd72fa9f46ef7f91e41d4c44eca/apps/web/eslint.config.mjs)
does not itself enable TypeScript correctness rules.
[TypeScript 6's strict default](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-6-0.html)
means omission of `strict` is not evidence that strict checks are disabled.

## Architecture references and documentation ownership

These additions implement the existing framework and tooling choices. No new
ADR is needed for the initial lint, type, test, or CI configuration. Reference
the applicable records without rewriting their historical rationale or
claiming that they selected every tool below.

| Reference | Implementation boundary |
| --- | --- |
| [ADR 006: FastAPI](../decisions/006-use-fastapi.md) | Pydantic contracts, pytest API checks, and code-generated OpenAPI. |
| [ADR 007: React, TypeScript, Vite](../decisions/007-use-react-typescript-vite.md) | Frontend types, component behavior, accessibility, and static builds. |
| [ADR 008: Repository tooling](../decisions/008-use-pnpm-uv-turborepo.md) | Dependency ownership, common task entry points, environment isolation, and uncached Python/integration tasks. |
| [ADR 004: Psycopg](../decisions/004-use-psycopg3.md), [ADR 005: LangChain](../decisions/005-use-langchain.md), and [ADR 009: Migrations](../decisions/009-use-alembic-sql-migrations.md) | Database/provider test boundaries, restricted access, and migration preservation. |
| [ADR 010: Container delivery](../decisions/010-containerize-built-application.md) | A built FastAPI/React image, explicit maintenance, and preserved database volumes. |

This document owns check scope, implementation order, and acceptance criteria.
The chat design owns HTTP, UI, and startup behavior. The integration design
owns the fixture and its maintenance. The README and experiment setup guide
document commands only after their implementation has been verified.

A future lasting policy about mandatory merge checks, coverage thresholds, or
exceptions may justify a separate ADR. GitHub workflow failures alone do not
establish branch-protection enforcement; that remains
[#44](https://github.com/farisabujolban/lootern/issues/44).
Assess mandatory API generation separately if it changes contract ownership or
adds a lasting build dependency. A routine generator choice may remain in the
chat design. Do not reserve an ADR number in advance.

## Implementation order

Each row is a reviewable implementation increment. Add its checks to CI as
part of that increment rather than postponing all CI wiring until the end.
Steps 1 and 2 are the first priority. Step 4 can proceed independently after
the existing workflow is confirmed.

| Order | Work | ADRs to reference | Design sections to implement against |
| --- | --- | --- | --- |
| 0 | Reconcile #55 and preserve its Tailwind, Prettier, hook, and CI work. | 007, 008 | [Frontend checks](#frontend-checks); [React interface](chat-application.md#react-and-shadcnui-interface). |
| 1 | Add general/type-aware ESLint, Hooks and JSX accessibility rules; make strict settings explicit. | 007, 008 | [Frontend checks](#frontend-checks); [repository workflow](chat-application.md#repository-and-development-workflow). |
| 2 | Run pytest in CI, add Vitest, and automate the production build and backend startup checks. | 004, 005, 006, 007, 008, 009, 010 | [Tests and built startup](#tests-and-built-startup); [fixture acceptance](database-access.md#minimum-acceptance-checks-and-handoff); [container delivery](chat-application.md#container-delivery). |
| 3 | Add mypy, deptry, direct dependency declarations, and selected Ruff rules. | 006, 008 | [Python types and dependencies](#python-types-and-dependencies); [repository workflow](chat-application.md#repository-and-development-workflow). |
| 4 | Add Gitleaks and pip-audit using the existing local/CI coordination. | 008 | [Security and execution](#security-and-execution); [repository workflow](chat-application.md#repository-and-development-workflow). |
| 5 | Add Knip; run and assess React Doctor before considering it a failing check. | 007, 008 | [Unused code and React review](#unused-code-and-react-review); [React interface](chat-application.md#react-and-shadcnui-interface). |
| 6 | Replace manual settings loading with Pydantic Settings while preserving environment and credential behavior. | 006, 008, 010 | [Settings migration](#settings-migration); [backend configuration](chat-application.md#backend-configuration-and-validation); [fixture container settings](database-access.md#container-delivery-for-the-same-experiment). |
| 7 | Add coverage reporting and Vulture; revisit generated TypeScript after the API stabilizes. | 006, 007, 008 | [Later checks](#later-checks); [OpenAPI contract](chat-application.md#openapi-and-interactive-api-documentation). |

### Frontend checks

Extend #55's flat ESLint configuration. Retain its Tailwind checks and Prettier
class sorting. Enable general JavaScript correctness rules,
[typescript-eslint's recommended type-aware rules](https://typescript-eslint.io/getting-started/typed-linting/),
[React's recommended Hooks rules](https://react.dev/reference/eslint-plugin-react-hooks),
and [JSX accessibility checks](https://github.com/jsx-eslint/eslint-plugin-jsx-a11y).
Configure TypeScript project information for typed linting. Cover application
and test files, with appropriate configuration-file handling and generated
output exclusions. Check plugin compatibility with the pinned ESLint and
TypeScript versions rather than installing unverified latest versions.

Keep Prettier responsible for formatting. Make `strict: true` explicit in
`tsconfig.app.json` and `tsconfig.node.json`; review extra options such as
`noUncheckedIndexedAccess` separately because they are not part of strict mode.
Keep runtime response validation in the API module. Static types do not prove
that a server returned valid JSON.

Complete this step when existing code passes type, lint, formatting, and build
checks, and representative unsafe type usage, invalid Hook usage, and invalid
JSX accessibility fail the intended checks. Confirm the same failures locally
and in CI. Linting supplements keyboard and browser checks; it cannot establish
that customized components are accessible.

### Tests and built startup

Keep pytest and FastAPI TestClient. Separate tests requiring PostgreSQL from
tests using an injected service so their prerequisites are explicit. Run both
groups in CI. Provision the existing isolated fixture in the runner, with
job-local credentials and separate owner/reader roles. Existing tests create
and drop temporary databases, so grant that ability only to the test
maintenance role. Never point CI at a developer database or reuse its volume.

Use deterministic LangChain/provider substitutes for routine tests. Cover
validation and typed errors, schema-tool invocation, migration rollback, and
reader write denial. Missing fixture setup must fail the integration job rather
than silently skipping that group. Keep actual Gemini checks opt-in and record
their results separately from deterministic tests.

Add [Vitest](https://vitest.dev/guide/) with a browser-like test environment and
React interaction helpers. Verify empty-input rejection, pending state,
duplicate-submit prevention, successful answers, error/retry behavior, and
malformed API responses. Add a non-watch web test script so root `pnpm test`
dispatches both apps. Test current empty-history/plain-text behavior; add
history and Markdown assertions when those features are implemented.

Build with locked dependencies, then build the existing application image.
Verify its page, referenced assets, OpenAPI, invalid-request response, and
`/health`; check startup failures for missing built assets and invalid required
configuration. Supply only application credentials to its normal runtime.
Valid chat behavior can use the injected service in API tests without adding
a test-only public route or requiring Gemini credentials in PR jobs.

The current health probe checks configured service state and built assets. It
does not prove database connectivity or provider availability. Database tests
and optional live-provider checks supply separate evidence. Complete this step
when a clean CI runner runs both test groups, web tests, the build, and startup
checks without modifying developer data.

### Python types and dependencies

Start with mypy through uv, using one checked-in configuration. It fits the
existing Python-managed workflow; Pyright remains a viable alternative if its
diagnostics or editor integration later justify changing tools. Running both
initially adds configuration and duplicate findings without an established
need. Follow [mypy's gradual adoption guidance](https://mypy.readthedocs.io/en/stable/existing_code.html).

Begin with application contracts, settings, and API/tool boundaries, then cover
maintenance scripts and tests. Check untyped function bodies and add explicit
annotations where inference cannot protect callers. Record the initial scope;
avoid blanket missing-import or error suppression that hides unchecked code.

Add [deptry](https://deptry.com/) across the application and maintenance code.
Declare `pydantic` and `langchain-core` directly because code imports them.
Distinguish runtime dependencies from test/development dependencies and account
for framework/CLI entry points before removing anything reported unused.
Use uv to update metadata and the lockfile together.

Retain Ruff's existing checks and formatter. Evaluate selected `N` naming,
`C90` complexity, and `S` security rules against actual findings. Choose and
document the complexity limit during implementation. Use narrow exceptions
for legitimate framework names or test assertions rather than disabling a
whole rule family globally. Complete this step when declared-scope type and
dependency checks pass locally and in CI, and intentional representative
violations fail.

### Security and execution

Keep pre-commit as the sole hook coordinator; adding Husky/lint-staged would
duplicate an existing responsibility. Keep fast, deterministic lint/format
feedback on commit or push. Run full tests, image startup, network-dependent
audits, and history scans in explicit commands and CI. Extend existing task
wrappers and document any new audit commands when they exist. Do not turn
normal `dev` or application startup into database maintenance.

Add [Gitleaks](https://github.com/gitleaks/gitleaks) for local staged changes and CI history scanning with sufficient
history fetched. Use redacted output, and review narrowly scoped false-positive
exceptions. Verify detection with a disposable synthetic fixture. Add [pip-audit](https://github.com/pypa/pip-audit)
against the locked Python dependency set, using an export or environment
derived from `uv.lock`. Report the exact dependency scope and audit failures.
Do not treat a scanner/network failure as a clean result or cache vulnerability
results as proof that the current database of advisories is unchanged.

Keep credentials out of web build variables and task logs. Retain read-only
repository permissions for checks unless a specific step requires more.
Pin added tools/actions and verify their supported runtimes. Passing CI and
installed local hooks remain distinct from remote merge enforcement under #44.

### Unused code and React review

Configure [Knip's workspace and entry points](https://knip.dev/overview/getting-started)
after tests exist, so application,
test, and tooling entry points are represented. Review findings before deleting
exports, dependencies, or files. Confirm the build and behavior tests after
removal.

Run a pinned [React Doctor](https://github.com/millionco/react-doctor) scan and
review findings alongside Hooks and accessibility lint. Start with an explicit
advisory command; assess overlap, false positives, and maintenance cost before
making selected rules fail CI. A score does not replace behavior tests or a
measured browser performance problem. Complete this step with reproducible
commands and a reviewed account of retained exceptions and remaining findings.

### Settings migration

Add [Pydantic Settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
as a runtime dependency through uv after step 2 establishes
startup tests. Preserve current fixture precedence: root `.env`, then fixture
`.env`, then process environment. Preserve `GOOGLE_API_KEY` before
`GEMINI_API_KEY`, explicit model overrides and the default model, valid port
bounds, secret-safe representations, and the database-name safety check.

The application requires reader credentials; maintenance requires owner
credentials separately. Retain that separation and the current development
versus required-built-startup behavior. Do not make importing the module require
production secrets. Add tests for missing values, invalid ports, precedence,
model fallback, maintenance-only requirements, and secret-safe errors before
replacing the loader. Remove python-dotenv only if no remaining direct use
needs it. Complete this step when those tests and container startup checks pass.

### Later checks

Add pytest-cov and Vitest coverage reporting after the meaningful tests in
step 2 exist. Separate application coverage from generated artifacts and record
excluded paths. Use measured gaps to choose subsequent work; no percentage or
merge threshold is established by this plan.

Run Vulture after Python annotations and dependency cleanup. Account for
FastAPI handlers, LangChain tools, validators, and Alembic entry points before
removing reported code. Use reviewed, narrow exceptions and rerun affected
behavior tests.

OpenAPI is already generated from FastAPI models. Revisit TypeScript generation
when the implemented request/success/error contract stabilizes. Compare a
types-only generator with a generated client and the current handwritten module.
If adopting generation, pin the generator, export the schema without live
database/provider requirements, define whether output is committed, wire task
ordering, and check reproducible regeneration and schema drift in CI. Preserve
runtime response validation. Update the chat design with the selected contract
and build obligations; reconsider the ADR boundary if they become consequential.

## Delivery and verification records

Keep each implementation increment small enough to review with its configuration
and behavioral fixes. Verify a clean locked install and affected checks, then
update the README, experiment setup, and design index with commands and behavior
actually demonstrated. Do not mark a tool implemented merely because its package
is installed. Include its scope, invocation, CI integration, and result.

If a new rule rejects valid existing behavior, investigate and fix the
configuration or document a narrow exception. Revert the affected configuration,
dependency metadata, and lockfile together if needed; preserve existing checks,
runtime behavior, and database volumes. This plan adds no schema migration or
automatic data operation.
