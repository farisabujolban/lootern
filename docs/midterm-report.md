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
These counts describe the validated source, **not yet completed database inserts**. See [ADR 004](decisions/004-unmatched-player-appids.md) for the full policy and validation requirements.

### Data sources and field-to-table mapping

The database uses the March 2025 Steam catalog (`games_march2025_cleaned.csv`, Kaggle version 2) and the separate monthly-player dataset (`Valve_Player_Data.csv`). Steam `appid` is the sole cross-source join identifier. The selected catalog contains 89,618 unique AppIDs; the monthly source has 5,271 observations across 98 AppIDs. Under the approved Issue #36 Option A policy, 4,738 monthly observations for 87 AppIDs are eligible for import and 533 observations across 11 unmatched AppIDs are excluded from PostgreSQL while the original CSV is retained for audit. These are source-validation counts, not loaded database counts.

Catalog scalar fields populate `game`; aggregate review fields populate `review`; developer, publisher, genre and tag collections populate distinct lookup tables and their game association tables. Monthly average and peak concurrent players populate `player_stats` keyed by `(appid, month_year)`; dates normalize to the first day of each month. Missing age sentinel `-1` becomes SQL NULL; collection values are parsed safely, trimmed and deduplicated; empty collections create no associations. Source review totals remain independent and no unsupported DLC relationships or historical price/review trends are inferred.

The full source-to-table mapping, cleaning rules, output-file contract and validation gates are documented in [source-field-mapping.md](design/source-field-mapping.md). Actual cleaned and loaded counts will be reported after Issues #29 and #30 execute.

## Source cleaning and validation (Issue #29)
## Inputs and reproducibility

Inputs: `data/games_march2025_cleaned.csv` (Kaggle March 2025 catalog, version 2) and `data/Valve_Player_Data.csv` (monthly SteamCharts observations). The folder /data does not contain the files due to the limit size github enforces, once downloaded from the source. Run from the repository root:

```bash
python3 scripts/clean_data.py --catalog data/games_march2025_cleaned.csv --monthly data/Valve_Player_Data.csv --out data/cleaned
```

The script requires only the Python 3.9+ standard library. It does not modify raw files. The cleaned outputs are UTF-8 CSVs with stable sorting, deterministic surrogate lookup IDs, and a JSON validation report including SHA-256 input and output hashes. These generated CSVs are *not* evidence of database inserts.

## Rules

- Require unique positive Steam AppIDs and nonempty titles. Parse ISO release dates and explicit platform Boolean strings.
- Convert `required_age = -1` to empty/SQL NULL (1 row). Convert `num_reviews_total = -1` and `pct_pos_total = -1` to empty/SQL NULL (36,419 rows for each field). Other numeric values must satisfy their SQL ranges. Preserve the original `positive`, `negative`, `num_reviews_total`, and `pct_pos_total` measurements separately; never force their totals to agree.
- Parse developer/publisher/genre lists and tag dictionaries with `ast.literal_eval`, not `eval`. Ignore blank names, trim names, deduplicate exact matches, and create lookup and association CSVs. Tag weights are not included in the current schema.
- Extract monthly AppIDs from SteamCharts URLs. Require `Date` to be the first of the month, verify it agrees with `Month_Year`, and reject duplicate AppID/month keys. Retain `Avg_players` as decimal and `Peak_Players` as integer.
- Issue #36 Option A: only include monthly observations whose AppIDs occur in the catalog. Keep unmatched records in the original CSV and record their AppIDs/counts in the validation JSON. Do not invent game rows or match by game title.
- Fail with an identifiable row and reason for malformed required values or duplicate keys. Write cleaned output only after both inputs have passed validation. Repeated runs with identical inputs should generate identical outputs.

## Measured cleaned output counts

| CSV | Rows |
| --- | ---: |
| `game.csv` | 89,618 |
| `review.csv` | 89,618 |
| `player_stats.csv` | 4,738 |
| `developer.csv` | 60,096 |
| `publisher.csv` | 49,839 |
| `genre.csv` | 33 |
| `tag.csv` | 452 |
| `game_developer.csv` | 97,833 |
| `game_publisher.csv` | 92,473 |
| `game_genre.csv` | 258,024 |
| `game_tag.csv` | 1,008,987 |

Catalog source: 89,618 rows, 89,618 distinct AppIDs. Monthly source: 5,271 observations across 98 AppIDs; 4,738 observations across 87 AppIDs matched, and 533 observations across 11 AppIDs excluded. Thus 4,738 + 533 = 5,271. No catalog rows were dropped. There were no missing release dates in this run.

## Boundaries

The outputs follow the eleven-table mapping established under Issue #23/#24. `review` is one snapshot per catalog game, not an individual review table. Currency, historical price/review trends, and DLC parent relationships are not inferred. Issue #30 must load or convert these CSVs in foreign-key-safe order and verify PostgreSQL results separately. The full source and output SHA-256 values are in `data/cleaned/validation_report.json`.

