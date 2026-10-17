# Metrics Design

Decision and rationale: [ADR 001](../decisions/001-metrics-model.md).
Project overview: [Project Design](README.md).

## Problem, goals, and scope

The original PlayerStats model mixes catalog playtime/ownership snapshots with
monthly player counts. A snapshot records a source's measurements; a monthly
row describes a reporting period. Conflating them could make answers claim
history the sources do not supply or rank publishers by playtime instead of
concurrent players.

The initial contract separates those periods, preserves source identity, and keeps
unknown values distinguishable from measured zeros. It covers metrics imports
and query semantics, not catalog adoption, publisher ranking policy, historical
price/review collection, or the complete schema. Tables and their constraints are implemented in revision
`0003_application_schema`; explicit loaders implement the import contract; analytical agent tools remain future work.

## Approach and data lifecycle

GameSnapshotMetrics holds playtime/owner measurements for one game and source
artifact. MonthlyPlayerStats holds average/peak concurrent players for one
game/month. Both reference SourceSnapshot for provenance. Steam AppID is the
game identifier; NULL represents an unknown analytical value.

For an import, the proposed loader would:

1. Preserve the raw file and identify its source artifact by source name and
   SHA-256 content hash. Reuse that identity for a repeated import.
2. Parse records in staging and apply the source-specific mappings below.
   Hold unmatched AppIDs and invalid/conflicting rows for review.
3. Load valid rows under the defined keys and constraints. A repeated file
   must not create duplicate metrics; changed values under an existing monthly
   key require review.
4. Let queries join monthly counts to games and publishers, derive adjacent-month
   trends, and report usable measurement counts. Snapshot values remain separate.

The extra joins buy temporal correctness and source traceability. Keeping all
values in monthly PlayerStats would imply unsupported history; putting snapshots
on Game is simpler for a single artifact but obscures multiple-source identity.
A generic metric/value model offers flexibility at the cost of less direct
field constraints. [ADR 001](../decisions/001-metrics-model.md) records the tradeoffs.

## Monthly-player source evidence

