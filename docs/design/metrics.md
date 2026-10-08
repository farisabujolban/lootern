# Metrics Design

**Status:** Proposed — accepted by Faris on October 7, 2026; awaiting team review.

Decision and rationale: [ADR 001](../decisions/001-metrics-model.md).
Project overview: [Project Design](../design.md).

This contract separates catalog snapshots from monthly concurrent-player
statistics. It is proposed; executable tables are not yet implemented.

## Entities, fields, and keys

| Entity | Key | Fields and meaning |
| --- | --- | --- |
| SourceSnapshot | `source_snapshot_id` | Source name/URL, dataset version when known, file SHA-256, download/import times when recorded, and nullable `observed_at`. Identifies a reproducible source artifact; it does not imply an observation date. |
| GameSnapshotMetrics | `(appid, source_snapshot_id)` | Nullable `average_playtime_minutes`, `median_playtime_minutes`, `owners_lower`, `owners_upper`, and per-playtime-field quality reasons. Playtime is a lifetime snapshot measure only where the source mapping verifies that meaning. |
| MonthlyPlayerStats | `(appid, month)` | `avg_concurrent_players` as a decimal, `peak_concurrent_players` as an integer, and `source_snapshot_id` for provenance. One record per game/reporting month from the selected monthly source. |

Both metrics entities reference Game by AppID and the independent SourceSnapshot
by its generated identifier. Reimports reuse the artifact identified by source
name and file SHA-256; audit repeated import executions separately if needed.

Store `month` as a first-of-month DATE (e.g. `2021-09-01`), a reporting period.
Record download/import instants with time zone; keep observation dates unknown
unless supplied. Release, publication, and acquisition dates cannot substitute
for observation dates. Preserve coarser source date precision in provenance.

The monthly key assumes one authoritative source. Review game/month conflicts;
multiple competing sources require a new key/query policy. Stage unmatched
AppIDs for resolution under #36 before loading Game foreign keys.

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

Verified October 7, 2026 for FronkonGames JSON v52 (adoption pending under #35).
The [author](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset)
identifies the upstream scraper as its generator; the local export contains
all four fields below.

[SteamSpy's API definitions](https://steamspy.com/api.php) specify minutes for
all four fields: `*_forever` is accumulated playtime since March 2009, while
`*_2weeks` covers the last two weeks. Here “lifetime” is shorthand for the
source's accumulated `forever` window, not a claim of complete pre-2009 history.

The [upstream scraper at a pinned revision preceding the dataset release](https://github.com/FronkonGames/Steam-Games-Scraper/blob/a91bd6f1f02e1946714a0ea17a173a6b9479a0a6/SteamGamesScraper.py#L402-L428)
copies the fields without conversion, as does the current revision. The export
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

## Implementation follow-up

Record team approval in [ADR 001](../decisions/001-metrics-model.md) and merge
[PR #47](https://github.com/farisabujolban/lootern/pull/47) before closing
[#37](https://github.com/farisabujolban/lootern/issues/37). Implement the contract
in DDL, transformations, and queries under #23, #26, #27, #24, #29, and #32.
Catalog adoption (#35), unmatched AppIDs (#36), and ranking period/weighting/
coverage (#40) remain separate. Verify source mappings if another catalog is adopted.
