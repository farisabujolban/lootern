# March 2025 catalog evidence and reproduction

[ADR 002](decisions/002-catalog-source.md) selects Artemiloff's
`games_march2025_cleaned.csv`, Kaggle version 2, as the sole game catalog.
FronkonGames JSON is excluded from the import and is not a fallback.
This page records the selected input, measured coverage, and reproduction
instructions. The [catalog import design](design/catalog-import.md) owns the
planned transformations and first-import checks.

## Selected-source coverage

The October 7, 2026 full-file validation found 89,618 unique AppIDs and 47
columns, with release dates from June 30, 1997 through March 10, 2025.
Hades, Hollow Knight, and Stardew Valley are present.

| Measurement | March cleaned CSV |
| --- | ---: |
| Games with tags | 72,746 (81.17%) |
| Games with nonzero positive+negative counts | 72,563 (80.97%) |
| Monthly-player AppIDs matched | 87/98 |
| Monthly rows matched | 4,738/5,271 |
| Post-2020 Strategy games with >90% positive count ratio | 2,856 |

The Strategy measurement uses exact genre membership, release date after
December 31, 2020, and a nonzero positive+negative denominator. It measures
query coverage rather than defining a minimum-review ranking policy.
The March snapshot label and release dates are not verified per-row observation
timestamps. Snapshot prices and review counts do not establish historical trends.

## Limitations and unresolved semantics

March has 16,872 empty tag collections and 17,055 zero review-count pairs.
Missingness concentrates in newer releases. Retain incomplete records for
supported queries and distinguish unavailable measurements from measured zeros.
Developer, publisher, genre, and tag collections need parsing before creating
relational associations. Empty collections create no associations for that field.

In 83,401 rows, `num_reviews_total` differs from `positive + negative`.
Keep these as distinct source measurements if both are imported. Do not force
agreement or infer an undocumented neutral-review category.

Currency, price semantics, metric units, observation freshness, and application
classification remain unresolved. Do not transfer the older catalog's GBP
provenance or Fronkon-specific metric verification to March. Separate work
covers monthly statistics and snapshot metrics (#37), unmatched AppIDs (#36),
historical observations (#39), DLC links (#38), and ranking definitions (#40).
The [validation appendix](catalog-validation/README.md) provides detailed
quality findings, distributions, and inspection scope.

## Other sources considered

ADR 002 owns the decisive comparison and rationale. These findings apply to
the inspected exports, not every release of each source.

| Source | Finding against the discovery/query needs |
| --- | --- |
| [FronkonGames JSON](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset), version 52 | Broader usable coverage and native collections, but more incomplete records. Excluded in favor of March; no fallback or combined import. |
| Nik Davis 2019 catalog | Smaller and familiar, but lacks Hades and post-2020 releases. Full inspection remains in [dataset inspection](dataset-inspection.md). |
| [Leinstay October 6 release](https://github.com/leinstay/steamdb/releases/tag/2026-10-06) | Explicit USD prices, but no separate positive/negative counts; tags cover 68,023 of 187,815 records, and company names need reconciliation. Full records inspected; 82/98 player AppIDs matched. |
| [VintageDon 2025 CSV release](https://zenodo.org/records/17266923) | Explicit currency and DLC application rows, but no tags, catalog-wide count pairs, or base-game edges. All 239,664 application-export rows inspected; full database not restored. |
| [Crawlora exports](https://github.com/Crawlora-org/steam-catalog-data) | Aggregates and a 200-record sample; popularity-selected coverage limits hidden-gem discovery. Bulk data untested. |

The earlier [two-source report and plot](https://github.com/farisabujolban/lootern/tree/207c7c8e67b67e40a7abab5fc31fbf07e500f21f/docs/catalog-validation)
and [comparison validator](https://github.com/farisabujolban/lootern/blob/207c7c8e67b67e40a7abab5fc31fbf07e500f21f/scripts/validate_catalogs.py)
remain available through Git history. Current validation requires only March
and the separate monthly-player input.

## Reproduce the selected-source validation

Run from the repository root. The inputs total about 469 MB. Preserve existing
files; these guards skip them rather than overwriting raw inputs.

```sh
mkdir -p data/raw
test -e data/raw/games_march2025_cleaned.csv || curl --fail --location --output data/raw/games_march2025_cleaned.csv 'https://www.kaggle.com/api/v1/datasets/download/artermiloff/steam-games-dataset/games_march2025_cleaned.csv?datasetVersionNumber=2'
test -e data/raw/Valve_Player_Data.csv || curl --fail --location --output data/raw/Valve_Player_Data.csv 'https://www.kaggle.com/api/v1/datasets/download/jackogozaly/steam-player-data/Valve_Player_Data.csv?datasetVersionNumber=1'
uv run --no-project --python 3.12 --with numpy==2.5.3 --with matplotlib==3.11.2 python scripts/validate_catalogs.py data/raw docs/catalog-validation --as-of 2026-10-07
```

The validator writes `validation-profile.json` and `validation-distributions.png`.
It does not load PostgreSQL, modify raw inputs, or change the project lockfile.
The cutoff preserves the original release-date checks; it is not a claim about
when every source value was observed.

Match these SHA-256 values before comparing regenerated results:

| Input | SHA-256 |
| --- | --- |
| March CSV, Kaggle version 2 | `04d8df2778aaa8f8b575934b7072d55224d37a2ded23e8261583f0fcf668dfab` |
| Monthly players, Kaggle version 1 | `5b2e8381011d002411b361961fd1d43551ed4f0a4fa8fcf16e3f9318ce55c915` |

Source versions, URL prefixes, and input hashes were checked October 7, 2026.
If a download fails, confirm that its file is that incomplete download before
removing it; do not replace another raw input.