The October 6, 2026 full-file inspection of
[Steam Player Data](https://www.kaggle.com/datasets/jackogozaly/steam-player-data)
found 5,271 rows for 98 AppIDs, covering July 2012 through September 2021.
All `URL` values yielded Steam AppIDs; no AppID/`Date` pairs were duplicated,
and every `Month_Year` label agreed with `Date`. These are source observations,
not imported database counts.

Map `URL` to AppID, `Date` to the reporting month, `Avg_players` to decimal
average concurrent players, and `Peak_Players` to integer peak concurrent
players. Preserve source-snapshot provenance. `Gain` and `Percent_Gain` each
have 98 blank values; retain them in raw/staged evidence and derive analytical
trends using the adjacent-month rules below. Missing changes are not zero.

The original 2019 catalog joined 60 of the 98 AppIDs and 4,648 monthly rows.
The selected March catalog joins 87 AppIDs and 4,738 rows, leaving 11 AppIDs
and 533 rows unmatched. These are different catalog joins, not conflicting
measurements. Resolve database treatment under #36 without inventing metadata
or silently dropping unmatched observations.

The [original inspection](https://github.com/farisabujolban/lootern/blob/0f0c7b205b25d33c659298deb84c66e5c1d7e54a/docs/dataset-inspection.md)
preserves the retired 2019 mappings, query-gap assessment, and normalization
findings. The checked-in [dataset profile](../dataset-profile.json) records
that inspection's exact fields, unmatched IDs, and input hashes. Its 2019
catalog results and GBP provenance do not describe March. The
[selected-source validation](../catalog-validation/README.md) owns March
measurements and the pinned monthly input hash.

To reproduce the older two-file inspection after acquiring those specific
inputs in ignored `data/raw/`, run from the repository root:

```sh
uv run --locked --extra analysis python scripts/inspect_datasets.py data/raw/steam.csv data/raw/Valve_Player_Data.csv > /tmp/lootern-dataset-profile.json
```

Compare its input hashes with `docs/dataset-profile.json` before comparing
measurements. The output path keeps the checked-in historical profile intact.
The March validator checks monthly AppID joins only; it does not refresh the
other monthly-field observations recorded here.

## Entities, fields, and keys

### SourceSnapshot — one source artifact

Key: `source_snapshot_id`. Record source name/URL, known dataset version, file
SHA-256, and recorded download/import times. `observed_at` is nullable and used
only when known; artifact identity does not imply an observation date.

### GameSnapshotMetrics — one game per artifact

Key: `(appid, source_snapshot_id)`. Fields: nullable
`average_playtime_minutes`, `median_playtime_minutes`, `owners_lower`,
`owners_upper`, and independent average/median quality reasons. Use lifetime
playtime only where the source verifies that window.

### MonthlyPlayerStats — one game per reporting month

Key: `(appid, month)`. Fields: decimal `avg_concurrent_players`, integer
`peak_concurrent_players`, and provenance `source_snapshot_id`. The key
assumes one authoritative monthly source.

Both metrics entities reference Game by AppID and the independent SourceSnapshot
by its generated identifier. Audit repeated import executions separately if needed.

Store `month` as a first-of-month DATE (e.g. `2021-09-01`), a reporting period.
Record download/import instants with time zone; keep observation dates unknown
unless supplied. Release, publication, and acquisition dates cannot substitute
for observation dates. Preserve coarser source date precision in provenance.

Review game/month conflicts; multiple competing sources require a new key/query
policy. Resolve unmatched AppIDs under #36 before loading Game foreign keys.

## Entity–relationship (ER) model

This diagram covers the metrics portion of the proposed implementation.
See the [original and full proposed ER diagrams](../diagrams/README.md) for
comparison across the whole conceptual model.

```mermaid
erDiagram
    Game ||--o{ GameSnapshotMetrics : has
    Game ||--o{ MonthlyPlayerStats : has
    SourceSnapshot ||--o{ GameSnapshotMetrics : supplies
    SourceSnapshot ||..o{ MonthlyPlayerStats : supplies
    Game {
        bigint appid PK
    }
    SourceSnapshot {
        bigint source_snapshot_id PK
        string source_name
        string file_sha256
        string dataset_version
        timestamp observed_at "nullable; only if known"
    }
    GameSnapshotMetrics {
        bigint appid PK, FK
        bigint source_snapshot_id PK, FK
        numeric average_playtime_minutes "nullable"
        numeric median_playtime_minutes "nullable"
        bigint owners_lower "nullable"
        bigint owners_upper "nullable"
        string average_playtime_quality
        string median_playtime_quality
    }
    MonthlyPlayerStats {
        bigint appid PK, FK
        date month PK
        numeric avg_concurrent_players
        bigint peak_concurrent_players
        bigint source_snapshot_id FK
    }
```

## Playtime and missing values

Verify each catalog's units and measurement window before loading minute fields.
Nik Davis [renames SteamSpy's forever fields](https://nik-davis.github.io/posts/2019/steamspy-data-cleaning/)
to average_playtime and median_playtime; other catalogs need their own verification.
Recent/two-week values remain separate from lifetime fields.

Preserve raw inputs. Apply these analytical rules independently to average and median:

| Source value | Analytical value | Quality reason |
| --- | --- | --- |
| Ambiguous zero | NULL | `ambiguous_source_zero` |
| Missing | NULL | `missing_source_value` |
| Unverified units or meaning | NULL | `unverified_definition` |
| Verified measurement, including measured zero | Nonnegative value in minutes | — |

Convert minutes to hours only for display.

NULLs must not be replaced with zero in averages or rankings. Report usable
measurement counts and coverage because excluding unknowns can bias comparisons.
Snapshot `peak_ccu` must not populate monthly peak players: its source-specific
measurement period needs separate verification and representation if retained.

## Verified Fronkon playtime mapping

Historical evidence only. March 2025 is the sole catalog under
[ADR 002](../decisions/002-catalog-source.md); Fronkon is excluded from the
import and is not a fallback. Verify March units and measurement windows
independently under the [catalog import design](catalog-import.md).

Verified October 7, 2026 for FronkonGames JSON v52.
The [author](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset)
identifies the upstream scraper as its generator; the local export contains
all four fields below.

[SteamSpy's API definitions](https://steamspy.com/api.php) specify minutes for
all four fields: `*_forever` is accumulated playtime since March 2009, while
`*_2weeks` covers the last two weeks. Here “lifetime” is shorthand for the
source's accumulated `forever` window, not a claim of complete pre-2009 history.

The [upstream scraper at a pinned revision preceding the dataset release](https://github.com/FronkonGames/Steam-Games-Scraper/blob/a91bd6f1f02e1946714a0ea17a173a6b9479a0a6/SteamGamesScraper.py#L402-L428)
copies the fields without conversion. The export
does not identify its exact generator commit or per-record capture dates.

| Fronkon JSON field | SteamSpy field | Meaning / destination |
| --- | --- | --- |
| `average_playtime_forever` | `average_forever` | Mean accumulated playtime, minutes → `average_playtime_minutes` |
| `median_playtime_forever` | `median_forever` | Median accumulated playtime, minutes → `median_playtime_minutes` |
| `average_playtime_2weeks` | `average_2weeks` | Mean last-two-weeks playtime, minutes; not loaded into lifetime or monthly fields |
| `median_playtime_2weeks` | `median_2weeks` | Median last-two-weeks playtime, minutes; not loaded into lifetime or monthly fields |

When SteamSpy returns no usable response, the scraper writes zero playtime
and `estimated_owners = "0 - 0"`. Successful responses may also contain zeros;
the export has no success flag. Apply the ambiguous-zero rule above, and map
Fronkon's `0 - 0` owner placeholder to NULL bounds. Valid intervals such as
0–20,000 remain ranges.

The same direct mapping sets `peak_ccu` from SteamSpy's `ccu`, defined as
yesterday's peak concurrent users. That is neither a monthly peak nor proof
of the day before the dataset was downloaded; record capture dates are unknown.

## Ownership and derived trends

Parse verified owner intervals into BIGINT lower/upper bounds. Require both
bounds together or both NULL, with `0 <= owners_lower <= owners_upper`.
An interval such as 0–20,000 is a range, not missing data merely because its
lower bound is zero. Unverified placeholders and invalid intervals remain
unknown in analytical columns and are retained in raw/staged data for review.
Do not present an interval midpoint as an exact owner count.

Derive Gain and Percent_Gain in a query/view from monthly averages rather than
store redundant analytical columns. Compute Gain as current minus preceding
month's average, and Percent_Gain as 100 times Gain divided by the preceding
average. Require the immediately preceding calendar month and both averages;
otherwise return NULL. Percent_Gain is also NULL if the preceding average is
zero. Negative gains are valid; a measured unchanged average yields zero.
Preserve imported trend values, including blanks, in raw/staged data for audit.

For monthly records require nonnegative counts and average <= peak. Review
invalid rows in staging rather than coercing them into valid-looking values.
Absent months are absent records, not invented zero-player months.

## Validation and delivery

Source definitions and the Fronkon mapping above have been inspected; schema constraints now have executable tests; loader/query checks remain proposed. Validate these behaviors before
using metrics in demonstrations:

| Requirement | Proposed acceptance check |
| --- | --- |
| Stable source identity and keys | Import the same artifact twice; source and metric row counts stay unchanged. |
| Honest missingness and units | Verify ambiguous zero, missing, unverified, and measured-zero cases independently for average/median; confirm recent fields never enter lifetime columns. |
| Valid owners and monthly counts | Reject invalid bounds, negative counts, and average > peak; preserve affected raw records for review. |
| Correct monthly trends | Check adjacent, skipped, and zero-baseline months; missing/undefined changes return NULL. |
| Traceable coverage | Reconcile loaded, unmatched, invalid, and conflicting rows against staging; answers report usable counts. |

Implement approved keys/constraints first, then transformations and example
queries under #23, #26, #27, #24, #29, and #32. Verify an initial import in an
isolated database before loading the demonstration database; preserve existing
raw inputs and database volumes. The implemented monthly and snapshot tables are separate; no PlayerStats table
exists. If later schema work introduces one, document migration/recovery before
replacing its data.

The model in [ADR 001](../decisions/001-metrics-model.md) is the initial
contract recorded by [PR #47](https://github.com/farisabujolban/lootern/pull/47)
for [#37](https://github.com/farisabujolban/lootern/issues/37). Catalog selection
follows ADR 002; unmatched AppIDs (#36) and ranking period/weighting/coverage
(#40) remain separate. Later changes to implemented tables require an explicit
Alembic revision under [ADR 009](../decisions/009-use-alembic-sql-migrations.md),
with any required backfill, query changes, and recovery checks. Do not edit an
applied migration to change an existing database.

## Operational boundaries and unresolved implementation contracts

The metrics are public game-level aggregates, not individual player records.
Imports need database writes; user-facing analysis follows the proposal's
read-only tool boundary. Keep database credentials out of source files and
diagnostic output. Restricted analytical access remains the separate work in
[#42](https://github.com/farisabujolban/lootern/issues/42) and
[#43](https://github.com/farisabujolban/lootern/issues/43).

The loader implementation must resolve the following before its first real
import; this design does not claim that these contracts already exist:

| Unresolved contract | Required verification before delivery |
| --- | --- |
| Conflict resolution and concurrent imports | Establish what happens when the same monthly key has different values or two imports overlap; verify the agreed behavior without silent replacement. |
| Transaction boundaries, interrupted imports, and retries | Establish atomic rollback or resumable recovery, then interrupt an import and retry it; reconcile the result without duplicate or unexplained partial rows. |
| Monthly-field nullability and verified quality status | Define the stored representation and check missing/verified cases against the schema and query behavior. |
| Import diagnostics and operational responsibility | Identify the maintainer in the implementation task; reconcile loaded, unmatched, invalid, and conflicting counts and record failures without credentials. |

Competing monthly sources would require a revised key/query policy; a different
catalog requires its own verified mapping. If an isolated import fails its
acceptance checks, stop before loading the demonstration database and preserve
the raw artifact and diagnostics for correction. Recovery for later populated
schemas must be designed against their actual data rather than assumed here.

## Import-policy follow-through

[ADR 011](../decisions/011-source-aware-imports.md) and the
[import lifecycle](catalog-import.md#import-lifecycle-and-failure-boundaries)
resolve import failures and reprocessing. Unmatched monthly AppIDs are excluded
from PostgreSQL with reported counts and preserved raw CSV. Conflicting matched
measurements are staged, retain their accepted value, and require an explicit
source-conditional correction. The game/month key and measurement definitions
above remain unchanged.
