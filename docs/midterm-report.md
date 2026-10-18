# Midterm report

**Application:** Lootern
**Contributors:** Arsene Babin, Diego Gayosso Hernandez, Faris Abujolban, Caden Foley.
**Schedule:** See the [midterm milestone](../README.md#midterm-report-and-database-demonstration).

## Application scope

Lootern supports planned Steam game discovery, comparison, and player-statistics
analysis through a React interface, FastAPI, an AI agent, and PostgreSQL.
The implemented agent inspects schema metadata; game search, analytical queries,
and data loading remain follow-up work. Schema inspection does not establish
catalog coverage.

DLC relationships and developer DLC rankings are deferred under
[ADR 003](decisions/003-defer-dlc.md). Original proposal and diagram artifacts
remain historical records. Snapshot comparisons replace price/review trends;
monthly concurrent-player analysis remains in scope.

### Price and review comparison

The initial replacement for proposal example 5 compares dataset snapshot
prices and positive-review percentages for Hades and Hollow Knight. It defers
historical price and review trends while retaining monthly player-count
analysis. This is the development baseline; later feedback can be addressed
in a follow-up PR. The [design](design/price-review-comparison.md) records
the rationale, evidence, and intended behavior.

The [selected March 2025 catalog](decisions/002-catalog-source.md) contains
both titles but supplies no verified price/review history. The
[catalog evidence](catalog-validation/README.md) records its coverage and limitations.
This report does not yet contain executed comparison results. When the
demonstration is implemented, identify the adopted dataset version and the
titles' AppIDs, report the source review counts and derived percentages, and verify currency and price meaning before making monetary
comparisons. State any unknown observation dates. Aggregate counts do not
establish recent-review sentiment or improvement after updates.

## ER diagram and relational model

The [current diagram](diagrams/README.md#full-proposed-diagram) and
[table mapping](diagrams/schema-design.md) describe 15 implemented tables.
Alembic revisions own the DDL; [schema.sql](../sql/schema.sql) is generated from
migration history, not maintained independently.

Game uses Steam AppID as its primary key. Developer, Publisher, Genre, and Tag
have generated integer IDs and unique trimmed names. Their four junction tables
use composite game/ID keys. Category retains its name primary key and has a
fifth junction table. These are many-to-many relationships: each association
references one game and one lookup, while a game can have no association rows
for an empty source collection. Duplicate associations and orphaned references
are rejected.

Review has one optional row per game, with AppID as both PK and FK. Required
nonnegative positive/negative counts generate `total_review_count`. Optional
`num_reviews_total` and `pct_pos_total` preserve independently exported source
measurements; they are not required to agree with the count-pair sum or share.
No review history or source-aware review key is claimed.

GameSnapshotMetrics uses a game/source-artifact composite key for playtime and
numeric owner bounds. SourceSnapshot records artifact identity and provenance.
MonthlyPlayerStats uses a game/first-of-month key, a source FK, and independently
nullable average/peak concurrency. Measurements are nonnegative; average cannot
exceed peak when both are known. Snapshot playtime is separate from concurrent
players, and unknown observation dates remain unknown. Foreign keys use default
NO ACTION behavior and do not cascade deletion of dependent data.

The schema uses BIGINT AppIDs/counts, NUMERIC prices/playtime/averages, DATE game
release/reporting-month values, and TIMESTAMPTZ provenance instants. Unknown
optional metadata remains NULL. Active DLC counts and catalog `peak_ccu` are
omitted; raw inputs remain preserved. See the table mapping for exact types,
keys, quality reasons, and constraints.

## Sources and population status

The selected catalog is `games_march2025_cleaned.csv`, Kaggle v2, under
[ADR 002](decisions/002-catalog-source.md); Fronkon is excluded. The
[validation evidence](catalog-validation/README.md) records 89,618 source AppIDs.
The monthly input has 5,271 observations across 98 AppIDs. Of those, 4,738
observations across 87 AppIDs match; 533 observations across 11 AppIDs do not.

[ADR 011](decisions/011-unmatched-player-appids.md) excludes unmatched records
from PostgreSQL and retains the original CSV. No placeholder games or inferred
AppID reassignment are allowed. The loader must verify eligible/excluded counts,
the unmatched AppID set, and any additional quality exclusions. The expected
89.89% eligible row share is source coverage, not a completed import count.

[Issue #24's mapping contribution](https://github.com/farisabujolban/lootern/issues/24#issuecomment-6239222018)
documents normalization and source coverage. Its original eleven-table names and
deterministic lookup-ID expectations are superseded by the current mapping.
Loaders must resolve database-generated IDs; IDs are not portable across fresh
instances. No cleaning, INSERT generation, or full catalog load is claimed here.
[seed.sql](../sql/seed.sql) remains a placeholder. Follow the
[import design](design/catalog-import.md) before recording loaded counts.

## Schema verification

### Earlier entity-table verification

[Riff-Tone's issue #26 completion record](https://github.com/farisabujolban/lootern/issues/26#issuecomment-6225263199)
reports creating seven entity tables in a fresh PostgreSQL database named
`lootern_test`, then inspecting them with psql. The earlier tables were Game,
Developer, Publisher, Genre, Tag, Review, and PlayerStats; relationships and
junctions were deferred at that point. The [earlier diagram](diagrams/README.md#earlier-team-diagram)
preserves that design history.

That record verifies creation of the earlier schema, not population or an upgrade
to the current model. Existing seven-table databases must be preserved and
inspected before any conversion. Migration commands reject conflicting tables
or unknown revisions instead of resetting or silently stamping them.

### Current migration verification

On October 18, 2026, all 148 backend tests passed on macOS with disposable
PostgreSQL 17.11 and deterministic provider substitutes. The suite verifies
fresh creation, constraints, revision advancement, rollback, unknown-revision
rejection, repeat upgrades, restricted reader behavior, schema export comparison,
and restoration into an empty database.

Successor-migration tests populate revision 0002 lookups and shared associations,
then verify all four numeric-key conversions, duplicate-name rejection, foreign
keys, label changes, identity allocation, and repeated upgrades. A revision 0003
review row retains its original counts after revision 0004, receives NULL export
fields, and can later retain exports that disagree with the count-pair total.
Invalid exported ranges and reader writes are rejected. Original migration files
remain unchanged. These are fixture results, not evidence of a populated catalog.
The full `pnpm verify:push` suite also passed, including Python/frontend checks,
enforcement probes, secret scans, dependency audit, all 14 frontend tests,
production build, and packaged-application startup and failure checks.
No live-provider or Windows/WSL checks were rerun for these changes.

## SQL demonstrations and remaining report work

[queries.sql](../sql/queries.sql) remains a placeholder. The demonstration must
still include executed SELECT examples and INSERT, UPDATE, and DELETE examples,
with observed outputs and repeatable data preparation. Do not substitute source
measurements or fixture tests for those demonstration results.

Complete population counts, executed comparison results, rehearsal evidence, and
per-member contribution accounting before submission. Preserve the linked
original mapping and entity-verification contributions when recording later work.
