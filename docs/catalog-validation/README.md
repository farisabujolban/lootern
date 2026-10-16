# March 2025 catalog validation

The October 7, 2026 full scan covers Artemiloff's selected
`games_march2025_cleaned.csv`, Kaggle version 2: 89,618 records and 47 columns.
The [generated profile](validation-profile.json) supplies field-level evidence;
[ADR 002](../decisions/002-catalog-source.md) owns source selection, while
[the import design](../design/catalog-import.md) owns planned transformations.
The reproduction section below records source versions and hashes.
Fronkon JSON is not an input to the current validator. The earlier
[two-source evidence](https://github.com/farisabujolban/lootern/tree/207c7c8e67b67e40a7abab5fc31fbf07e500f21f/docs/catalog-validation)
remains in Git history for the alternatives comparison in ADR 002.

## Context and query coverage

March contains Hades, Hollow Knight, and Stardew Valley. The exact post-2020
Strategy count-pair query yields 2,856 candidates. It uses exact genre
membership, a release date after December 31, 2020, a nonzero positive+negative
denominator, and a positive share above 90%. This is query coverage, not a
minimum-review ranking policy. Tags are present for 72,746 games, and 72,563
have nonzero count-pair totals. AppID joins match 87/98
monthly-player games and 4,738/5,271 observations; 11 AppIDs and 533 rows
remain unmatched. These measurements are source coverage, not database load results.

Missing tags, review measurements, and uneven coverage by release period can
bias query eligibility. Representativeness, survivorship, and collection-selection
effects are unverified. March supplies neither historical price/review observations
nor base-game/DLC edges. AppID joins do not establish historical company ownership.

## Missingness and duplicates

Percentages use all 89,618 records as denominator. Empty parsed collections
are counted separately from blank/null cells; a literal `[]` supplies no relationship.

| Finding | March CSV |
| --- | ---: |
| Empty tags | 16,872 (18.83%) |
| Empty developer list | 221 (0.25%) |
| Empty publisher list | 547 (0.61%) |
| Empty genre list | 212 (0.24%) |
| Positive+negative equals zero, meaning unresolved | 17,055 (19.03%) |
| Exact duplicate rows beyond first, including AppID | 0 |
| Duplicate AppID rows beyond first | 0 |
| Repeated-title rows beyond first, not assumed duplicates | 719 |

Six publisher lists contain blank members. Normalize them without inventing
names. Repeated titles make title-based joins unsafe but do not justify merging
separate AppIDs.

Among the 52,042 post-2020 records, 29.30% lack tags and 29.67% have zero count
totals; older records have 4.32% and 4.30%, respectively. This shows where
missingness occurs, not why. Zero counts do not establish that a game has no reviews.

In 83,401 rows (93.06%), `num_reviews_total != positive + negative`.
Overwatch 2 has a nonzero separate total despite both count fields being zero.
Keep the measurement families separate and mark undefined count-pair percentages
as unknown. The profile also records 8,418 zero owner intervals without
blanket-classifying zeros as missing.

Optional links, written review blurbs, and score ranks are largely blank;
these are separate from aggregate review counts. The profile distinguishes
blank/null cells, empty collections, absent fields, and potential sentinels.

## Structure and semantic types

The CSV has a consistent schema, no duplicate headers, and no inconsistent
row widths. AppIDs are unique positive integers. All release dates and checked
numeric fields, owner intervals, and platform booleans parse successfully.
Count/playtime/age fields are integral; prices, review counts, playtime, and
peak CCU are nonnegative.

CSV values remain strings in the raw file. Conversions occur only in the
analysis copy. Company and genre fields are recoverable lists. Tags are
nonempty dictionaries or empty lists; inspected weights are numeric and
nonnegative. The profile records each column's observed types. Optional
free-text/HTML content was not semantically validated.

Parsing does not verify currency, observation freshness, March-specific
playtime units/windows, or ambiguous-zero meanings. Fronkon-specific source
verification is not evidence for March. [ADR 001](../decisions/001-metrics-model.md)
records the metrics model resolved under #37; March-specific source definitions
still need verification before import.

## Outliers and domain flags

March has one required age of -1: Ys X: Nordics, AppID 2731870. Preserve it
raw and use an unknown analytical age under a documented rule. The maximum
age is 21; no arbitrary 18-year cutoff was imposed.

Release dates span June 30, 1997 through March 10, 2025. Release dates are not
observation dates. The maximum price is 999.98 in unverified currency units;
rare expensive entries are not automatically invalid. The 15.80% zero-price
share does not establish free-to-play status.

Review counts and peak concurrency are highly skewed. Popular games are
expected in the upper tail; no IQR-based removal rule was applied.

## Distributions and summary statistics

![March full-data distributions](validation-distributions.png)

Price and count histograms use log10(1+x), with 40 equal-width bins over [0,4]
and [0,8], respectively. Rating bins span five percentage points and include
only positive+negative totals greater than zero. Histogram density describes
the distribution; the fourth panel reports the zero-total percentage across
all records. These snapshot distributions do not show change over time.

| Measure | March CSV |
| --- | ---: |
| Review-total mean / median | 1,479.70 / 13 |
| Review-total mode | 0 |
| Review-total 99th percentile / maximum | 19,452.30 / 8,615,921 |
| Positive-share observations, nonzero total | 72,563 |
| Positive-share mean / median | 75.40% / 81.36% |
| Positive-share mode | 100% |
| Raw price mean / median / mode | 7.31 / 4.99 / 0 |

Summaries are unweighted per game; one review and thousands provide different
evidence (#40). The profile includes n, mean, median, modes/tie counts, min/max,
quantiles, standard deviation, and genre/release-year frequencies, with
empty/constant handling. Identifiers and categorical labels are not averaged.

A diagnostic sensitivity copy excludes values strictly above the full-data
99th percentile. Removing 897 review-total observations changes the mean
from 1,479.70 to 330.08; the median stays 13. Excluding 893 price observations
changes its raw mean from 7.31 to 6.49; the median stays 4.99. Primary statistics
retain every observation. No trimmed catalog was produced.

## Inspection scope and reproduction

Checks cover every selected-catalog record; currency, collection dates, and
zero meanings remain unresolved. The validator extracts and matches monthly
AppIDs but does not revalidate the monthly source's other fields or optional
free text. Duplicate counts mean rows beyond the first; exact duplicates include AppID.

The frozen cutoff is October 7, 2026. The selected-source run uses Python 3.12,
NumPy 2.5.3, and Matplotlib 3.11.2. Reproduce that run below
with only March and monthly-player inputs. Source checks do not establish a
successful PostgreSQL import; those checks belong in the
[catalog import design](../design/catalog-import.md#validation-and-delivery).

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
