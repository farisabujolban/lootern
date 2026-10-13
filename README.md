# Lootern

<img src="docs/assets/lootern-wordmark.png" alt="Lootern — lantern logo and wordmark" width="720">

Lootern is a planned AI-powered Steam game explorer for discovering hidden gems,
comparing games, and exploring player statistics through natural-language queries.

A planned Python web application uses an LLM agent
and PostgreSQL to explore Steam games through natural-language search,
comparisons, recommendations, and player statistics.

**Contributors:** Arsene Babin, Diego Gayosso Hernandez, Faris Abujolban, Caden Foley.

## Project documents

- [Proposal](docs/proposal.md): submitted application scope, entities, data sources, and agent tools.
- [Design](docs/design.md): current decisions, implementation status, and links to decision issues.
- [Catalog decision](docs/decisions/002-catalog-source.md): March 2025 cleaned CSV
  as the sole catalog, with [source evidence](docs/catalog-selection.md) and a
  [planned import design](docs/design/catalog-import.md). Fronkon JSON is excluded
  from the import and is not a fallback; no catalog loader is implemented.
- [Dataset inspection](docs/dataset-inspection.md): inspected fields, mappings, coverage, and gaps; exact measurements are in [dataset-profile.json](docs/dataset-profile.json).
- [Midterm report](docs/midterm-report.md): implementation and verification template.
- [AI instructions](AGENTS.md): project context and working conventions.

## Project structure

```text
lootern/
├── README.md
├── AGENTS.md
├── pyproject.toml
├── uv.lock
├── .python-version
├── .env.example
├── .gitignore
├── compose.yaml
├── .github/
│   ├── dependabot.yml
│   └── workflows/python-quality.yaml
├── .agents/skills/run-project/SKILL.md
├── data/
│   ├── raw/                       Original downloaded CSVs
│   └── cleaned/                   Generated cleaning outputs
├── scripts/
│   ├── inspect_datasets.py        Historical 2019/monthly dataset inspection
│   ├── validate_catalogs.py       Selected March catalog validation
│   ├── clean_data.py              Planned: normalize and validate data
│   └── generate_inserts.py        Planned: convert cleaned records into SQL
├── sql/
│   ├── schema.sql
│   ├── seed.sql
│   └── queries.sql
├── app/
│   ├── main.py                    Planned: Python web interface
│   ├── agent.py                   Planned: LLM orchestration
│   ├── tools.py                   Planned: proposed agent tools
│   └── database.py                Planned: connections and queries
├── tests/
│   ├── test_clean_data.py         Planned: cleaning checks
│   └── test_tools.py              Planned: agent tool checks
└── docs/
    ├── proposal.md
    ├── design.md
    ├── dataset-inspection.md
    ├── dataset-profile.json
    ├── midterm-report.md
    └── diagrams/
        └── er-diagram.png         Planned: exported ER diagram
```

Files marked planned will be added when their implementation begins.
Empty folders contain `.gitkeep` markers so they appear in fresh clones.
Dataset files in `data/raw/` and `data/cleaned/` are excluded from Git;
keep the original inputs unchanged and write cleaning outputs separately.
Release documentation will be added under `docs/` when needed.

The planned data flow is:

```text
raw CSVs -> clean_data.py -> cleaned records -> generate_inserts.py
         -> sql/seed.sql -> PostgreSQL
```

Basic cleaning can proceed independently. Table mapping and insert generation
must follow the agreed relational schema. Application files remain independent
of the Python web framework until the group selects one.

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
Only PostgreSQL is runnable so far; the Python app is not implemented.
No custom Docker image is needed, and no schema or data loads automatically.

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
Schema, data imports, queries, and application behavior remain unimplemented.

### References

- [Official PostgreSQL image documentation](https://github.com/docker-library/docs/tree/master/postgres)
- [Official image tags](https://github.com/docker-library/official-images/blob/master/library/postgres)
- [Docker Compose environment settings](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)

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
The application framework and runtime dependency decision is tracked in
[#41](https://github.com/farisabujolban/lootern/issues/41).

Use Ruff for Python formatting, import sorting, and common error checks:

```sh
uv run ruff check . --fix
uv run ruff format .
```

Review the resulting changes. To check without modifying files:

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
```

GitHub validates the pre-commit configuration and runs the same shared
quality hooks on pushes and pull requests targeting `main`. The Ruff
configuration targets Python 3.10-compatible syntax and
excludes downloaded data and Markdown; SQL is outside these checks.

To add an agreed dependency, use `uv add package-name`; use
`uv add --dev package-name` for development tools. Commit the updated
`pyproject.toml` and `uv.lock` together. Use `uv sync --locked` after pulling
changes; use `uv sync` when intentionally updating dependency metadata.

## Git hooks and commit messages

Developer tools use Python and uv; Node.js and npm are not required.
After cloning or pulling dependency changes, run:

```sh
uv sync --locked
uv run --locked --no-sync pre-commit install
```

The configuration installs pre-commit, pre-push, and commit-msg hooks.
Ruff checks the repository before commits and pushes without rewriting files.
Commitizen checks commit messages, for example `feat(search): add genre filters`.
Use standard types such as `feat`, `fix`, `docs`, `test`, `refactor`, `ci`, and
`chore`. The previous CanCrops-specific `tests`, `types`, and `nit` aliases are
not used; use `test`, `refactor`, or `chore` as appropriate.

Hooks run tools from the existing uv environment and do not install packages.
Refresh it with `uv sync --locked` when dependencies change. Each clone needs
its own one-time `pre-commit install`. To run the same quality checks manually:

```sh
uv run --locked --no-sync pre-commit run --all-files
uv run --locked --no-sync pre-commit run --all-files --hook-stage pre-push
```

GitHub validates the hook configuration and runs the pre-commit-stage hooks.
Commit messages are checked locally. Local hooks are developer feedback; they
do not enforce remote branch protection or run application tests.

## Dependency updates and pull requests

Dependabot proposes weekly updates for uv-managed Python dependencies and
GitHub Actions. Review these pull requests and wait for `lint-and-format`
to pass before merging. Dependency versions come from `pyproject.toml` and
`uv.lock`, so Ruff configuration does not duplicate a version constraint.

GitHub currently does not support enforced branch protection for this
private repository on the account's plan. Pull requests and passing checks
are a group convention until a plan supporting private-repository branch
protection is enabled. The enforcement decision and follow-up are tracked in
[#44](https://github.com/farisabujolban/lootern/issues/44); this restriction
is not active yet.

## Contributor workflow

1. Agree on database names and data mappings before finalizing SQL work.
2. Assign owners for database work, application features, verification, and reports.
3. Use branches and pull requests for teammate review.
4. Keep the design, diagrams, and reports consistent with the implementation.
5. Rehearse the completed SQL scripts in order on a fresh dedicated database.

Keep credentials and personal data out of Git. Use synthetic data where
appropriate and document the sources of imported records.
