# Lootern

A Python web interface and LLM agent will answer questions
about Steam games using PostgreSQL.

## Project context

- Read `docs/proposal.md` for the submitted scope and tools.
- Read `docs/design/README.md` for agreed decisions and links to pending decision issues.
- Read `docs/catalog-validation/README.md` for selected-source evidence and
  reproduction, and `docs/design/metrics.md` for monthly-player mappings.
  `docs/dataset-profile.json` preserves the historical 2019/monthly inspection.
- Use the March 2025 cleaned catalog, Kaggle version 2, as the sole game source
  under [ADR 002](docs/decisions/002-catalog-source.md). Fronkon JSON is excluded
  from the import and is not a fallback. Read the [catalog import design](docs/design/catalog-import.md)
  before implementing March mappings; the older 2019 mappings are historical.
- Python and PostgreSQL are specified. Application ADRs 004–010 and the
  [full chat design](docs/design/chat-application.md) are available in this
  repository. The synthetic proof of concept implements the core stack;
  the full behavior remains unfinished. Track remaining production-tool and database-role work in #42/#43
  and do not infer approval from an imported design or an open issue.
- The database demonstration planned for October 23 includes DDL, SQL INSERT data, SELECT and INSERT/UPDATE/DELETE examples, a report, and a PostgreSQL console demonstration.

## Run locally

