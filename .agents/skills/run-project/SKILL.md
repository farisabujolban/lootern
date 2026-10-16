---
name: run-project
description: Start or verify Lootern's local development environment when asked to run this repository or bring up its PostgreSQL database. Does not deploy, reset data, or implement the application.
---

# Run Project

Run from this repository's root, identified by `compose.yaml` and
`docs/proposal.md`. Read `compose.yaml`, `.env.example`, and
[the README setup instructions](../../../README.md#run-the-database) to use the current
configuration. The normal Compose setup runs PostgreSQL. The repository also includes a minimal
integration application with its own isolated fixture database. See
[proof-of-concept setup](../../../experiments/integration-poc/README.md).
For that application, use the documented fixture setup when explicitly requested,
then `pnpm dev` from the root for local development. For the built container,
follow the experiment README: load the root and fixture environment files,
select the `app` profile, and start `app` on loopback port 8080. Do not print
expanded Compose configuration because it contains runtime secrets. Do not
apply fixture migrations or seeds as part
of ordinary startup, and do not substitute the normal project database.

## Start and verify

1. Check `docker compose version` and `docker info` (suppress verbose Docker
   info output). If Docker is unavailable, explain the missing prerequisite.
   If the daemon is stopped, explain that Docker must be started; do not
   install software or change Docker settings as part of routine startup.
2. Check that uv is installed, then run `uv sync --locked` to prepare the
   Python tools and managed `.venv`. If uv is missing, point to the
   [README environment setup](../../../README.md#python-environment-and-quality-checks).
   Do not manually activate or rebuild the virtual environment.
3. Preserve an existing `.env`. If it is missing, create it from `.env.example`
   with a generated local password and restrictive permissions. This
   standard-library snippet creates the file exclusively and prints no secrets:

   ```sh
   uv run --locked python - <<'PY'
   from pathlib import Path
   import os
   import secrets

   target = Path('.env')
   if not target.exists():
       template = Path('.env.example').read_text()
       marker = 'replace-with-a-local-password'
       if marker not in template:
           raise SystemExit('Password template changed; inspect .env.example before creating .env.')
       content = template.replace(marker, secrets.token_hex(24))
       descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
       with os.fdopen(descriptor, 'w') as output:
           output.write(content)
   PY
   ```

   Check that `.env` is ignored by Git. Do not print or commit its contents.
4. Validate and start the database:

   ```sh
   docker compose config --quiet
   docker compose up -d --wait --wait-timeout 90 db
   docker compose ps db
   ```

   Preserve shell and `.env` overrides. On a port conflict, report the conflict
   and the POSTGRES_PORT setting; do not stop another project's container.
5. Verify an actual SQL connection rather than relying only on container status:

   ```sh
   docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT current_database(), current_user, version();"'
   docker compose port db 5432
   ```

6. Report the database health, actual host port, database/user, and how to open
   the console. Distinguish the normal database from the separate synthetic proof of concept;
   production game analysis is not yet implemented.
   Use this console command, which respects the container's configured names:

   ```sh
   docker compose exec db sh -c 'exec psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
   ```

## Limits

Routine startup must preserve existing data. Do not delete volumes, change
credentials, run schema/seed scripts, or recreate the database to solve a
startup failure. Inspect the relevant failure once, explain any unresolved
issue, and follow the user's next instruction rather than repeatedly retrying.

The README documents manual SQL loading. Run it only when requested,
after checking that the SQL files contain the intended implementation.
Use `pnpm dev` for the implemented synthetic application or the experiment's
documented Compose command for its built image. Update this skill when the
production application gains its own verified startup workflow.
