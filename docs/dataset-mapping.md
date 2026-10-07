# Dataset Inspection and ER Mapping

Inspected October 6, 2026. This is research for the group's design discussion;
the mappings below are recommendations, not an approved schema.


An October 7 follow-up fully inspected the March 2025 cleaned catalog.
A broader comparison subsequently inspected FronkonGames' structured JSON,
Leinstay's release, and VintageDon's applications export. The current
recommendation is FronkonGames JSON, with the March CSV as fallback; see
[selection criteria](dataset-selection-criteria.md) and
[comparison profile](catalog-comparison-profile.json).
See [catalog selection research](catalog-selection.md) and
[catalog-profile.json](catalog-profile.json). The original primary-source
measurements and field mappings below describe the 2019 catalog unless noted.

## What was inspected

Downloaded the two primary public Kaggle archives and profiled every row of
`steam.csv` and `Valve_Player_Data.csv`. Inspected all CSV headers in the
Steam Store Games archive. No database was created or populated.

| Source | Actual coverage | Inspection status |
| --- | --- | --- |
| [Steam Store Games](https://www.kaggle.com/datasets/nikdavis/steam-store-games) | 27,075 rows, 18 columns, unique AppIDs; release dates June 30, 1997-May 1, 2019 | Full main CSV profiled; supplemental CSV headers checked |
| [Steam Player Data](https://www.kaggle.com/datasets/jackogozaly/steam-player-data) | 5,271 monthly rows for 98 distinct AppIDs, July 2012-September 2021 | Full CSV profiled |
| [Steam Games Dataset 2025](https://www.kaggle.com/datasets/artermiloff/steam-games-dataset) | March 2025 cleaned CSV: 89,618 rows, 47 columns, unique AppIDs; releases through March 10, 2025 | Every row inspected October 7; see [follow-up](catalog-selection.md). Other files remain metadata-only |

The newer cleaned catalog resolves the observed age and Hades-coverage gaps.
The broader source comparison now recommends FronkonGames JSON as primary
and this cleaned CSV as fallback, pending group agreement. It has
additional normalization requirements and does not supply price/review history
or DLC relationship edges. Its mappings and currency uncertainty are recorded
in the follow-up; do not apply the older catalog's GBP provenance to it.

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
| Playtime and owner estimates | `average_playtime`, `median_playtime`, `owners` | Catalog snapshot measurements; owner values are ranges, not exact counts; verify playtime units before labeling |
| Monthly PlayerStats | `URL`, `Date`, `Avg_players`, `Peak_Players` in Valve_Player_Data.csv | Extract AppID from URL; use Date as month; store average concurrent players separately from playtime, plus peak concurrent players |
| DLC / HasDLC | No DLC IDs or base-game links in inspected primary files | Needs another source or explicitly labeled synthetic data |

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
| Developers with most DLC relative to base games | No DLC relationship data | [DLC data and scope #38](https://github.com/farisabujolban/lootern/issues/38) |

## Design follow-up

The findings above remain reference evidence. Track resolution in the linked
issues rather than maintaining a second checklist here. The full decision
index is in [Project Design](design.md#decision-tracking).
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
