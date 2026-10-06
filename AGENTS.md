# Steam Dataset Application

CSE 412 group project: a Python web interface and LLM agent answer questions
about Steam games using PostgreSQL.

## Project context

- Read `docs/proposal.md` for the submitted scope and tools.
- Read `docs/design.md` for decisions and pending choices.
- Dataset research, when present, is in `docs/dataset-mapping.md` and `docs/dataset-profile.json`.
- Python and PostgreSQL are specified. The web framework and LangChain versus a custom function-calling loop remain undecided.
- The midterm due October 23 requires DDL, SQL INSERT data, SELECT and INSERT/UPDATE/DELETE examples, a report, and a PostgreSQL console demonstration.

## Run locally

Use `.agents/skills/run-project/SKILL.md` when asked to start or verify this
project. The current runnable component is PostgreSQL; the Python app has
not been implemented. `docs/docker-setup.md` contains teammate setup and
console instructions.

`compose.yaml` defines the proposed database setup on `setup/postgres-docker`.
Default connection: `127.0.0.1:5433`, database `steam`, user `steamdev`.
Actual settings come from the local environment and Compose configuration.

## Working conventions

- Keep proposed schema, dataset, and framework choices distinguishable from group decisions. Progress on independent work without treating pending decisions as blanket approval requirements.
- Preserve existing `.env` settings and database volumes. Startup should not reset the database or load schema/seed scripts automatically.
- Keep credentials and downloaded files in `data/raw/` out of Git. Do not print passwords or connection strings containing them.
- The SQL files are placeholders until implemented. Do not report a complete application or populated database based only on a healthy container.
- The proposed agent's analytical SQL tool is read-only; its eventual database role should reflect that requirement.
- Update relevant setup instructions when startup behavior changes and verify the affected commands.
