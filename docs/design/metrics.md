# Metrics Design

**Status:** Proposed — accepted by Faris on October 7, 2026; awaiting team review.

Decision and rationale: [ADR 001](../decisions/001-metrics-model.md).
Project overview: [Project Design](../design.md).

This proposed contract adjusts the submitted PlayerStats entity by separating catalog snapshot
measurements from monthly concurrent-player statistics. It does not change the
submitted proposal or claim that executable tables already exist.

## Entities, fields, and keys

| Entity | Key | Fields and meaning |
| --- | --- | --- |
| SourceSnapshot | `source_snapshot_id` | Source name/URL, dataset version when known, file SHA-256, download/import times when recorded, and nullable `observed_at`. Identifies a reproducible source artifact; it does not imply an observation date. |
| GameSnapshotMetrics | `(appid, source_snapshot_id)` | Nullable `average_playtime_minutes`, `median_playtime_minutes`, `owners_lower`, `owners_upper`, and per-playtime-field quality reasons. Playtime is a lifetime snapshot measure only where the source mapping verifies that meaning. |
| MonthlyPlayerStats | `(appid, month)` | `avg_concurrent_players` as a decimal, `peak_concurrent_players` as an integer, and `source_snapshot_id` for provenance. One record per game/reporting month from the selected monthly source. |

Both metrics entities reference Game by Steam AppID and SourceSnapshot by its
identifier. SourceSnapshot is independent of Game. Its identifier is generated;
reimports must reuse the source artifact identified by source name and file
SHA-256 rather than create duplicate metric records. Record import executions
separately if repeated-import auditing is needed.

Use a DATE at the first day of the month for `month`, such as `2021-09-01`.
It labels the reporting period; it is not an observation timestamp. Store
actual recorded download/import instants with time zone. Never substitute
release, publication, download, or import dates for an unknown observation date.
If a source supplies a date at coarser precision, preserve that precision in
its provenance rather than manufacture an exact instant.

The monthly key assumes one authoritative monthly source. Conflicting rows
for the same game/month require review rather than silent overwrite. Supporting
multiple competing monthly sources later requires an explicit key/query policy.
Unmatched AppIDs remain in staging for resolution under #36 before loading
tables that require a Game foreign key.

## ER relationships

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

Verify each selected catalog's units and lifetime/recent meaning from source
documentation or transformation code before populating the minute fields.
The original Nik Davis catalog [renames SteamSpy's average_forever and
median_forever](https://nik-davis.github.io/posts/2019/steamspy-data-cleaning/)
to average_playtime and median_playtime; that transformation alone does not
verify units for another catalog. Recent/two-week measurements must not be
loaded into the lifetime fields.

Keep raw inputs unchanged. For an ambiguous source zero, write NULL to the
analytical field and record `ambiguous_source_zero`; retain a verified measured
zero as zero. Missing values use NULL with `missing_source_value`. Unverified
units or metric meaning use NULL with `unverified_definition` until verified.
Apply these rules independently to average and median. Verified values are
nonnegative. Display hours by converting minutes at presentation time.

NULLs must not be replaced with zero in averages or rankings. Report usable
measurement counts and coverage because excluding unknowns can bias comparisons.
Snapshot `peak_ccu` must not populate monthly peak players: its source-specific
measurement period needs separate verification and representation if retained.


## Verified Fronkon playtime mapping

Verified October 7, 2026 for the recommended FronkonGames JSON source plan
(Kaggle version 52; catalog adoption remains #35). The
[dataset author](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset)
identifies the upstream scraper as its generator. The local JSON contains all
four playtime fields listed below.

[SteamSpy's API definitions](https://steamspy.com/api.php) specify minutes for
all four fields: `*_forever` is accumulated playtime since March 2009, while
`*_2weeks` covers the last two weeks. Here “lifetime” is shorthand for the
source's accumulated `forever` window, not a claim of complete pre-2009 history.

The [upstream scraper at a pinned revision preceding the dataset release](https://github.com/FronkonGames/Steam-Games-Scraper/blob/a91bd6f1f02e1946714a0ea17a173a6b9479a0a6/SteamGamesScraper.py#L402-L428)
copies these fields directly without unit conversion. The current upstream
revision has the same assignments. This verifies the source mapping; the
dataset does not identify the exact generator commit or each record's capture
date, so neither is invented.

| Fronkon JSON field | SteamSpy field | Meaning / destination |
| --- | --- | --- |
| `average_playtime_forever` | `average_forever` | Mean accumulated playtime, minutes → `average_playtime_minutes` |
| `median_playtime_forever` | `median_forever` | Median accumulated playtime, minutes → `median_playtime_minutes` |
| `average_playtime_2weeks` | `average_2weeks` | Mean last-two-weeks playtime, minutes; not loaded into lifetime or monthly fields |
| `median_playtime_2weeks` | `median_2weeks` | Median last-two-weeks playtime, minutes; not loaded into lifetime or monthly fields |

The scraper's failure branch writes zero to every playtime field when
SteamSpy returns no usable response, and writes `estimated_owners = "0 - 0"`.
Successful responses may also contain zeros. The export has no explicit
success/failure flag, so an individual zero cannot be classified from its
value alone. Preserve raw zeros and keep analytical playtime NULL with
`ambiguous_source_zero` unless separate evidence establishes a measured zero.
Treat Fronkon's `0 - 0` ownership value as an ambiguous placeholder, with both
analytical bounds NULL; retain valid intervals such as 0–20,000.

The same direct mapping sets `peak_ccu` from SteamSpy's `ccu`, defined as
yesterday's peak concurrent users. That is neither a monthly peak nor proof
of the day before the dataset was downloaded; record capture dates are unknown.

This verification covers the recommended Fronkon source. If #35 adopts another
catalog, verify that catalog's transformations before loading its playtime
fields; similar column names alone do not establish equivalent definitions.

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

## Implementation follow-up

Fronkon's playtime units and windows are verified above. Team review and merge
of [PR #47](https://github.com/farisabujolban/lootern/pull/47) remain before
closing [#37](https://github.com/farisabujolban/lootern/issues/37). Record team
approval in [ADR 001](../decisions/001-metrics-model.md) when it occurs.

Implement this contract in the full DDL, transformations, and example queries
under #23, #26, #27, #24, #29, and #32. Catalog adoption (#35), unmatched AppIDs
(#36), and publisher ranking period/weighting/coverage (#40) remain separate
decisions. If another catalog is adopted, verify its mapping before importing
its metrics. The zero policy preserves unknown measurements; it does not claim
that each raw zero's meaning has been established.