Use `.agents/skills/run-project/SKILL.md` when asked to start or verify this
project. The normal Compose setup runs PostgreSQL. The repository also has a separate
minimal integration proof of concept; follow
`experiments/integration-poc/README.md` for its application and fixture setup.
Its built app uses the `app` Compose profile and one FastAPI/React image; keep
fixture maintenance explicit and never pass owner credentials to the app. [The README](README.md#run-the-database) contains teammate setup and
console instructions.

`compose.yaml` defines the local database setup, which is merged into `main`.
Default connection: `127.0.0.1:5433`, database `steam`, user `steamdev`.
Actual settings come from the local environment and Compose configuration.

## LLM Agent Requirements

- Support game search/filtering, title comparisons, catalog/player trends, and recommendations based on shared genres or tags. Example requests are in [the proposal](docs/proposal.md).
- Access PostgreSQL through the proposed tools: `get_database_schema()` for available tables/columns, `search_games(keywords, filters)` for structured searches, and `execute_sql(query)` for analytical queries. Only schema lookup is implemented in the synthetic proof of concept; search and analytical SQL remain unimplemented.
- Use parameterized queries for structured search inputs. Validate generated analytical SQL as read-only before execution; a statement beginning with SELECT alone is not sufficient validation. Use a restricted database role for the analytical tool.
- Read-only analysis can include filters, joins, grouping, aggregations, and rankings against available data. The analytical tool must not perform writes, schema changes, or operations with side effects. Database INSERT/UPDATE/DELETE demonstrations are separate from this tool.
- Base answers on retrieved results. Explain empty results, missing data, and coverage limitations rather than inventing values or claiming a complete catalog.
- Read [design decisions](docs/design/README.md) and [catalog mappings](docs/design/catalog-import.md) and [monthly metrics](docs/design/metrics.md) before implementing queries. [Schema DDL](sql/schema.sql), [seed inserts](sql/seed.sql), and [query examples](sql/queries.sql) are currently placeholders; proposed entities are not evidence that tables exist.
- Track tool input/output contracts, error handling, SQL validation, and execution limits in [#42](https://github.com/farisabujolban/lootern/issues/42), and record agreed contracts in `docs/design/chat-application.md`. Do not present assumed formats or limits as agreed requirements.

### Implementation dependencies

The catalog choice is recorded; March field mappings and the relational schema
must be finalized before loaders and queries against real data. The proof of concept uses LangChain, but production agent integration
still needs finalized tool contracts and database permissions. Those later
agent details do not block the database work or independent research.

## Working conventions

- Keep the architecture overview and document index in `docs/design/README.md`.
  ADRs own decision rationale and history; designs own behavior and validation.
  READMEs own directory navigation and setup instructions.
- Markdown belongs only in `.agents/skills/`, `docs/decisions/`, `docs/design/`,
  `docs/templates/`, or files named `AGENTS.md`, `README.md`, `proposal.md`, or
  `midterm-report.md`. Keep task plans and verification logs in issues or PRs.
  A new README needs a directory-level purpose. Run `pnpm docs:check` after
  adding or moving documentation; `pnpm check` includes it.
- Check claims against code and configuration before consolidating documentation.
  Remove obsolete guidance and duplication; preserve dated evidence and submitted
  scope, with fixed historical links where the detail is no longer current.
- Keep proposed schema, dataset, and framework choices distinguishable from group decisions. Progress on independent work without treating pending decisions as blanket approval requirements.
- Preserve existing `.env` settings and database volumes. Startup should not reset the database or load schema/seed scripts automatically.
- Keep credentials and dataset files in `data/raw/` and `data/cleaned/` out of Git. Preserve raw inputs when writing cleaned outputs. Do not print passwords or connection strings containing them.
- The SQL files are placeholders until implemented. Do not report a complete application or populated database based only on a healthy container.
- Update relevant setup instructions when startup behavior changes and verify the affected commands.

## Python environment and quality checks

Run all pre-push checks before pushing. The pre-push hook runs the full local
suite through `pnpm verify:push`; Docker must be running. CI runs Ruff lint,
formatting, and backend unit tests, so it does not replace the full local suite.
If you must bypass the pre-push checks, document which checks you skipped,
why, and how you verified the change in your PR description. See the
[Git hook instructions](README.md#git-hooks-and-commit-messages) for setup.

Use uv to manage the ignored `.venv`; run `uv sync --locked` for setup.
Dependencies are in `pyproject.toml` and resolved versions in `uv.lock`.
Commit both when changing dependencies through `uv add` or `uv add --dev`;
do not edit the lockfile manually. `.python-version` selects Python 3.12.
After changing Python code, run `uv run --locked ruff check .` and
`uv run --locked ruff format --check .`. See the README for setup and fixes.
Run `uv run --locked mypy`, `uv run --locked deptry .`, and
`uv run --locked vulture` as well. The README
records the initial mypy scope, optional analysis extra, and narrow lint and
dependency exceptions. After changing check configuration, run
`uv run --locked python scripts/verify_python_checks.py` to verify enforcement.

See the README's security checks for the pinned Gitleaks installation required
by commit hooks. Run `pnpm secrets:verify` after changing secret scanning and
`pnpm secrets:history` for the explicit full-history scan. `pnpm audit:python`
audits locked runtime, development, and optional dependencies for the current
Python/platform markers. The pre-push suite runs staged-secret scans, detection
and redaction probes, full-history scans, and the locked dependency audit.
Install the pinned scanner, use a full Git checkout, and provide network access
for the audit. Keep these checks outside application startup and preserve
failing statuses. CI keeps the Ruff and backend unit-test checks from main.

Knip runs locally before pushing. Run `pnpm knip` and `pnpm knip:verify` after
changing frontend entries, dependencies, or Knip configuration. Use
`pnpm react-doctor` for the separate advisory React review. Review diagnostics
alongside Hooks/accessibility lint and behavior tests before removing code or
adding exceptions. See `docs/design/frontend-analysis.md` for the reviewed
scope and current findings; React Doctor is outside the blocking hook and CI.

`pnpm test:coverage` runs backend unit/integration and frontend coverage tests
with a disposable PostgreSQL server. The pre-push suite uses it once in place
of `test:isolated`. Coverage tasks are uncached and have no percentage threshold.
See `docs/design/coverage-and-unused-python.md` for report paths, measured scope,
explicit Vulture exceptions, and the generated TypeScript reassessment. Keep
coverage and Vulture in the local workflow; CI retains Ruff and backend unit tests.