## Relationship and integrity implementation (Issue #27)

The PostgreSQL schema implements eleven tables: seven entity tables from Issue #26 and four junction tables (`game_developer`, `game_publisher`, `game_genre`, `game_tag`) added in Issue #27. Each junction table has a composite primary key consisting of `appid` and its related lookup-table ID, and two foreign keys referencing the parent tables. This models the four many-to-many relationships while preventing duplicate pairs and dangling references. A game may have no associated developer, publisher, genre, or tag.

| Relationship | Cardinality from Game | Implementation |
| --- | --- | --- |
| Game–Developer | 0..N to 0..N | `game_developer(appid, developer_id)` |
| Game–Publisher | 0..N to 0..N | `game_publisher(appid, publisher_id)` |
| Game–Genre | 0..N to 0..N | `game_genre(appid, genre_id)` |
| Game–Tag | 0..N to 0..N | `game_tag(appid, tag_id)` |
| Game–Review | 0..1 per game | `review.appid` is PK and FK to `game.appid` |
| Game–PlayerStats | 0..N per game | `player_stats(appid, month_year)` composite PK; `appid` FK |

Each review and monthly player-statistics row must reference an existing game. The review primary key limits each game to at most one aggregate snapshot. The monthly composite primary key prohibits duplicate observations for the same game and month, and the month CHECK requires day 1. All foreign keys use `ON DELETE RESTRICT` so referenced records cannot be deleted while dependent records remain. Existing CHECK constraints enforce nonnegative prices, counts, and player statistics and constrain `pct_pos_total` to 0–100 when supplied. Source review totals are independent measurements; no constraint equates `positive + negative` with `num_reviews_total`. DLC relationships remain deferred; only `game.dlc_count` is retained.

### Relationship and Integrity Constraint Verification

The completed PostgreSQL schema was tested using the `lootern_issue27_test` database.

All eleven relational tables were successfully created, including the four junction tables: `game_developer`, `game_publisher`, `game_genre`, and `game_tag`.

The verification script (`sql/test_constraints.sql`) successfully inserted representative valid records and confirmed that eleven invalid operations were rejected by PostgreSQL.

The rejected operations included duplicate primary keys, nonexistent foreign-key references, invalid numeric values, incorrect monthly dates, and attempts to delete referenced game records.

PostgreSQL returned the expected SQLSTATE error codes:

- `23505`: Unique constraint violation
- `23503`: Foreign-key constraint violation
- `23514`: CHECK constraint violation

All verification tests passed. The test transaction was rolled back to avoid retaining temporary test records.

These results confirm that the implemented relationships and integrity constraints enforce the agreed relational model.
### Monthly player-data matching and exclusions (Issue #36)

The selected March 2025 Steam catalog is the authoritative game catalog for the current implementation.
Monthly player observations from `Valve_Player_Data.csv` are matched to catalog records using Steam `appid`, not game title.
The source-validation report identified 5,271 monthly observations spanning 98 AppIDs.
Of these, 4,738 observations (87 AppIDs) match the catalog and 533 observations (11 AppIDs) do not.

only matched observations are eligible for import into `player_stats`;
unmatched observations are excluded from PostgreSQL while the original CSV is retained for auditing and possible future reprocessing.
No placeholder games or inferred AppID mappings will be created. The expected import coverage is 89.89% of source observations.
The loader must verify and report matched/excluded counts and stop for investigation if the source measurements differ from the approved baseline.
These counts describe the validated source, **not yet completed database inserts**. See [ADR 004](decisions/004-unmatched-player-appids.md) for the full policy and validation requirements.

### Data sources and field-to-table mapping

The database uses the March 2025 Steam catalog (`games_march2025_cleaned.csv`, Kaggle version 2) and the separate monthly-player dataset (`Valve_Player_Data.csv`). Steam `appid` is the sole cross-source join identifier. The selected catalog contains 89,618 unique AppIDs; the monthly source has 5,271 observations across 98 AppIDs. Under the approved Issue #36 Option A policy, 4,738 monthly observations for 87 AppIDs are eligible for import and 533 observations across 11 unmatched AppIDs are excluded from PostgreSQL while the original CSV is retained for audit. These are source-validation counts, not loaded database counts.

Catalog scalar fields populate `game`; aggregate review fields populate `review`; developer, publisher, genre and tag collections populate distinct lookup tables and their game association tables. Monthly average and peak concurrent players populate `player_stats` keyed by `(appid, month_year)`; dates normalize to the first day of each month. Missing age sentinel `-1` becomes SQL NULL; collection values are parsed safely, trimmed and deduplicated; empty collections create no associations. Source review totals remain independent and no unsupported DLC relationships or historical price/review trends are inferred.

The full source-to-table mapping, cleaning rules, output-file contract and validation gates are documented in [source-field-mapping.md](design/source-field-mapping.md). Actual cleaned and loaded counts will be reported after Issues #29 and #30 execute.
