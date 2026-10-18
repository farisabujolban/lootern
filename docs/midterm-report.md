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

Refer to `sql/schema.sql` for the implementation.

## Sample data

Explain how the data was generated or obtained. Identify external sources
if used, list row counts, and explain how the data covers the application.

Refer to `sql/seed.sql` for the INSERT statements.

The game catalog is `games_march2025_cleaned.csv`, Kaggle version 2, selected
in [ADR 002](decisions/002-catalog-source.md). Fronkon JSON is excluded from
the import and is not a fallback. [Catalog validation](catalog-validation/README.md) records 89,618
unique AppIDs, the pinned input hash, and measured coverage. The monthly join
matches 87/98 AppIDs and 4,738/5,271 observations; unmatched handling remains #36.

These are source measurements, not loaded database counts. No catalog loader
is implemented in this branch. Follow the [import design](design/catalog-import.md),
then record actual loaded counts, exclusions, and query results before sharing
the report.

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

## ER diagram and relational model

The relational model follows the submitted Phase 1 ER diagram, 
updated for the selected March 2025 Steam catalog (`games_march2025_cleaned.csv`, Kaggle version 2;
[ADR 002](decisions/002-catalog-source.md)).
`Game` is the central entity, identified by Steam's unique `appid`. 
[ER_Diagram](diagrams/Steam_ER_diagram.png)

The proposed schema contains eleven tables:
`game`, `developer`, `publisher`, `genre`, `tag`, `review`, `player_stats`, 
and four association tables (`game_developer`, `game_publisher`, `game_genre`, `game_tag`). 
Developer, publisher, genre, and tag relationships with Game are many-to-many and therefore use junction tables with composite primary keys containing the two foreign keys. 
Each junction-table record references exactly one game and one related entity. 
Empty source collections result in no association rows, so participation by Game in these relationships is optional.

`review` represents one aggregate catalog review snapshot per game, not individual reviews. 
Its `appid` is both its primary key and a foreign key to `game(appid)`, 
implementing a one-to-zero-or-one relationship from Game. 
It stores positive and negative counts alongside separately reported total count and positive percentage. 
These source measurements are not required to agree: catalog validation found widespread differences between `positive + negative` and `num_reviews_total`. 
No historical review series is inferred from these fields.

`player_stats` represents monthly observations from the separate Steam player dataset. 
It uses the proposed composite primary key (`appid`, `month_year`) and a foreign key to `game(appid)`; 
each game may have zero or many monthly observations. The import must verify uniqueness per game/month and normalize the month representation. 
Source validation matched 4,738 of 5,271 monthly observations to 87 of 98 AppIDs in the selected catalog. 
The remaining 533 observations require the separate unmatched-record handling decision in Issue #36; 
these figures describe source coverage, not loaded database counts.

The `game` table retains the Steam AppID, title, release date, price, age requirement, 
three platform flags, DLC count, estimated ownership, lifetime playtime metrics, 
and catalog peak concurrent players. The proposed SQL types include `INTEGER` for AppIDs and counts, 
`TEXT` for names and estimated-owner ranges, `DATE` for dates, `BOOLEAN` for platforms, and `NUMERIC(10,2)` for price. 
Primary keys, foreign keys, nonnegative checks, and nullable fields are specified in the detailed [schema mapping](schema-design.md), 
subject to final source validation and coordination with the DDL implementers.

The model intentionally differs from the proposal in two respects. First, 
the recursive parent-game/DLC relationship and developer DLC rankings are deferred under 
[ADR 003](decisions/003-defer-dlc.md) and the [DLC scope design](design/dlc-scope.md), 
because the selected catalog has `dlc_count` but no verified parent–DLC mapping. 
Second, the current comparison scope uses snapshot prices and review percentages rather than historical price or review trends, 
as documented in the [comparison design](design/price-review-comparison.md). 
Monthly player-count analysis remains supported by the separate time-series dataset.

### Entity Table Implementation and Verification

The entity tables were implemented in `sql/schema.sql` using PostgreSQL, following the relational mapping established in Issue #23.

Seven entity tables were created: `game`, `developer`, `publisher`, `genre`, `tag`, `review`, and `player_stats`. 
Each table defines its attributes, PostgreSQL data types, primary keys, and applicable `NOT NULL`, `UNIQUE`, and `CHECK` constraints.

The schema was executed against a fresh PostgreSQL test database (`lootern_test`). 
PostgreSQL successfully created all seven tables, and the table definitions were inspected using `psql` commands (`\dt` and `\d`).

The `review` table uses `appid` as its primary key, while `player_stats` uses the composite primary key `(appid, month_year)` to distinguish monthly observations.

Foreign-key constraints and many-to-many junction tables will be implemented separately under Issue #27.

This verification confirms that the entity-table definitions can be created successfully. 
Dataset loading and foreign-key integration remain outside the scope of this verification.

### Monthly player-data matching and exclusions (Issue #36)

The selected March 2025 Steam catalog is the authoritative game catalog for the current implementation. 
Monthly player observations from `Valve_Player_Data.csv` are matched to catalog records using Steam `appid`, not game title. 
The source-validation report identified 5,271 monthly observations spanning 98 AppIDs. 
Of these, 4,738 observations (87 AppIDs) match the catalog and 533 observations (11 AppIDs) do not.

only matched observations are eligible for import into `player_stats`; 
unmatched observations are excluded from PostgreSQL while the original CSV is retained for auditing and possible future reprocessing. 
No placeholder games or inferred AppID mappings will be created. The expected import coverage is 89.89% of source observations. 
The loader must verify and report matched/excluded counts and stop for investigation if the source measurements differ from the approved baseline. 
These counts describe the validated source, **not yet completed database inserts**. See [ADR 011](decisions/011-unmatched-player-appids.md) for the full policy and validation requirements.

