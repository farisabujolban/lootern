# ADR 009: Use Alembic for handwritten SQL migrations

**Related decisions:** [ADR 004: Psycopg 3 and explicit SQL](004-use-psycopg3.md)
and [ADR 008: Repository tooling](008-use-pnpm-uv-turborepo.md)

**Implementation design:** [Chat application](../design/chat-application.md#schema-migrations)

## Context and decision drivers

Lootern needs a repeatable way to create its relational schema and upgrade
existing databases as that schema changes. Editing a schema creation script
alone does not upgrade a database that already contains tables and data.
Developers need version tracking, ordered changes, and a way to verify both
fresh creation and upgrades without resetting existing data.

ADR 004 selects handwritten SQL through Psycopg 3 for application queries.
The migration workflow should preserve explicit SQL and remain separate from
the agent's read-only access. The root uv-managed Python project can also
manage migration dependencies and commands.

At [main revision 92c1fff](https://github.com/farisabujolban/lootern/tree/92c1fff74bc53f1cf8c7a3806a365fba706cc91f),
inspected October 13, 2026, schema SQL is a placeholder and no migration
environment exists. The decision establishes the initial workflow; it does
not assume there is a populated database to migrate or a baseline to stamp.

## Decision and rationale

Use **Alembic with manually written SQL revisions** for schema creation and
subsequent changes. Alembic supplies revision tracking and upgrade ordering
within the existing Python workflow. Accept its SQLAlchemy dependency as
part of migration tooling while retaining direct Psycopg 3 application access.

Use [Alembic's migration environment](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
to connect through a synchronous SQLAlchemy engine using its
[Psycopg 3 dialect](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.psycopg).
The migration process runs separately from the asynchronous chat application.
Configure it with credentials authorized for the required schema changes;
the agent role must not receive those credentials or privileges.

Write schema changes as SQL in revision `upgrade()` functions through
[Alembic's SQL execution interface](https://alembic.sqlalchemy.org/en/latest/ops.html#alembic.operations.Operations.execute).
Write `downgrade()` behavior only where reversal is defined and safe; explicitly
reject unsupported reversal rather than leaving a misleading no-op. Choosing
Alembic does not establish that dropping a column can recover its former data.

Create revisions manually. Do not introduce ORM models, SQLAlchemy query
builders for application queries, or a duplicate model definition solely for
[migration autogeneration](https://alembic.sqlalchemy.org/en/latest/autogenerate.html).
SQLAlchemy manages migration connectivity; it does not replace the application
database module or its parameterized queries.

Treat versioned revisions as the schema change history. Keep already-applied
revisions immutable and add new changes in successor revisions. Preserve a
consolidated `sql/schema.sql` snapshot for inspection and independent schema
creation, verifying it against the migrated schema. Do not apply that snapshot
and the initial migration to the same database. Keep bulk seed inserts and
analytical query examples separate from schema upgrades.

## Alternatives and rationale

| Alternative | When it would fit | Why not selected for this scope |
| --- | --- | --- |
| Manual SQL scripts without a migration tool | Few schema changes with explicitly tracked database state | Leaves revision tracking, ordering, and repeat-run behavior to project-owned conventions or a custom runner. |
| [dbmate](https://github.com/amacneil/dbmate) | Plain SQL migration files and a standalone CLI | Fits the SQL workflow with fewer Python migration dependencies. Alembic instead keeps revision tooling in the existing uv-managed environment, accepting SQLAlchemy and configuration work. |
| [Flyway](https://documentation.red-gate.com/flyway/getting-started-with-flyway/quickstart-guides/quickstart-command-line) | SQL-file migrations managed independently of the application language | Valid for PostgreSQL, but introduces a separate tooling distribution where Alembic can use the existing Python environment. |
| [Yoyo](https://ollycope.com/software/yoyo/latest/) | Python-managed SQL or Python migrations with Psycopg 3 support | Also fits this application. Alembic supplies the selected revision environment and upgrade workflow; no project requirement rules out Yoyo. |

These are viable approaches. The decision favors Python-managed revision
tooling with explicit SQL, accepting dependencies that dbmate or a manual
workflow could avoid. It does not claim a measured performance advantage or
require an ORM for migrations.

## Consequences and boundaries

Databases gain explicit revision state and a reproducible upgrade path.
Developers must maintain migration configuration, review SQL, resolve
[concurrent revision branches](https://alembic.sqlalchemy.org/en/latest/branches.html),
and keep the schema snapshot consistent with
the history. Framework tracking does not prove that the database has no
manual schema drift or that an upgrade preserves data correctly.

Run migrations explicitly through uncached maintenance commands. FastAPI
startup and agent tools do not perform migrations. Configure transaction
behavior deliberately and handle statements that cannot run inside the
normal migration transaction separately. Serialize migration execution
against each target database.

Destructive changes require a data preservation and recovery plan. Reverting
application code or calling a downgrade is not sufficient recovery for lost
data. Schema changes must also preserve or deliberately update the restricted
role's grants under [#43](https://github.com/farisabujolban/lootern/issues/43).

This record adds no packages, migration files, grants, or database changes.
Exact versions, dependency grouping, and the snapshot-generation command
remain implementation details to verify.

## Follow-up and revisit conditions

Add Alembic and its required dependencies through the root uv workflow,
committing metadata and the lockfile together. Establish the migration
environment and initial SQL revision when the schema is ready. Follow the
application design for command paths, credentials, schema snapshots, and
fresh-database/upgrade validation.

Inspect any existing database before introducing the initial revision.
Baselining a populated database requires proving its schema matches the
revision; [stamping a version](https://alembic.sqlalchemy.org/en/latest/api/commands.html#alembic.command.stamp)
alone does not apply or validate schema changes.

Revisit if SQLAlchemy becomes an unacceptable maintenance dependency,
multiple services need a language-independent migration workflow, or schema
ownership changes to model metadata. A replacement should preserve this
decision in a linked successor ADR.

## Application implementation status

Root `alembic.ini` and `migrations/` own the application history.
`0001_application_schema` creates the initial ER schema directly in `public`.
`0002_discovery_fields` extends it with descriptions and category relationships,
preserving existing game rows and the original revision.
`0003_lookup_ids` preserves associations while adding numeric lookup keys.
`0004_review_source_fields` retains exported review totals and percentages
independently of the generated count-pair total. Earlier revisions remain
unchanged; earlier integration migrations remain in Git history.
`pnpm db:migrate` explicitly upgrades the configured database; startup does not.
See [database access](../design/database-access.md) for upgrade and test boundaries.

`sql/schema.sql` is generated rather than maintained as a second schema source. Generate a consolidated snapshot from a clean migrated database
after each successful maintenance upgrade under the
[schema export contract](../design/database-access.md#schema-export).
The command implements that contract and distinguishes committed upgrades from
export failures. Seeds and demonstration queries
remain separate explicit artifacts.
