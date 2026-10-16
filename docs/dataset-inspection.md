# Dataset Inspection and ER Mapping

Inspected October 6, 2026. This is research for the group's design discussion;
the original inspection below remains source evidence. The initial metrics
model is specified in the [metrics contract](design/metrics.md). Catalog
selection and DLC scope follow ADRs 002 and 003; remaining mappings are
recommendations until their decisions are resolved.

An October 7 follow-up compared newer sources and fully validated the two
leading candidates. See the [source decision](catalog-selection.md) and
[validation appendix](catalog-validation/README.md). The original measurements
and mappings below describe the 2019 catalog and monthly source.

## What was inspected

Downloaded the two primary public Kaggle archives and profiled every row of
`steam.csv` and `Valve_Player_Data.csv`. Inspected all CSV headers in the
Steam Store Games archive. No database was created or populated.

| Source | Actual coverage | Inspection status |
| --- | --- | --- |
| [Steam Store Games](https://www.kaggle.com/datasets/nikdavis/steam-store-games) | 27,075 rows, 18 columns, unique AppIDs; release dates June 30, 1997-May 1, 2019 | Full main CSV profiled; supplemental CSV headers checked |
| [Steam Player Data](https://www.kaggle.com/datasets/jackogozaly/steam-player-data) | 5,271 monthly rows for 98 distinct AppIDs, July 2012-September 2021 | Full CSV profiled |
| [Steam Games Dataset 2025](https://www.kaggle.com/datasets/artermiloff/steam-games-dataset) | March 2025 cleaned CSV: 89,618 unique AppIDs, 47 columns | Full-file follow-up validated; see the source decision. Other variants remain metadata-only |

The selected catalog is the March 2025 cleaned CSV, Kaggle version 2, under
[ADR 002](decisions/002-catalog-source.md). Fronkon JSON is excluded from the
import and is not a fallback. The [catalog import design](design/catalog-import.md)
describes March's fields and planned transformations; the 2019 mappings below
remain historical evidence. The older catalog's GBP provenance does not transfer.

## Proposed field mappings

| ER entity or relationship | Source fields | Proposed transformation or gap |
| --- | --- | --- |
| Game | `appid`, `name`, `release_date`, `price`, `required_age` in steam.csv | AppID as stable GameID; parse release date; use decimal price and record GBP currency/source snapshot |
| SupportedPlatforms | `platforms` | Split semicolon-separated values; agree on platform representation |
| Developer / Game-Developer | `developer` | Split semicolons, trim, deduplicate names and game/name pairs; preserve names rather than merging by fuzzy similarity |
| Publisher / Game-Publisher | `publisher` | Same transformation; six games have blank publishers, so omit those links rather than creating an empty-name publisher |
| Genre / Game-Genre | `genres` | Split semicolons and create junction records; Shooter is not an actual genre value in this CSV |
| Tag / Game-Tag | `steamspy_tags` | Split semicolons; Shooter is represented as a tag; the supplemental steamspy_tag_data.csv offers a wider tag matrix keyed by AppID |
| Review | `positive_ratings`, `negative_ratings` | Store aggregate counts, not individual reviews; derive total and positive percentage; protect percentage calculation against zero totals |
| GameSnapshotMetrics | `average_playtime`, `median_playtime`, `owners` | Separate snapshot table keyed by AppID/source snapshot; verified playtime in minutes, ambiguous zeros as NULL with quality reasons, owner lower/upper bounds. March needs its own verified mapping; historical Fronkon evidence does not establish March semantics. |
| MonthlyPlayerStats | `URL`, `Date`, `Avg_players`, `Peak_Players` in Valve_Player_Data.csv | Extract AppID; key AppID/month; decimal average and integer peak concurrent players, with source-snapshot provenance. Derive changes only across adjacent calendar months. |
| SourceSnapshot | Dataset source/version, file SHA-256, known acquisition and observation metadata | Reusable source-artifact record; unknown observation dates stay NULL and acquisition times remain separate. See the metrics contract for keys and temporal rules. |
| DLC / HasDLC | No DLC IDs or base-game links in inspected primary files | Deferred from the current analytical model and import scope; [ADR 003](decisions/003-defer-dlc.md) · [Design](design/dlc-scope.md) |

The catalog also supplies `english`, `categories`, and `achievements`.
These are optional additions to discuss rather than existing ER requirements.

## Join and data-quality findings

- Extract AppID from `https://steamcharts.com/app/<id>`. All 5,271 player rows have parseable AppIDs. Avoid joining on names: 42 catalog rows repeat an existing title, and titles differ across sources.
- Of 98 player-data AppIDs, 60 match the catalog and 38 do not. An inner join retains 4,648 monthly rows and excludes 623. Retain unmatched rows for review; do not silently discard them or invent game metadata.
- The catalog has no duplicate AppIDs. The monthly file has no duplicate AppID/Date pairs, and every Month_Year label agrees with Date.
- Multi-valued fields require normalization: 1,670 developer rows, 862 publisher rows, 23,032 genre rows, and 26,517 tag rows contain semicolons.
- `Gain` and `Percent_Gain` each have 98 blanks. They are optional derived trend fields; use NULL rather than zero if retained.
- Both average and median playtime are zero in 20,905 catalog rows. Investigate their meaning before treating them as evidence of no play; no empty cell does not guarantee a measured value.
- There are 2,560 zero-price games. Distinguish a snapshot price of zero from a verified free-to-play classification where needed.
- Every inspected game has a nonzero review total, but the implementation should still handle zero-review games.
- Owner values are intervals such as `0-20000`. Preserve the interval, or use lower/upper bound columns, without presenting its midpoint as an exact owner count.

The dataset author's [cleaning notes](https://nik-davis.github.io/posts/2019/steam-data-cleaning/)
establish that retained prices are in GBP and come from the initial/base
price field. They also show DLC/fullgame fields were removed during cleaning.
The main catalog CSV has no observation timestamp, price history, or review history.

## Gaps against the proposal's example requests

| Proposed request | Can the inspected data support it? | Decision issue |
| --- | --- | --- |
| Strategy games released after 2020 with over 90% positive reviews | Query logic is supported, but this catalog returns no matches because its latest release is in 2019 | [Catalog selection #35](https://github.com/farisabujolban/lootern/issues/35) |
| Publisher with highest average player count | Partially, for the 60 matched games only | [Coverage #36](https://github.com/farisabujolban/lootern/issues/36), [metrics #37](https://github.com/farisabujolban/lootern/issues/37), [ranking rules #40](https://github.com/farisabujolban/lootern/issues/40) |
| Games similar to Stardew Valley | Yes; AppID 413150 is present and tags/genres are available | [Similarity rules #40](https://github.com/farisabujolban/lootern/issues/40) |
| Best-rated free-to-play shooter | Partially; price, reviews, free-to-play genre and Shooter tag are available | [Free-to-play and ranking rules #40](https://github.com/farisabujolban/lootern/issues/40) |
| Pricing and review trends for Hades and Hollow Knight | No; Hades is absent, Hollow Knight (367520) is present, and neither primary source supplies price/review history | [Catalog selection #35](https://github.com/farisabujolban/lootern/issues/35), [historical-data scope #39](https://github.com/farisabujolban/lootern/issues/39) |
| Developers with most DLC relative to base games | No DLC relationship data; deferred from the active examples | [DLC deferral #38](https://github.com/farisabujolban/lootern/issues/38) · [ADR 003](decisions/003-defer-dlc.md) |

## Design follow-up

The findings above remain reference evidence. Track resolution in the linked
issues rather than maintaining a second checklist here. The full decision
index is in [Project Design](design/README.md#decision-tracking).
Relational mappings, including junction tables and platforms, are tracked in
[#23](https://github.com/farisabujolban/lootern/issues/23) and
[#27](https://github.com/farisabujolban/lootern/issues/27).

## Reproduce the inspection

Download the two primary datasets from the source links above and place
`steam.csv` and `Valve_Player_Data.csv` in `data/raw/`. These local input
files are excluded from Git. Run from the repository root:

```sh
uv run --locked python scripts/inspect_datasets.py data/raw/steam.csv data/raw/Valve_Player_Data.csv > docs/dataset-profile.json
```

`dataset-profile.json` records exact column names, counts, join coverage,
unmatched AppIDs, and input SHA-256 hashes. The local inputs inspected here
are already in `data/raw/`. This inspection does not modify source data.
