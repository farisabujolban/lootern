# Catalog source decision — issue #35

**Status:** Proposed — awaiting team approval. The decision record is
[ADR 002](decisions/002-catalog-source.md); this document retains the detailed
research and reproduction instructions.

**Recommendation for review:** use [FronkonGames' structured `games.json`](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset)
(Kaggle version 52) as Lootern's primary catalog. Keep
[Artemiloff's March 2025 cleaned CSV](https://www.kaggle.com/datasets/artermiloff/steam-games-dataset)
(version 2) as the simpler fallback. Both are usable with caveats.

**Reviewer decision:** agree on the primary source and fallback, accepting the
documented gaps and query-specific handling below. Agreement resolves the
catalog choice in #35; historical observations, DLC links, and schema/query
rules remain their own decisions. No database has been loaded.

## Why this choice

The [proposal](proposal.md) calls for search, comparisons, shared-tag/genre
recommendations, and player statistics. Both candidates support these core
catalog functions and contain Hades, Hollow Knight, and Stardew Valley.
Fronkon offers broader usable coverage and preserves lists/dictionaries for
relational mapping. March has better completeness percentages and requires
less handling before the October 23 midterm.

| Full-file measurement | Fronkon JSON | March cleaned CSV |
| --- | ---: | ---: |
| Records / unique AppIDs | 143,395 / 143,395 | 89,618 / 89,618 |
| Records with tags | 83,380 (58.15%) | 72,746 (81.17%) |
| Records with nonzero positive+negative counts | 82,983 (57.87%) | 72,563 (80.97%) |
| Monthly-player AppIDs matched | 91/98 | 87/98 |
| Monthly rows matched | 5,094/5,271 | 4,738/5,271 |
| Post-2020 Strategy games with >90% positive count ratio | 3,574 | 2,856 |

The Strategy measurement uses exact genre membership, release date after
December 31, 2020, and a nonzero positive+negative denominator. It is a query
coverage check, not a minimum-review ranking policy. Snapshot prices and review
counts are not current observations or historical series.

## Selection criteria

Require usable AppIDs, reproducible access/provenance, and enough metadata
across the source plan to implement the core functions. Compare query-specific
coverage, missingness patterns, field meaning, player joins, and midterm effort.
Prefer explicit currency, observation dates, and actual DLC relationships.
Equivalent example titles and verified supplements are acceptable.

Missing tags limit tag-based recommendations; missing review measurements limit
ratings; missing publishers limit publisher joins. Retain incomplete games for
other uses. Neither nonzero review counts nor complete metadata on every game
is an import requirement. The former all-fields benchmark has been removed
from the decision summary because it overemphasized one analytical subset.

## Limitations reviewers should accept

- Fronkon has 60,015 records without tags and 60,412 zero review-count pairs.
  These gaps concentrate in newer releases and playtest-named records. Zero
  counts may indicate unavailable SteamSpy measurements, not no Steam reviews.
- JSON avoids the current Fronkon CSV's malformed header and flattened company
  lists. Application type is absent; a name containing `playtest` is only a
  screening signal, not proof of type. Released-game filters are query-specific.
- Currency, price semantics, and per-record observation freshness remain
  unresolved. Do not invent currency or dates. Fronkon's playtime units and
  windows, plus its zero/owner-placeholder behavior, are verified in the
  [metrics design](https://github.com/farisabujolban/lootern/blob/3569c69b6ca675b0cac8e343d34055d58cf560c5/docs/design/metrics.md)
  proposed in [PR #47](https://github.com/farisabujolban/lootern/pull/47).
  Individual zeros remain ambiguous; analytical NULL handling awaits approval
  under #37.
- Neither source supplies verified historical price/review observations (#39)
  or base-game/DLC AppID edges (#38). Monthly-player metrics (#37), unmatched
  AppIDs (#36), and ranking definitions (#40) remain separate work.

## Other sources considered

| Source | Why it is not the preferred primary catalog |
| --- | --- |
| Nik Davis 2019 catalog | Smaller; lacks Hades and post-2020 releases. Existing full inspection remains in [dataset mapping](dataset-mapping.md). |
| [Leinstay October 6 release](https://github.com/leinstay/steamdb/releases/tag/2026-10-06) | Explicit USD prices, but separate positive/negative counts are absent, Steam tags cover only 68,023 of 187,815 Steam records, and cross-source company names need reconciliation. Full records inspected; 82/98 player AppIDs matched. |
| [VintageDon 2025 CSV release](https://zenodo.org/records/17266923) | Explicit currency and DLC application rows, but this export lacks tags, catalog-wide count pairs, and base-game edges. All 239,664 application-export rows inspected; individual review samples do not reconstruct complete review histories. Full database not restored. |
| [Crawlora published exports](https://github.com/Crawlora-org/steam-catalog-data) | Repository offers aggregates and a 200-record sample; its popularity-selected universe is less suitable for hidden-gem discovery. Documentation reviewed; bulk data not tested. |

The recommendation is among these reviewed candidates, not an exhaustive claim
about every Steam source. Detailed quality evidence, distributions, and
sensitivity checks are in the [validation appendix](catalog-validation/README.md).

## Reproduce the leading-candidate validation

Run from the repository root. Downloads total about 1.43 GB. Preserve existing
files; the guards below skip them rather than overwriting raw inputs.

```sh
mkdir -p data/raw
test -e data/raw/fronkon_games_2026.json || curl --fail --location --output data/raw/fronkon_games_2026.json 'https://www.kaggle.com/api/v1/datasets/download/fronkongames/steam-games-dataset/games.json?datasetVersionNumber=52'
test -e data/raw/games_march2025_cleaned.csv || curl --fail --location --output data/raw/games_march2025_cleaned.csv 'https://www.kaggle.com/api/v1/datasets/download/artermiloff/steam-games-dataset/games_march2025_cleaned.csv?datasetVersionNumber=2'
test -e data/raw/Valve_Player_Data.csv || curl --fail --location --output data/raw/Valve_Player_Data.csv 'https://www.kaggle.com/api/v1/datasets/download/jackogozaly/steam-player-data/Valve_Player_Data.csv?datasetVersionNumber=1'
uv run --no-project --python 3.12 --with numpy==2.5.3 --with matplotlib==3.11.2 python scripts/validate_catalogs.py data/raw docs/catalog-validation --as-of 2026-10-07
```

The single command creates `validation-profile.json` and
`validation-distributions.png` in the output directory. The JSON is a compact
generated evidence file; reviewers can read the appendix rather than manually
review every field. The script changes no raw inputs or database. NumPy and
Matplotlib run in a temporary diagnostic environment; application dependencies
and the project lockfile are unaffected.

Match these SHA-256 values before comparing regenerated results:

| Input | SHA-256 |
| --- | --- |
| Fronkon JSON | `4d759e57661a948bd1e302659bfd38443a736e5aa7e05e4587033ce53049b4ad` |
| March CSV | `04d8df2778aaa8f8b575934b7072d55224d37a2ded23e8261583f0fcf668dfab` |
| Monthly players | `5b2e8381011d002411b361961fd1d43551ed4f0a4fa8fcf16e3f9318ce55c915` |

Source versions, URL prefixes, and input hashes were checked October 7, 2026.
Fronkon version metadata dates its distribution update to October 2; March is
the author's March 2025 snapshot. Neither is a verified per-row observation
timestamp. A failed or interrupted download should be removed only after
confirming it is that incomplete download; do not replace another raw input.
