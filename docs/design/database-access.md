# Application database access

The React/FastAPI/LangChain application uses the normal configured PostgreSQL
database through Psycopg 3. Alembic owns schema changes under root `migrations/`
and `alembic.ini`. Follow root [setup](../../README.md#application-setup) for
commands and [settings](../../README.md#application-settings) for credentials.
Optional search and analytical SQL use the same reader and implemented
[tool policy](chat-application.md#implemented-sql-policy-v1). Conversation history
remains future work. March ingestion is deferred to a later explicit maintenance
command. Schema inspection does not establish catalog coverage.

## Schema and data boundaries

Revisions `0001_application_schema` through `0004_review_source_fields` implement the
relational mapping of the
[agreed ER diagram](../diagrams/README.md#full-proposed-diagram), with the
[metrics contract](metrics.md) and [DLC deferral](../decisions/003-defer-dlc.md). Application tables live in `public`.

| Tables | Implemented keys and representation |
| --- | --- |
| `game` | Positive Steam `appid` primary key, nonblank `title`; nullable release date, Windows/macOS/Linux booleans, nonnegative decimal price and nonnegative age; optional text `short_description`. |
| `genre`, `tag`, `developer`, `publisher` | Generated integer primary keys; unique, required, trimmed, nonblank names. Company matching is exact. |
| `category` | Trimmed, nonblank name primary key. |
| `game_category`, `game_genre`, `game_tag`, `game_developer`, `game_publisher` | Composite game/lookup keys and foreign keys. Category uses its name; the other four use integer IDs. |
| `source_snapshot` | Generated identifier; unique source-name/file-SHA-256 pair; source URL, optional version/download/observation times, import timestamp. |
| `review` | One row per game; nonnegative positive/negative counts and a generated count-pair total; optional exported total and percentage stored independently. |
| `game_snapshot_metrics` | One game/source-artifact pair; nullable nonnegative minute values, independent quality reasons, paired nullable owner bounds with lower <= upper. |
| `monthly_player_stats` | Game/first-of-month primary key; source foreign key, nullable nonnegative average/peak concurrency, average <= peak when both are known. |

Unknown release/platform/price/age values remain NULL. Snapshot and monthly
measurements have distinct keys and foreign keys to SourceSnapshot, as agreed
in the diagram. Review belongs to Game; its total is generated from the positive
and negative counts. The four original lookups have numeric primary keys;
Category retains its name key. Each Game association uses a composite game/lookup
key. No DLC relationship is introduced.

Each revision contains its own fixed SQL. It does not import current
application table definitions or mutable SQL files. Application query access
remains direct Psycopg under [ADR 004](../decisions/004-use-psycopg3.md);
SQLAlchemy supplies Alembic connectivity only.

## Application migration history

`0001_application_schema` creates the agreed model directly in `public`, with
revision tracking in `public.alembic_version`. Its successor,
`0002_discovery_fields`, adds nullable `game.short_description`, `category`, and
`game_category` without changing existing rows. A game can have multiple categories,
and a category can belong to multiple games. Category labels use trimmed,
nonblank name keys. These support the opt-in filter tool. The default agent still
performs schema inspection only.

Revision `0003_lookup_ids` gives Developer, Publisher, Genre, and Tag generated
integer keys, preserves unique names, and rewrites existing junction rows.
Revision `0004_review_source_fields` adds nullable `num_reviews_total` and
`pct_pos_total` without changing existing counts or the generated
`total_review_count`. The generated value is the count-pair sum; the exported
measurements may differ. The [table mapping](../diagrams/schema-design.md)
describes all 15 tables and the unchanged default NO ACTION deletion behavior.

Application setup does not replay
earlier integration migrations. Those revisions remain in Git history.

Unexpected existing tables or unknown revision IDs cause migration failure;
maintenance does not reset tables or automatically stamp another history. A
failed revision rolls back DDL and version tracking together. A repeat upgrade
at head preserves existing rows. Downgrades reject unsupported data recovery.

The target database name is configurable and checked against
`current_database()`. Migrations hold a transaction advisory lock and use bounded
connection, lock, and statement timeouts. Existing databases and volumes are
never removed to resolve a migration failure.

## Restricted access and schema lookup

The application uses only `LOOTERN_READER_USER` and `LOOTERN_READER_PASSWORD`.
Maintenance uses the separately configured PostgreSQL owner. Setup creates a
missing nonsuperuser reader without CREATEDB, CREATEROLE, replication, bypass-RLS,
or role memberships. Existing elevated readers fail validation. Existing
passwords are not reset. Provisioning a new role requires an authorized owner.

Migration maintenance grants SELECT on the permitted application tables and
schema USAGE, excluding Alembic's version table. Root `db:check` verifies the
revision, reader attributes, absence of write and MAINTAIN grants, schema lookup,
and Game count. No schema permission or row count is inferred from container health.

`get_database_schema()` reads only the explicit application table allowlist
and only relations visible to the reader. It returns names, columns, types,
nullability, primary/foreign/unique keys, and check constraints. It excludes
other schemas, unrelated tables, sample rows, and credentials. Missing required
application tables fail with migration guidance rather than return a partial
successful schema. Schema inspection uses short-lived async connections and
read-only transactions, with 5-second connection and statement timeouts.

The default agent calls the schema tool once and answers as plain text.
Its limit remains two model calls, one tool call, and 30 seconds. The opt-in
agent has [separate tool bounds](chat-application.md#implemented-sql-policy-v1).
Explicit reader maintenance revokes TEMP from PUBLIC. The SQL gate checks
creation rights, unrelated readable relations, custom resolution objects,
column-level/PUBLIC write grants, and current schema metadata in each session. The limitation
states that metadata does not verify game records or catalog completeness.
The [chat design](chat-application.md) owns request admission and the API contract.

## Seeds and test fixtures

`sql/seed.sql` and `sql/queries.sql` remain placeholders for later explicit
loading and demonstration work. No seed or catalog/monthly loading command is
provided. Neither data loading nor demonstrations run during startup or migrations.

Invented records live under `tests/fixtures/` and inline test cases only.
`test:integration` creates a temporary PostgreSQL server, generates separate
maintenance/reader credentials, and passes every database setting explicitly.
Each test creates and drops only its uniquely generated `lootern_test_` database.
Application names are unrestricted; disposable-test cleanup retains its exact
created-database boundary. No developer volume or root credentials are used.

## Minimum acceptance checks and handoff

Automated PostgreSQL checks cover fresh creation without samples; repeat
upgrades preserving rows; conflicting existing tables; transaction rollback;
schema constraints; hidden unrelated tables; and reader write denial. Agent/API integration uses deterministic provider substitutes against
the migrated database. Missing Docker fails these checks rather than skipping.

A live provider request remains manual and opt-in. It must exercise the real
schema tool, not infer database access from plausible answer text. Record the
tested commit, platform, commands, and limits for any new live check.

## Container delivery

Root `compose.yaml` now defines the optional `app` profile beside the normal
`db` service under [ADR 010](../decisions/010-containerize-built-application.md).
It preserves the normal named-volume and port settings. The app receives the
configured database identity and reader/provider credentials only. Migrations
and seed loading stay outside container startup. App replacement must preserve
the database volume. See root [container commands](../../README.md#run-the-built-application-in-docker).

## Verification boundaries and historical evidence

The [current test commands](../../README.md#application-tests-and-production-startup-checks)
separate backend/frontend behavior tests, isolated PostgreSQL integration tests,
production-image startup checks, and opt-in live requests. The root README also
owns [the local and CI verification workflow](../../README.md#git-hooks-and-commit-messages).
Pydantic Settings has replaced the original dataclass loader. Current code and
configuration determine behavior, not old test counts or environment inventories.

The [dated verification record](https://github.com/farisabujolban/lootern/blob/0f0c7b205b25d33c659298deb84c66e5c1d7e54a/experiments/integration-poc/verification.md)
preserves the October 13 through October 16 checks, commands, platforms,
provider observations, and limitations. In particular:

- October 13 and 14 browser/Swagger checks exercised the real provider and one
  schema-tool call. Provider availability and timings describe those runs only.
- October 14 container checks used Linux/ARM64 and confirmed non-root serving,
  reader-only credentials, and fixture persistence after app replacement.
- Later deterministic tests used provider substitutes and disposable databases.
  The temporary broader hosted CI checks were later replaced by minimal CI.

The record does not establish Windows/WSL support, Linux/AMD64 runtime checks,
public deployment, current provider availability, or real-catalog tool behavior.
The application database transition does not refresh historical live-provider evidence.
Record new verification results in the relevant PR, identifying the tested
commit, commands, platform, live-provider use, and any untested boundaries.

## Schema export

After a successful target upgrade, resolve its exact applied revision and rebuild
that revision from migration history in a fresh, uniquely named temporary database.
Export the managed public schema as plain SQL, excluding
Alembic tracking, ownership,
and privileges. Use a pinned PostgreSQL client, deterministic dump normalization,
and no target data. Write a temporary file beside `sql/schema.sql`; replace the
whole file atomically only after successful generation. Always clean up only the
scratch database created by that operation. Temporary database creation requires
maintenance CREATEDB permission. Startup does not invoke any of this.

A committed migration and file export cannot share a database transaction. Export
failure must return nonzero and explicitly say the migration succeeded but schema
file generation failed, preserving the previous file. A separate export command
retries without upgrading the target. An independent check regenerates expected
SQL from migration head and compares the committed file without modifying it.
Serialize migration/export maintenance to prevent interleaved replacements.

Acceptance checks include shorter-file replacement with a stale trailing marker,
export failure preserving the previous file after a committed upgrade, export-only
recovery, deterministic repeated generation, stale-file rejection, and restoring
the generated SQL into another empty database. Existing database rows, settings,
and volumes are not export inputs and must remain unchanged.
