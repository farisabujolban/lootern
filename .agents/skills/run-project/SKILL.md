---
name: run-project
description: Start or verify Lootern's local PostgreSQL and application without resetting data or running unrequested maintenance.
---

# Run project

Read `compose.yaml`, `.env.example`, and root [setup](../../../README.md#application-setup).
The application and maintenance commands now use the same configured database.
Do not use the retired experiment paths or environment names.

1. Check Docker and uv availability. Reuse the locked environment. Do not install
   Docker or change daemon settings as part of startup.
2. Preserve existing `.env` settings and database volumes. For first-time setup,
   `pnpm db:setup` creates missing local passwords, starts only `db`, and provisions
   a restricted reader. Existing owner/reader passwords are never silently reset.
   New reader provisioning requires authorized maintenance credentials.
3. Run migrations only when requested. `pnpm db:migrate` explicitly creates or
   upgrades the schema. `pnpm db:check` verifies the revision, table metadata,
   reader permissions, and Game count. Empty tables do not establish a catalog import.
4. For ordinary database startup, use `docker compose config --quiet` and
   `docker compose up -d --wait --wait-timeout 90 db`. Do not print expanded
   configuration or credentials. On a port conflict, inspect POSTGRES_PORT;
   do not stop another project's container.
5. After setup, use `pnpm dev` for host development. Built delivery uses
   `docker compose --profile app up -d --build --wait app` after explicit schema
   preparation. The app receives reader/provider credentials only. Startup
   performs no migration, seed, or reset.
6. Verify actual database connectivity and schema readiness separately from
   container health. The console command respects configured names:

   ```sh
   docker compose exec db sh -c 'exec psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
   ```

Use `pnpm test:integration` or `pnpm test:coverage` for disposable PostgreSQL
verification. These commands never use developer volumes and clean up only
their generated test resources. Live AI checks are separate and opt-in.

`sql/seed.sql` and `sql/queries.sql` remain placeholders for later loading and
demonstration work. No seed or catalog/monthly loading command is provided. Never load test
fixtures into a developer database. Do not reset data to fix a startup failure.
