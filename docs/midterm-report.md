# Midterm Report

**Application:** [Name]
**Contributors:** [Names]
**Schedule:** See the [midterm milestone](../README.md#midterm-report-and-database-demonstration).

## Application scope

Summarize the submitted proposal and the user tasks supported by the database.

DLC relationships and developer DLC rankings are deferred from the current
implementation and demonstration. [ADR 003](decisions/003-defer-dlc.md) records
the rationale and supporting evidence; the [design](design/dlc-scope.md)
defines the revised model and implementation boundaries. Explain this change
from the submitted proposal when completing the report.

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

Include the ER diagram and describe the resulting tables, primary keys,
foreign keys, and constraints. Explain how relationships map to the tables
and record any assumptions or changes from the proposal.

See the [relational mapping](diagrams/schema-design.md) and generated
[schema SQL](../sql/schema.sql).

## Sample data

Explain how the data was generated or obtained. Identify external sources
if used, list row counts, and explain how the data covers the application.

Refer to `sql/seed.sql` for the INSERT statements.

The game catalog is `games_march2025_cleaned.csv`, Kaggle version 2, selected
in [ADR 002](decisions/002-catalog-source.md). Fronkon JSON is excluded from
the import and is not a fallback. [Catalog validation](catalog-validation/README.md) records 89,618
unique AppIDs, the pinned input hash, and measured coverage. The monthly join
matches 87/98 AppIDs and 4,738/5,271 observations; unmatched observations are excluded from PostgreSQL and retained in the raw CSV.

An October 17, 2026 disposable PostgreSQL 17.11 import verified 89,618 games,
89,618 review count pairs, 89,618 snapshot-metric rows, 1,008,987 tag associations,
and 4,738 monthly observations across 87 matched AppIDs. It excluded 533 monthly
observations across 11 AppIDs without staging them. The post-2020 Strategy query
with positive share above 90% returned 2,856 games. These are measured disposable
import results, not a claim that a developer database is populated. Exact hashes
are recorded in catalog validation; the [import design](design/catalog-import.md)
owns the loading and exclusion rules. Currency/playtime meanings remain unverified.

## SQL demonstrations

For each query, describe the application task, show the SQL, and record
the expected or observed result. Include multiple SELECT queries and
INSERT, UPDATE, and DELETE examples.

Refer to `sql/queries.sql` for the executable examples.

## Demonstration and verification

Record the PostgreSQL version and verify that the schema, inserts, and
queries run in order on a fresh database. Include console output or
screenshots that substantiate the observed results.

## Contributions

List each member's responsibilities and completed contributions.
