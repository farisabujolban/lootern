# Catalog validation appendix

Full scans cover Fronkon JSON (143,395 records; 43 fields including AppID) and
March CSV (89,618 records; 47 columns). The
[generated profile](validation-profile.json) supplies field-level evidence;
[catalog research](../catalog-selection.md) records versions, hashes, and reproduction.

## 1. Context and relevance — partial

Both sources cover the example titles and core catalog fields. Missing tags,
review measurements, and uneven coverage by release period can bias query
eligibility. Representativeness, survivorship, and collection-selection effects
are unverified. Neither source supplies historical price/review observations
or base-game/DLC edges. AppID joins establish identity, not historical publisher ownership.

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

The profile distinguishes blank/null cells, empty collections, absent fields,
and potential sentinels. Optional links, review blurbs, and score ranks are
largely blank; aggregate review counts are separate. Zero owner intervals occur
in 40,401 Fronkon and 8,418 March records; zeros are not blanket-classified as missing.

## 3. Structure and semantic types — completed for relevant fields

Both schemas are consistent; March has no duplicate headers or inconsistent
row widths. AppIDs are unique positive integers. Release dates, relevant
numeric fields, owner intervals, and platform booleans parse successfully.
Count/playtime/age fields are integral; price, review counts, playtime, and
peak CCU are nonnegative.

Conversions occurred only in the analysis copy. Tags are dictionaries or empty
lists; nonempty weights were numeric and nonnegative. Company and genre fields
are recoverable lists. The profile records every column's observed types;
optional free-text/HTML semantics were not validated.

The separately inspected current Fronkon CSV has a merged `DiscountDLC count`
header and ambiguous flattened company lists. This is a confirmed reason to
prefer the structured JSON representation, independent of row completeness.

## 4. Outliers and domain flags — completed; interpretation partial

March has one age of -1: Ys X: Nordics (AppID 2731870). Preserve it raw;
use an unknown analytical age only under a documented rule, pending source
clarification. Both maxima are 21; no 18-year cutoff was imposed.

Fronkon has one future release date: Roten (4418940), December 1, 2026. Keep
upcoming games separate from released-game queries rather than declaring a
future date intrinsically corrupt. Release date is not observation date.

Price maxima are 999.99 and 999.98; extremes include The Leverage Game and an
expensive VR experience. These are not automatically invalid. Currency is
unverified, so summaries use raw units. Zero-price shares (20.04% and 15.80%)
do not establish free-to-play status.

Review counts and peak concurrency are highly skewed. A statistical upper tail
is expected for popular games; no IQR-based removal rule was applied.

## 5. Distributions and summary statistics — completed, full data

![Full-data distributions](validation-distributions.png)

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

Summaries are unweighted per game; one review and thousands provide different
evidence (#40). The profile includes n, mean, median, modes/tie counts, min/max,
quantiles, standard deviation, genre frequencies, and release-year frequencies,
with empty/constant handling. Identifiers and categorical labels are not averaged.

A sensitivity copy excludes values strictly above each full-data 99th
percentile, solely to measure the tail's effect. Removing 1,434 Fronkon
review-total observations changes the mean from 1,038.46 to 189.68; removing
897 March observations changes 1,479.70 to 330.08. The medians stay 3 and 13.
For price, excluding 1,330 and 893 upper-tail observations changes raw means
from 5.00 to 4.22 and 7.31 to 6.49. The source and primary statistics retain
all observations. No trimmed dataset was produced.

## Scope and reproducibility

Checks cover every record in both candidates; currency, collection dates, and
zero meanings remain partly unresolved. The script does not revalidate free
text, the monthly source itself, or other alternatives. Duplicate counts mean
rows beyond the first; exact duplicates include AppID.

Raw inputs and primary statistics retain every observation; sensitivity
trimming is diagnostic only. The frozen cutoff is October 7, 2026. Python 3.12,
NumPy 2.5.3, and Matplotlib 3.11.2 generated the evidence. The consolidated
script reproduced earlier measurements and passed repository lint/format checks.
