# Lootern

CSE 412 group project: a Python web interface and LLM agent answer questions
about Steam games using PostgreSQL.

## Project context

- Read `docs/proposal.md` for the submitted scope and tools.
- Read `docs/design.md` for agreed decisions and links to pending decision issues.
- Dataset research, when present, is in `docs/dataset-mapping.md` and `docs/dataset-profile.json`.
- Python and PostgreSQL are specified. Track the web framework and orchestration decision in [#41](https://github.com/farisabujolban/lootern/issues/41); do not assume an open decision is approved.
- The midterm due October 23 requires DDL, SQL INSERT data, SELECT and INSERT/UPDATE/DELETE examples, a report, and a PostgreSQL console demonstration.

## Run locally

Use `.agents/skills/run-project/SKILL.md` when asked to start or verify this
project. The current runnable component is PostgreSQL; the Python app has
not been implemented. [The README](README.md#run-the-database) contains teammate setup and
console instructions.

`compose.yaml` defines the local database setup, which is merged into `main`.
Default connection: `127.0.0.1:5433`, database `steam`, user `steamdev`.
Actual settings come from the local environment and Compose configuration.

## LLM Agent Requirements

- Support game search/filtering, title comparisons, catalog/player trends, and recommendations based on shared genres or tags. Example requests are in [the proposal](docs/proposal.md).
- Access PostgreSQL through the proposed tools: `get_database_schema()` for available tables/columns, `search_games(keywords, filters)` for structured searches, and `execute_sql(query)` for analytical queries. These tools are not implemented yet.
- Use parameterized queries for structured search inputs. Validate generated analytical SQL as read-only before execution; a statement beginning with SELECT alone is not sufficient validation. Use a restricted database role for the analytical tool.
- Read-only analysis can include filters, joins, grouping, aggregations, and rankings against available data. The analytical tool must not perform writes, schema changes, or operations with side effects. Midterm INSERT/UPDATE/DELETE demonstrations are separate from this tool.
- Base answers on retrieved results. Explain empty results, missing data, and coverage limitations rather than inventing values or claiming a complete catalog.
- Read [design decisions](docs/design.md) and [dataset mappings](docs/dataset-mapping.md) before implementing queries. [Schema DDL](sql/schema.sql), [seed inserts](sql/seed.sql), and [query examples](sql/queries.sql) are currently placeholders; proposed entities are not evidence that tables exist.
- Track tool input/output contracts, error handling, SQL validation, and execution limits in [#42](https://github.com/farisabujolban/lootern/issues/42), and record agreed outcomes in `docs/design.md`. Do not present assumed formats or limits as agreed requirements.

### Implementation dependencies

Dataset selection, field mappings, and the relational schema must be resolved
before finalizing loaders and queries against real data. Agent integration
also needs an orchestration choice and defined tool contracts. Those later
agent choices do not block the midterm database work or independent research.

## Documentation structure

- Keep `docs/design.md` as the concise project overview and index of designs, decisions, and related issues.
- Put detailed behavior, data contracts, implementation plans, and acceptance checks in focused documents under `docs/design/`; link them from `docs/design.md` instead of embedding the full designs in the index.
- Use `docs/decisions/` for significant architecture decisions that need durable rationale, alternatives, and consequences. A design document does not automatically require an ADR.
- Keep diagram sources and previews in `docs/diagrams/`. Update relevant report summaries when scope changes, while preserving `docs/proposal.md` as the submitted-scope record.
- Inspect related open PRs when their documents establish structure or affect the same design. Preserve the distinction between proposed changes and merged or implemented behavior.

## Working conventions

- Keep proposed schema, dataset, and framework choices distinguishable from group decisions. Progress on independent work without treating pending decisions as blanket approval requirements.
- Preserve existing `.env` settings and database volumes. Startup should not reset the database or load schema/seed scripts automatically.
- Keep credentials and dataset files in `data/raw/` and `data/cleaned/` out of Git. Preserve raw inputs when writing cleaned outputs. Do not print passwords or connection strings containing them.
- The SQL files are placeholders until implemented. Do not report a complete application or populated database based only on a healthy container.
- Update relevant setup instructions when startup behavior changes and verify the affected commands.

## Python environment and quality checks

Use uv to manage the ignored `.venv`; run `uv sync --locked` for setup.
Dependencies are in `pyproject.toml` and resolved versions in `uv.lock`.
Commit both when changing dependencies through `uv add` or `uv add --dev`;
do not edit the lockfile manually. `.python-version` selects Python 3.12.
After changing Python code, run `uv run --locked ruff check .` and
`uv run --locked ruff format --check .`. See the README for setup and fixes.
