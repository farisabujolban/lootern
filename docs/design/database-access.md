# Application database access

The React/FastAPI/LangChain application uses the normal configured PostgreSQL
database through Psycopg 3. Alembic owns schema changes under root `migrations/`
and `alembic.ini`. Follow root [setup](../../README.md#application-setup) for
commands and [settings](../../README.md#application-settings) for credentials.
Search, analytical SQL tools, and conversation history remain
future work. March ingestion is an explicit maintenance operation. Schema inspection does not establish catalog coverage.

## Schema and data boundaries

Revision `0003_application_schema` implements the relational mapping of the
[combined model](../diagrams/README.md#full-proposed-diagram), the
[March import design](catalog-import.md), [metrics contract](metrics.md), and
[DLC deferral](../decisions/003-defer-dlc.md). Application tables live in `public`.

| Tables | Implemented keys and representation |
| --- | --- |
| `game` | Positive Steam `appid` primary key, nonblank `title`; nullable release date, Windows/macOS/Linux booleans, nonnegative decimal price, optional currency, and nonnegative age. |
| `genre`, `tag`, `developer`, `publisher` | Trimmed, nonblank name primary keys; company matching is exact. |
| `game_genre`, `game_tag`, `game_developer`, `game_publisher` | Composite game/name primary keys and foreign keys; nullable nonnegative tag weight. |
| `source_snapshot` | Generated identifier; unique source-name/file-SHA-256 pair; source URL, optional version/download/observation times, import timestamp. |
| `review` | One game/source-artifact pair; nonnegative positive/negative counts; generated count-pair total. Separate exported totals are not conflated with this value. |
| `game_snapshot_metrics` | One game/source-artifact pair; nullable nonnegative minute values, independent quality reasons, paired nullable owner bounds with lower <= upper. |
| `monthly_player_stats` | Game/first-of-month primary key; source foreign key, nullable nonnegative average/peak concurrency, average <= peak when both are known. |

Unknown release/platform/price/age values remain NULL. The loader must preserve
raw age `-1` and map the analytical age to NULL. Currency is unknown unless
independently verified; no USD assumption is encoded. A price is a selected
catalog value, not historical price observations.

Playtime values are populated only when definitions and units are verified.
NULL minute values require a reason from the metrics contract; verified
measurements, including zero, have no missingness reason. Owner bounds are
both NULL or both present and ordered. Missing monthly values remain NULL;
missing months remain absent rows. Monthly conflicts and catalog provenance follow the import contract. Unmatched
monthly rows are excluded from PostgreSQL; derived trend/ranking tools remain
analysis work. No DLC table or relationship is introduced.

The new revision contains its own fixed SQL. It does not import current
application table definitions or mutable SQL files. Application query access
remains direct Psycopg under [ADR 004](../decisions/004-use-psycopg3.md);
SQLAlchemy supplies Alembic connectivity only.

## Existing revisions and safe upgrades

The original `0001_initial` and `0002_defer_dlc` files remain byte-for-byte
unchanged. The first creates the small historical `poc` schema; the second
removes HasDLC. Fresh setup runs this same history without inserting test data.

The successor moves Game to `public`, renames its key to `appid`, and adds the
catalog schema. It removes only the known synthetic `(1, 'Fixture Game')` row.
Other identifiers and titles survive, including a different title at ID 1.
It retires the old fixture reader's Game grant if that role exists. It does
not drop cluster roles or existing database volumes.

The environment recognizes the historical `poc.alembic_version` table and
moves it to `public` within the migration transaction. Two simultaneous
histories fail explicitly. Unexpected existing tables cause a migration failure,
not an overwrite or automatic version stamp. A failed revision rolls back DDL,
row deletion, and version-table movement together. A repeat upgrade at head is
a no-op for schema and data. Downgrades reject unsupported data recovery.

The original `poc` namespace can remain empty for historical revisions; the
application neither reads it nor exposes it. Before upgrading a populated
database, inspect its actual state and take a backup. The target database name
is configurable and checked against `current_database()`. Migrations hold a
transaction advisory lock and use bounded connection, lock, and statement timeouts.

## Restricted access and schema lookup

The application uses only `LOOTERN_READER_USER` and `LOOTERN_READER_PASSWORD`.
Maintenance uses the separately configured PostgreSQL owner. Setup creates a
missing nonsuperuser reader without CREATEDB, CREATEROLE, replication, bypass-RLS,
or role memberships. Existing elevated readers fail validation. Existing
passwords are not reset. Provisioning a new role requires an authorized owner.

Migration maintenance grants SELECT on the permitted application tables and
schema USAGE, excluding Alembic's version table. Root `db:check` verifies the
revision, reader attributes, absence of write grants, schema lookup, and Game
count. No schema permission or row count is inferred from container health.

`get_database_schema()` reads only the explicit application table allowlist
and only relations visible to the reader. It returns names, columns, types,
nullability, primary/foreign/unique keys, and check constraints. It excludes
other schemas, unrelated tables, sample rows, and credentials. Missing required
application tables fail with migration guidance rather than return a partial
successful schema. Schema inspection uses short-lived async connections and
read-only transactions, with 5-second connection and statement timeouts.

The agent still calls only the schema tool once and then answers as plain text.
Its limit remains two model calls, one tool call, and 30 seconds. The limitation
states that metadata does not verify game records or catalog completeness.
The [chat design](chat-application.md) owns request admission and the API contract.

## Seeds and test fixtures

`sql/seed.sql` remains an explicit loading artifact. `pnpm db:seed` executes
reviewed contents transactionally and refuses its current comments-only
placeholder. Seed authors must define repeat-run behavior. `sql/queries.sql`
remains the course query-demonstration artifact. Neither runs during startup
or migrations. The explicit March/monthly loader runs separately under the import contract.

Invented records live under `tests/fixtures/` and inline test cases only.
`test:integration` creates a temporary PostgreSQL server, generates separate
maintenance/reader credentials, and passes every database setting explicitly.
Each test creates and drops only its uniquely generated `lootern_test_` database.
Application names are unrestricted; disposable-test cleanup retains its exact
created-database boundary. No developer volume or root credentials are used.

## Minimum acceptance checks and handoff

Automated PostgreSQL checks cover fresh creation without samples; upgrades
from both old revisions; preservation of unrelated Game rows; exact synthetic
row removal; repeat upgrades; transaction rollback; schema constraints; explicit
seed reruns and failed-seed rollback; hidden unrelated tables; and reader write
denial. Agent/API integration uses deterministic provider substitutes against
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

## Source-aware schema and schema export

[ADR 011](../decisions/011-source-aware-imports.md) and the
[import contract](catalog-import.md#agreed-import-contract) define revision 0004.
The schema inventory above describes historical revision 0003. The current
[relational mapping](../diagrams/schema-design.md) records revision 0004, which introduces numeric lookup IDs, artifact-specific tag votes, exported
review fields, import journals/staging, catalog provenance/selection, and active
measurement views. Junction rows cascade with their game/lookup; foreign keys to
reviews, metrics, monthly measurements, and source history block unsafe deletion.

After a successful target upgrade, resolve its exact applied revision and rebuild
that revision from migration history in a fresh, uniquely named temporary database.
Export the managed public and historical poc schemas as plain SQL, excluding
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
Serialize migration/export/import maintenance to prevent interleaved replacements.

Acceptance checks include shorter-file replacement with a stale trailing marker,
export failure preserving the previous file after a committed upgrade, export-only
recovery, deterministic repeated generation, stale-file rejection, and restoring
the generated SQL into another empty database. Existing database rows, settings,
and volumes are not export inputs and must remain unchanged.
