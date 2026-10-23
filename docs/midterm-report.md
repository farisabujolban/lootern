# Midterm report

**Application:** Lootern
**Contributors:** Arsene Babin, Diego Gayosso Hernandez, Faris Abujolban, Caden Foley.
**Schedule:** See the [midterm milestone](../README.md#midterm-report-and-database-demonstration).

## Application scope

Lootern supports planned Steam game discovery, comparison, and player-statistics
analysis through a React interface, FastAPI, an AI agent, and PostgreSQL.
The implemented agent inspects schema metadata; game search, analytical queries,
and further agent tools are outside this midterm demonstration. The catalog and monthly player data are loaded by `scripts/clean_data.py` (PR #99), and the console demonstration is `sql/queries.sql` (PR #98); see Population results and SQL demonstrations below.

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
Executed comparison (March 2025 catalog, Kaggle version 2; SELECT 4 in `sql/queries.sql`, PR #98). Hades (AppID 1145360, released 2020-09-17) lists a price of 24.99 with 271,755 positive and 4,795 negative reviews, a derived positive share of 98.3% over 276,550 reviews. Hollow Knight (AppID 367520, released 2017-02-24) lists 14.99 with 388,369 positive and 11,795 negative reviews, 97.1% over 400,164 reviews. The source's own `num_reviews_total` and `pct_pos_total` are kept separately (Hades 255,511 and 98; Hollow Knight 357,036 and 97) and differ from the count-pair totals, so the derived share uses only the positive and negative counts. Prices are catalog values whose currency has not been verified, so no monetary comparison is made beyond the listed numbers. This is a single snapshot: it shows no price history, review trend, or recent-review sentiment, and the observation dates of these values are unknown.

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
instances. The catalog and monthly player data are loaded by `scripts/clean_data.py` (PR #99). The full procedure is reproduced step by step in `docs/demo.md`.

### Population results

`scripts/clean_data.py` computes the SHA-256 of both inputs (recorded in `source_snapshot`), cleans them, and writes a COPY-based seed that loads in one transaction into an empty database; it refuses to load into a database that already has games. The generated seed is about 50 MB and is not committed to Git; it is produced by the script and copied to `sql/seed.sql`, which is ignored by Git. Inputs: `games_march2025_cleaned.csv` (Kaggle version 2, SHA-256 beginning `04d8df27`) and `Valve_Player_Data.csv` (version 1, beginning `5b2e8381`); the full hashes are in `docs/demo.md`. Loading was rehearsed on fresh PostgreSQL 17.11 databases.

| Table | Rows |
| --- | ---: |
| game | 89,618 |
| review | 89,618 |
| developer | 60,096 |
| publisher | 49,839 |
| genre | 33 |
| tag | 452 |
| category | 40 |
| game_developer | 97,833 |
| game_publisher | 92,473 |
| game_genre | 258,024 |
| game_tag | 1,008,987 |
| game_category | 376,084 |
| monthly_player_stats | 4,738 |
| source_snapshot | 2 |
| game_snapshot_metrics | 0 (not loaded) |

Reconciliation: all 89,618 catalog rows loaded as games, with no skipped, duplicate, or blank-title records, and one `required_age` value was set to NULL. Every game has a review row. Of 5,271 monthly observations, 4,738 loaded and 533 were excluded; the excluded rows belong to the 11 unmatched AppIDs of ADR 011 (10, 480, 550, 8930, 1100600, 1225330, 1259970, 1281930, 1293830, 1329410, 1644960), which matches the expected counts. Playtime and owner metrics (`game_snapshot_metrics`) were not loaded. The example titles Hades (1145360), Hollow Knight (367520), and Stardew Valley (413150) are present, and the post-2020 Strategy count query reproduces the 2,856 candidates from the validation evidence. Column types as loaded: `price` NUMERIC(12,2), `release_date` DATE, `appid` BIGINT, and `required_age` SMALLINT.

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

## SQL demonstrations

The demonstration is one script, `sql/queries.sql` (PR #98), run in the PostgreSQL console against the loaded database. It prints a tables section, four labeled SELECT examples, and INSERT, UPDATE, and DELETE examples. The write examples touch only rows the script creates (AppID 99999999) and run inside one transaction that ends in ROLLBACK, so the catalog is unchanged afterwards. Two consecutive runs on the loaded catalog produced identical output. The complete output, with the setup, generation, loading, and demo commands, is in `docs/demo.md` (PR #99).

### Tables and column types

`\dt` lists the 15 tables, and `\d game` shows the column types: `appid` BIGINT, `title` TEXT, `release_date` DATE, `price` NUMERIC(12,2), `required_age` SMALLINT, and BOOLEAN platform flags, with check constraints. The section also prints the first rows of `game`, `review`, `genre`, `publisher`, and `monthly_player_stats`, and row counts for the main tables.

### SELECT examples

Ranking, tie-breaking, and eligibility follow the rules agreed on issue #40.

**SELECT 1: well-reviewed games tagged Strategy, released after 2020** (at least 100 reviews, over 90% positive). The catalog's Strategy tag includes some puzzle and casual titles, so this lists games tagged Strategy.

| Title | Reviews | Positive |
| --- | ---: | ---: |
| Altered | 118 | 100.0% |
| Star Stuff | 159 | 99.4% |
| Star Leaping Story | 143 | 99.3% |

**SELECT 2: publishers ranked by average monthly concurrent players.** The window is 2020-10 to 2021-09, the latest 12 months in the player data (which ends in September 2021). Each game is averaged over all 12 months, then those averages are averaged per publisher; a game with several publishers counts toward each.

| Publisher | Games with data | Listed games | Average players |
| --- | ---: | ---: | ---: |
| Valve | 4 | 15 | 291,443 |
| KRAFTON, Inc. | 1 | 6 | 184,416 |
| Facepunch Studios | 1 | 4 | 82,568 |
| Bungie | 1 | 1 | 62,278 |
| Rockstar Games | 2 | 12 | 53,922 |

**SELECT 3: best-rated free-to-play shooters.** Free-to-play means price 0 and the Free To Play genre (14,160 games are priced at 0, and 8,795 of them also carry the genre), Shooter is the exact tag, and at least 100 reviews are required.

| Title | Reviews | Positive |
| --- | ---: | ---: |
| The Expendabros | 18,163 | 97.2% |
| Servants of Harvest Wish (AppID 1351170) | 379 | 96.8% |
| Shotgun Witch | 1,038 | 96.8% |
| RED HOT VENGEANCE | 3,375 | 96.2% |
| Island Saver | 3,498 | 95.3% |

**SELECT 4: Hades and Hollow Knight.** The snapshot comparison is reported under Price and review comparison above.

### INSERT, UPDATE, and DELETE

The INSERT adds a demo game (AppID 99999999) with a Strategy genre link and a review row of 90 positive and 10 negative reviews (total 100), then selects the joined row. The UPDATE changes that game's price from 9.99 to 4.99. The DELETE removes the review, genre-link, and game rows, children first because the foreign keys do not cascade, and a count confirms no demo rows remain. The transaction then ends in ROLLBACK, and a final query shows 89,618 games and no demo game.

## Proposal coverage

| Proposal item | Status |
| --- | --- |
| Game, Developer, Publisher, Genre, Tag, Review entities | Implemented and loaded |
| PlayerStats time series | Implemented as `monthly_player_stats` and loaded (4,738 rows) |
| DLC entity and base-game relationship | Deferred under ADR 003; the source data lacks DLC identifiers |
| Example 1: Strategy games after 2020 over 90% positive | SELECT 1 |
| Example 2: publisher with the highest average player count | SELECT 2 |
| Example 3: games similar to a given game | Not in the SQL demonstration; rule agreed on issue #40 for the agent's search tool |
| Example 4: best-rated free-to-play shooter | SELECT 3 |
| Example 5: compare two games | SELECT 4 (snapshot comparison; no price or review history) |
| Example 6: developers with the most DLC | Deferred with DLC (ADR 003) |

## Known limitations

- Foreign keys do not cascade deletion, so deletes remove child rows first.
- `game_snapshot_metrics` (playtime and owner estimates) is not loaded.
- Monthly player data ends in September 2021 and covers 87 matched games.
- Prices are catalog values with unverified currency, and a single snapshot provides no history.
- The Strategy tag in this catalog includes some non-strategy titles.

## Contributions

- **Arsene Babin:** data cleaning and loading (`scripts/clean_data.py`, PR #99), the demonstration script `sql/queries.sql` (PR #98), `docs/demo.md`, the query definitions on issue #40, the API-type test fix (PR #97), and this results section of the report.
- **Diego Gayosso Hernandez:** (add)
- **Faris Abujolban:** (add)
- **Caden Foley:** (add)
