# Catalog selection research — issue #35

Inspected October 7, 2026. **The source recommendation below is superseded**
by the [broader proposal-based comparison](dataset-selection-criteria.md),
which recommends FronkonGames structured JSON as primary and this file as
fallback. The measurements below remain valid research evidence. No schema, seed data, or database was changed.

## Original recommendation (superseded)

Use `games_march2025_cleaned.csv` from the proposal's optional
[Steam Games Dataset 2025](https://www.kaggle.com/datasets/artermiloff/steam-games-dataset)
as the primary game catalog. Keep `Valve_Player_Data.csv` as the separate
monthly player source. Retain the original 2019 catalog as reference rather
than merging its prices or review counts into the newer snapshot.

The newer file supports the original post-2020 strategy example and includes
Hades, Hollow Knight, and Stardew Valley. Its extra loading cost is manageable
with streamed CSV reads and a projection onto required fields; long descriptions,
screenshots, movies, packages, and support details need not enter the database.

## Full-file verification

Every row in both catalogs was inspected. Exact columns, input hashes, missing
values, sample records, and joins are in [catalog-profile.json](catalog-profile.json).

| Measurement | 2019 catalog | March 2025 cleaned catalog |
| --- | ---: | ---: |
| Rows / unique AppIDs | 27,075 / 27,075 | 89,618 / 89,618 |
| Columns | 18 | 47 |
| CSV size | 5,815,053 bytes | 468,641,107 bytes |
| Latest release date | 2019-05-01 | 2025-03-10 |
| Releases after 2020 | 0 | 52,042 |
| Post-2020 Strategy genre games with >90% positive count ratio | 0 | 2,856 |
| Hades (1145360) | Absent | Present |
| Hollow Knight (367520), Stardew Valley (413150) | Present | Present |
| Matched monthly-player AppIDs, out of 98 | 60 | 87 |
| Matched monthly-player rows, out of 5,271 | 4,648 | 4,738 |

Release dates are game attributes, not snapshot observation dates. The query
measurement uses release date > `2020-12-31`, exact `Strategy` genre membership,
and `positive / (positive + negative) > 0.90` with a nonzero denominator. It
does not apply a minimum review threshold; ranking policy remains #40.

The local streamed inspection took about 10 seconds for the newer file,
including parsing collections and computing its SHA-256. This is an
inspection measurement, not a PostgreSQL ingestion benchmark.

## Required mappings and limitations

| Project field | New catalog field / treatment |
| --- | --- |
| Game ID, title, release date, age, price | `appid`, `name`, `release_date`, `required_age`, `price`; validate dates and use decimal prices |
| Platforms | Boolean `windows`, `mac`, `linux` fields |
| Developers, publishers, genres | Python-literal lists in `developers`, `publishers`, `genres`; parse safely and normalize junction records |
| Tags | Python-literal name/weight dictionary; 16,872 rows use `[]` for unavailable tags, which must normalize to an empty collection |
| Aggregate positive / negative reviews | `positive`, `negative`; keep their provenance and derive their own total and ratio |
| Snapshot metrics | `estimated_owners`, lifetime/recent average and median playtime, `peak_ccu`; separate from monthly player statistics (#37) |

There are 221 empty developer lists, 547 empty publisher lists, and 212 empty
genre lists. Omit unavailable links rather than inventing names. All AppIDs and
release dates parsed successfully, with no duplicate AppIDs.

In 17,055 rows, `positive + negative` is zero. This can indicate unavailable
counts: Overwatch 2 (2357570), for example, has zero in both count fields but
333,200 in `num_reviews_total`. Do not label all such rows as having no reviews.

In 83,401 rows, `num_reviews_total` differs from `positive + negative`.
Treat these as distinct measurement families. Do not combine a count from one
family with another family's denominator, or invent positive/negative counts
from the rounded `pct_pos_total`. Choosing the canonical review measurement
belongs in the schema/query decisions. The verified 2,856-match example above
consistently uses the count pair, without resolving that broader choice.

The newer catalog still lacks dated price/review observations (#39).
`pct_pos_recent` is a recent summary, not a historical series. `dlc_count`
does not provide DLC AppIDs or base-game relationship edges (#38).

Eleven monthly-player AppIDs remain unmatched: 10, 480, 550, 8930, 1100600,
1225330, 1259970, 1281930, 1293830, 1329410, 1644960. Preserve the 533 unmatched
monthly rows for #36. A later catalog also does not establish historical
publisher ownership for 2012–2021 player observations.

## Provenance and currency

The dataset author describes the cleaned file as a March 2025 snapshot with
duplicate/playtest versions removed, collected through Steam store scraping
and the linked Steam/SteamSpy scraper. Kaggle file metadata records creation
on March 13, 2025. Neither statement supplies per-row observation timestamps.
Record the author's snapshot month, retrieval date (October 7, 2026), source
URL, filename, and SHA-256 separately. Do not present it as current 2026 data.

Verified file SHA-256:
`04d8df2778aaa8f8b575934b7072d55224d37a2ded23e8261583f0fcf668dfab`.

The CSV has no currency column. The upstream scraper
[documents USD as its configurable default](https://github.com/FronkonGames/Steam-Games-Scraper#%EF%B8%8F-parameters),
which suggests USD but does not prove the setting used for this particular
export. **Currency remains unverified for the new file.** Record that status
explicitly and confirm it before labeling amounts or making currency-specific
claims. The old catalog's GBP metadata does not transfer to the new source.
The current upstream scraper also uses a final/sale-price field and can emit
zero when price information is unavailable; this is contextual evidence, not
a verified reconstruction of the March 2025 export. Preserve zero prices
without automatically asserting that every such game is free to play.

## Compatible demonstrations

- Keep the original post-2020 Strategy query. Verified examples include
  Balatro (2379780, 2024-02-20), Dyson Sphere Program (1366540, 2021-01-20),
  and Baldur's Gate 3 (1086940, 2023-08-03). The recorded genre determines
  inclusion; genre and tag are separate dimensions.
- Keep Stardew Valley as the similarity anchor (413150).
- Keep Hades (1145360) and Hollow Knight (367520) as comparison titles.
  Hades's recorded release date is 2020-09-17, so it is not a match for the
  post-2020 query. Catalog selection supplies their snapshot records;
  history-versus-snapshot comparison scope remains #39.
- If the group retains the older catalog, change the strategy cutoff to a
  verified pre-2019 range and replace Hades with a title present there.
  This is the fallback, not the recommended source.

## Reproduce

Download the named March 2025 cleaned CSV from Kaggle into ignored `data/raw/`.
Keep all raw inputs unchanged. Run:

```sh
uv run --locked python scripts/profile_catalog.py data/raw/steam.csv data/raw/games_march2025_cleaned.csv data/raw/Valve_Player_Data.csv > docs/catalog-profile.json
```

The inspection uses only the Python standard library and loads no database.
Adopting the source requires recording the group's choice in `docs/design.md`
and the midterm report. Issue #35 stays open until that choice is agreed.
