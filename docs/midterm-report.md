# Midterm Report

**Application:** [Name]
**Group members:** [Names]
**Due:** October 23

## Application scope

Summarize the submitted proposal and the user tasks supported by the database.

## ER diagram and relational model

Include the ER diagram and describe the resulting tables, primary keys,
foreign keys, and constraints. Explain how relationships map to the tables
and record any assumptions or changes from the proposal.

Refer to `sql/schema.sql` for the implementation.

## Sample data

Explain how the data was generated or obtained. Identify external sources
if used, list row counts, and explain how the data covers the application.

Refer to `sql/seed.sql` for the INSERT statements.

### Catalog candidate verification — October 7, 2026

The [proposal-based criteria and comparison](dataset-selection-criteria.md)
recommend FronkonGames' `games.json`, Kaggle version 52, as the primary game
catalog. The downloaded file contains 143,395 unique AppIDs, includes Hades,
Hollow Knight, and Stardew Valley, and yields 3,574 matches for the original
post-2020 Strategy query using a consistent positive/negative count ratio.
The raw catalog matches 91 of 98 monthly-player AppIDs. A stricter readiness
benchmark gives 82,430 records and 88 monthly AppID matches; this is not a
final ingestion policy.

Source version metadata records an October 2, 2026 update; retrieval was
October 7. Individual observation dates and currency remain unverified.
File hashes, exact fields, samples, and comparison measurements are in
[catalog-comparison-profile.json](catalog-comparison-profile.json).
The March 2025 cleaned file remains the fallback and its original inspection
is preserved in [catalog-profile.json](catalog-profile.json).

The group has not yet agreed on source adoption and no catalog has been
loaded into the database. Missing tags/counts, playtests, temporal claims,
unmatched monthly records, historical trends, and DLC relationships need the
documented handling and follow-up decisions. Replace this candidate section
with the agreed source and actual loaded row counts before submission.

## SQL demonstrations

For each query, describe the application task, show the SQL, and record
the expected or observed result. Include multiple SELECT queries and
INSERT, UPDATE, and DELETE examples.

Refer to `sql/queries.sql` for the executable examples.

## Demonstration and verification

Record the PostgreSQL version and verify that the schema, inserts, and
queries run in order on a fresh database. Include console output or
screenshots if required by the instructor.

## Group contributions

List each member's responsibilities and completed contributions.

## Catalog validation follow-up

The [full dataset validation](dataset-validation.md) assesses both leading
catalogs without changing raw inputs. Both are usable with caveats. Fronkon
has greater absolute coverage but 41.85% empty tags and 42.13% zero review-count
pairs, compared with 18.83% and 19.03% in March. Missingness concentrates in
newer releases. The all-fields benchmark is diagnostic, not a catalog import
rule. Retain incomplete games and define eligibility per query. Currency,
observation freshness, historical data, and DLC links remain unresolved.
