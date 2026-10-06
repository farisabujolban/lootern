# PostgreSQL Development Setup

Proposed setup on branch `setup/postgres-docker`, awaiting group review.
Uses the official PostgreSQL 17.11 Bookworm image. There is no custom image
to build, and no schema or dataset is loaded automatically.

## Requirements

Install and start Docker Desktop (or Docker Engine with Docker Compose).
Run all commands below from the repository root.

## First-time setup

```sh
cp .env.example .env
```

Edit `.env` and replace the example password with a local password.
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

## Open the PostgreSQL console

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
This console is suitable for the midterm demonstration.

## Run agreed SQL files manually

Once schema, seed data, and queries are implemented, run them in order:

```sh
docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < sql/schema.sql
docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < sql/seed.sql
docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < sql/queries.sql
```

The current SQL files are placeholders. These commands do not reset the
database; rehearse completed scripts in a dedicated fresh database when needed.

## Connect the future local Python application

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

## Stop and restart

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

## Troubleshooting

- Cannot connect to Docker: start Docker Desktop and check `docker info`.
- Database startup fails: inspect `docker compose logs db`.
- Host connection fails: check `docker compose ps`, the configured port, and credentials.
- PostgreSQL version changes: agree as a group and plan any major-version migration; do not simply attach the old data directory to a different major version.

## Verification

Verified locally on October 6, 2026:

- Both the example and local Compose settings pass configuration validation.
- PostgreSQL reports version 17.11 and becomes healthy.
- Console queries and password-authenticated TCP access succeed.
- The host can reach the configured port at 127.0.0.1:5433.
- A test record survives container recreation using the named volume.
- The disposable test database was removed; the steam database has no application tables.
- The generated local `.env` is excluded from Git.

## References

- [Official PostgreSQL image documentation](https://github.com/docker-library/docs/tree/master/postgres)
- [Official image tags](https://github.com/docker-library/official-images/blob/master/library/postgres)
- [Docker Compose environment settings](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)
