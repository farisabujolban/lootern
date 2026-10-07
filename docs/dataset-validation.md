# Catalog validation for the Lootern source decision

**Assessment: both leading catalogs are usable with caveats for catalog search,
comparisons, and recommendations. Neither is ready to support the complete
proposal without supplemental historical and DLC relationship data.**

FronkonGames JSON remains the preferred primary source for broader discovery
and monthly-player coverage; the March 2025 cleaned CSV is the easier midterm
fallback. The larger source's extra coverage comes with substantially more
missing metadata. This validation does not recommend deleting incomplete games.
The earlier all-fields readiness count is a diagnostic subset, not an import
requirement or a universal quality score.

## Identity, intended use, and scope

Validated October 7, 2026, using the validate-dataset skill. Every record of
both files was scanned; no sampling or source modification occurred. A record
represents a catalog application identified by Steam AppID, rather than a
monthly measurement or individual review.

| Input | Shape | Source and provenance |
| --- | --- | --- |
| `fronkon_games_2026.json` | 143,395 records; 42 exported attributes plus AppID key | [Martin Bustos / FronkonGames](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset), Steam and SteamSpy collection; Kaggle version 52 metadata reports an October 2 update; retrieved October 7; source lists MIT |
| `games_march2025_cleaned.csv` | 89,618 records; 47 columns | [Artemiy Ermilov and collaborators](https://www.kaggle.com/datasets/artermiloff/steam-games-dataset), Steam/SteamSpy and storefront collection; author describes March 2025 cleaned snapshot; retrieved October 7; source lists MIT |

The exact input hashes and field-level results are in
[validation-profile.json](catalog-validation/validation-profile.json). Collection timestamps for
individual observations, price currency, and consistent refresh frequency are
unresolved. File retrieval, release packaging, and game release dates do not
prove observation freshness. The March source documents removing duplicates
and playtests; Fronkon's description says published games, but the inspected
file contains 8,144 playtest-named records and one future recorded release.
Application type is not exported in either candidate, so name-based playtest
identification is a heuristic.

## 1. Context and relevance — partial

Both sources contain Hades, Hollow Knight, Stardew Valley, post-2020 Strategy
games, developers/publishers, genres/tags, and aggregate count pairs. Existing
full-file AppID joins cover 91/98 monthly-player games for Fronkon and 87/98
for March. AppIDs establish joins, not historical publisher ownership.

Confirmed coverage limitations include absent tags/review measurements and
uneven missingness by release period. These can bias which games a tag-based
recommendation or review ranking can include; the checks do not establish that
the population is unbiased or representative of all Steam games. Unmeasured
survivorship and collection-selection effects remain plausible concerns, not
proven findings. Neither catalog supplies a price/review observation series
or actual base-game/DLC AppID links.

## 2. Missingness and duplicates — completed, full data

Percentages below use all records in the respective input as denominator.
Empty parsed collections are counted separately from blank/null cells; a
string containing `[]` is not a nonmissing developer relationship.

| Finding | Fronkon JSON (n=143,395) | March CSV (n=89,618) |
| --- | ---: | ---: |
| Empty tags | 60,015 (41.85%) | 16,872 (18.83%) |
| Empty developer list | 8,453 (5.89%) | 221 (0.25%) |
| Empty publisher list | 8,852 (6.17%) | 547 (0.61%) |
| Empty genre list | 8,435 (5.88%) | 212 (0.24%) |
| Positive+negative equals zero; meaning unresolved | 60,412 (42.13%) | 17,055 (19.03%) |
| Exact duplicate rows, including AppID, beyond first | 0 | 0 |
| Duplicate AppID rows beyond first | 0 | 0 |
| Repeated-title rows beyond first, not assumed duplicates | 1,457 | 719 |

Fronkon contains one blank title. Both contain some nonempty company lists
with blank members: Fronkon has three affected developer lists and nine
publisher lists; March has six affected publisher lists. Normalize blank
members without inventing names. Repeated titles make title-based joins unsafe
but do not justify merging different AppIDs.

Missingness is strongly concentrated by subgroup:

- Among Fronkon's 103,798 post-2020 records, 56.04% lack tags and 56.43% have
  zero count totals; older records have 4.66% and 4.64%, respectively.
- Among March's 52,042 post-2020 records, 29.30% lack tags and 29.67% have
  zero count totals; older records have 4.32% and 4.30%.
- All 8,144 Fronkon playtest-named records lack tags and have zero count pairs.
  Other Fronkon records still have 38.35% missing tags and 38.65% zero totals.

This shows where missingness occurs, not why it occurs. Do not automatically
interpret zeros as no reviews. In March, 83,401 rows (93.06%) have
`num_reviews_total != positive + negative`; Overwatch 2 has a nonzero separate
total despite both count fields being zero. Treat the measurement families
separately, and mark undefined count-pair percentages as unknown.

The profile reports blank/null counts, empty collections, observed types,
absent fields, and potential sentinel strings for every column. Optional
Metacritic links, written review blurbs, and score ranks are largely blank;
these are not the aggregate counts required for the proposed rating queries.
Zeros and `0 - 0` owner intervals are reported without blanket reclassification
as missing. Zero owner intervals occur in 40,401 Fronkon and 8,418 March records.

## 3. Structure and semantic types — completed for relevant fields

Each input has one consistent record schema. The March CSV has no duplicate
headers or inconsistent row widths. AppIDs parse as positive integers, with
zero key duplicates. Identifiers were used as keys, not statistical quantities.
All release dates, relevant numeric fields, owner intervals, and platform
booleans parse successfully. Count/playtime/age fields are integral; no
negative price, review count, playtime, or peak-CCU value was detected.

CSV values remain strings in the raw source. Collection parsing and numeric/date
conversions occurred only in the analysis copy. Tags may be a dictionary or an
empty list, so `[]` must be handled deliberately. Inspected nonempty tag
weights were numeric and nonnegative. Developer/publisher/genre values are
recoverable lists. All exported columns and raw observed types are recorded;
the HTML/descriptive content of optional free-text columns was not semantically
validated.

The separately inspected current Fronkon CSV has a merged `DiscountDLC count`
header and ambiguous flattened company lists. This is a confirmed reason to
prefer the structured JSON representation, independent of row completeness.

## 4. Outliers and domain flags — completed; interpretation partial

March has one age value of -1 for Ys X: Nordics (AppID 2731870). It cannot be
used as a literal age threshold; whether it is an undocumented sentinel needs
source clarification. Preserve the original and map to an unknown status only
under a documented cleaning rule. The maximum age is 21 in both files; no
arbitrary 18-year cutoff was imposed.

Fronkon has one future release date: Roten (4418940), December 1, 2026. Keep
upcoming games separate from released-game queries rather than declaring a
future date intrinsically corrupt. Release date is not observation date.

Price maxima are 999.99 for Fronkon and 999.98 for March. The Leverage Game
records and an expensive VR experience appear among the extremes. These are
unresolved or plausible rare prices, not automatically invalid. Currency
cannot be confirmed from the file; values are reported in raw price units.
Zero-price shares are 20.04% and 15.80%, respectively, and do not establish
free-to-play status without another classification signal.

Review counts and peak concurrency are highly skewed. A statistical upper tail
is expected for popular games; no IQR-based removal rule was applied.

## 5. Distributions and summary statistics — completed, full data

![Full-data distributions](assets/catalog-validation-distributions.png)

Price and count histograms use log10(1+x), 40 equal-width bins over [0,4] and
[0,8], respectively; observed maxima fall inside these plotting ranges.
Rating histograms use 20 five-percentage-point bins and include only records
whose positive+negative total is greater than zero. Density normalizes differing
catalog sizes; the fourth panel shows zero-total percentages over all rows.
Neither histogram suggests a change over time: these are separate snapshots
with unverified currency and mixed observation freshness.

| Measure | Fronkon JSON | March CSV |
| --- | ---: | ---: |
| Review-total mean / median | 1,038.46 / 3 | 1,479.70 / 13 |
| Review-total mode | 0 | 0 |
| Review-total 99th percentile / maximum | 12,829.54 / 8,815,087 | 19,452.30 / 8,615,921 |
| Positive-share observations (nonzero total) | 82,983 | 72,563 |
| Positive-share mean / median | 75.82% / 81.82% | 75.40% / 81.36% |
| Positive-share mode | 100% | 100% |
| Raw price mean / median / mode | 5.00 / 2.79 / 0 | 7.31 / 4.99 / 0 |

These are per-game unweighted summaries. A 100% share from one review is not
equal evidence to 100% from thousands; ranking definitions remain #40. The
profile includes n, mean, median, modes/tie counts, min/max, quantiles, and
standard deviation for relevant numeric fields, plus genre and release-year
frequencies. Empty/constant cases have explicit handling; categorical labels
and identifiers were not averaged.

A sensitivity copy excludes values strictly above each full-data 99th
percentile, solely to measure the tail's effect. Removing 1,434 Fronkon
review-total observations changes the mean from 1,038.46 to 189.68; removing
897 March observations changes 1,479.70 to 330.08. The medians stay 3 and 13.
For price, excluding 1,330 and 893 upper-tail observations changes raw means
from 5.00 to 4.22 and 7.31 to 6.49. The source and primary statistics retain
all observations. No trimmed dataset was produced.

## Decision and next actions

1. **Keep Fronkon JSON as the preferred broader catalog, with caveats.** It
   preserves structured lists and increases usable tag/rating coverage in
   absolute terms and player joins. March offers substantially better
   completeness percentages and less midterm handling effort. Neither is an
   unconditional winner for every feature.
2. **Relax the selection rule.** Require usable identifiers, sufficient
   project-relevant metadata somewhere in the source plan, reproducible access,
   and truthful handling of gaps. Evaluate tags, review ratios, and publisher
   joins per query. Retain games missing optional fields; example titles are
   preferences and supplements may provide missing functionality.
3. **Resolve questions that affect interpretation:** currency/price semantics,
   zero review/playtime/owner values, actual record freshness, and age -1.
   These matter more than harmless blank optional URL fields.
4. **Keep #38/#39 separate.** Actual DLC edges and historical observations need
   verified supplements or agreed example changes. No validation check created
   those missing data.
5. **Implement explicit eligibility and missingness reporting.** Preserve raw
   inputs, join by AppID, and record each later normalization rule. A minimum
   review threshold may be appropriate for a particular ranking, but should
   not remove low-review hidden gems from the catalog.

## Reproduce and limitations

`scripts/validate_catalogs.py` scans the two recorded inputs and writes a
JSON profile plus chart. It uses Python 3.12, NumPy 2.5.3, and Matplotlib 3.11.2;
these are diagnostic dependencies, not application dependency decisions. Run
in a disposable environment with the pinned libraries, for example:

```sh
uv run --with numpy==2.5.3 --with matplotlib==3.11.2 python scripts/validate_catalogs.py data/raw docs/catalog-validation
```

Expected filenames are `fronkon_games_2026.json` and
`games_march2025_cleaned.csv`. Cutoff dates are frozen to October 7, 2026.
Full-data statistics and source hashes make the checks reproducible; plots
were rendered and visually inspected. The earlier comparison measured joins
to the monthly file; this validation does not revalidate the monthly source
or the other alternative datasets. Local Ruff lint and format checks passed.
No database was loaded and no raw record was changed.
