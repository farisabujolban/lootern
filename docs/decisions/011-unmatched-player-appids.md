# ADR 011: Exclude unmatched monthly player-data AppIDs

**Status:** Accepted  
**Date:** 2026-10-16  
**Related issues:** #35, #36, #24, #29, #30, #31, #32

This decision was originally numbered 004. It is renumbered 011 to avoid
confusion with the Psycopg decision. Table references now use the implemented
application schema; the exclusion policy is unchanged.

## Context

Lootern uses `games_march2025_cleaned.csv` (Kaggle version 2) as its selected game catalog and `Valve_Player_Data.csv` for monthly player observations. 
The Issue #35 validation report measured 5,271 monthly observations across 98 distinct AppIDs. 
Matching by AppID against the March 2025 catalog found 87 matched AppIDs (4,738 observations) and 11 unmatched AppIDs (533 observations). 
The older 2019-catalog numbers in Issue #36 (60 matched AppIDs and 623 excluded observations) are superseded.

The unmatched AppIDs identified in the report are `10`, `480`, `550`, `8930`, `1100600`, `1225330`, `1259970`, `1281930`, `1293830`, `1329410`, and `1644960`.

## Decision

Adopt **Option A — exclude unmatched observations from the PostgreSQL import**.

- Match player observations to catalog games **only by `appid`**, not by game title.
- Load into `monthly_player_stats` only observations whose `appid` exists in the selected March 2025 `game` catalog.
- Do **not** insert placeholder `game` rows, fabricate missing metadata, or reassign observations to a different AppID.
- Exclude the 533 unmatched observations from PostgreSQL; **retain the unmodified source CSV** as the audit/reprocessing record. A staging table is not required under this policy.
- Preserve the `monthly_player_stats.appid` → `game.appid` foreign-key relationship implemented by the application migrations.
- Revisit this decision only if a verified catalog update or additional approved source provides the missing game identities.

## Expected coverage (source-validation baseline)

| Measure | Expected value |
| --- | ---: |
| Catalog games | 89,618 |
| Monthly observations in source | 5,271 |
| Distinct player-data AppIDs | 98 |
| Matching AppIDs | 87 |
| Unmatched AppIDs | 11 |
| Eligible monthly observations | 4,738 |
| Excluded monthly observations | 533 |
| Eligible monthly observation share | 89.89% |

These are **expected source measurements**, not actual loaded database counts.

## Loader validation contract

1. Read the selected catalog and the original monthly CSV; parse and join on AppID using consistent numeric identifiers.
2. Calculate and log source observation count, distinct AppID count, matching/unmatched AppIDs, eligible/excluded observation counts, and the unmatched AppID list.
3. Require `eligible + excluded = source observations`; do not silently drop or remap rows.
4. Compare the counts and unmatched AppIDs against the baseline above. If they differ, stop for investigation or explicitly document and approve a changed input/version before importing.
5. Import eligible rows only after validating the intended `(appid, month)` key (including monthly date normalization and duplicate handling) and all relevant field constraints. 
   The Issue #35 report did not establish this uniqueness condition.
6. After loading, record actual inserted counts and any separate data-quality exclusions. Do not claim that 4,738 rows were inserted until a fresh import verifies it.
7. Keep the original CSV available for audit and future reprocessing. Report excluded observations in the midterm report rather than treating them as missing silently.

## Consequences

**Benefits:** Maintains referential integrity, avoids invented game records, minimizes implementation scope, and keeps a reproducible audit trail in the original CSV.

**Trade-off:** The 533 unmatched observations will not be queryable in PostgreSQL; they remain available only from the original CSV. Monthly analyses cover only games represented in the selected catalog.

## Evidence

- `Steam Issue 35-1(2).pdf`, §4, *Compatibility with monthly player data* (measured join counts and unmatched AppIDs).
- `Steam Issue 35-1(2).pdf`, §9.3, *Team decision: unmatched monthly player records* (Option A versus Option B).
- Issue #36: *Decide how to handle unmatched player-data AppIDs*.
