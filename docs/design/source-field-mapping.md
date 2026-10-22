# Lootern — Source-to-table mapping contract (Issue #24)

## Sources and scope
- Game catalog: `games_march2025_cleaned.csv`, Kaggle version 2 (ADR 002); 89,618 unique Steam AppIDs in the validated source.
- Monthly player observations: `Valve_Player_Data.csv`; 5,271 source observations across 98 AppIDs.
- Use `appid` as the only join key; never match by title. Fronkon JSON and the older 2019 catalog are excluded.
- Counts are **source-validation baselines**, not PostgreSQL loaded counts.

## Destination mapping

| Source | Source field(s) | Destination | Transformation / validation |
|---|---|---|---|
| Catalog | `appid` | `game.appid` | Positive integer; unique; fail on invalid/duplicate |
| Catalog | `name` | `game.name` | Required nonblank text |
| Catalog | `release_date` | `game.release_date` | Parse valid dates to ISO `YYYY-MM-DD`; nullable in implemented DDL; record missing/invalid counts |
| Catalog | `price` | `game.price` | Nonnegative decimal, precision 10 scale 2; currency unverified, do not label USD without evidence |
| Catalog | `required_age` | `game.required_age` | Nonnegative integer; source sentinel `-1` maps to NULL, with count logged |
| Catalog | `windows`, `mac`, `linux` | same columns in `game` | Parse explicit boolean values; blank becomes NULL, not false |
| Catalog | `dlc_count` | `game.dlc_count` | Nonnegative integer or NULL; no parent-DLC relationship |
| Catalog | `estimated_owners` | `game.estimated_owners` | Preserve source range as text |
| Catalog | `average_playtime_forever`, `median_playtime_forever`, `peak_ccu` | same columns in `game` | Nonnegative integers or NULL; snapshot metrics, not monthly values |
| Catalog | `developers` | `developer.name`, `game_developer` | Safely parse list; trim names; dedupe exact names and `(appid, developer_id)` pairs |
| Catalog | `publishers` | `publisher.name`, `game_publisher` | Same collection rules |
| Catalog | `genres` | `genre.name`, `game_genre` | Same collection rules |
| Catalog | `tags` | `tag.name`, `game_tag` | Safely parse dictionary keys or empty list; omit weights from current schema |
| Catalog | `positive`, `negative`, `num_reviews_total`, `pct_pos_total` | `review` (keyed by `appid`) | Nonnegative counts; percentage must be verified on 0–100 scale; NULL for missing values. Never require `positive + negative = num_reviews_total` |
| Monthly CSV | AppID parsed from SteamCharts URL | `player_stats.appid` | Validate URL and AppID; include only if present in selected catalog |
| Monthly CSV | month/year observation | `player_stats.month_year` | Normalize to first day of month; fail on duplicate `(appid, month_year)` |
| Monthly CSV | average / peak concurrent players | `player_stats.avg_players`, `player_stats.peak_players` | Nonnegative numeric / integer; do not confuse with `game.peak_ccu` |

## Cleaning and output contract for #29 and #30

- Preserve original input files unchanged. Write deterministic UTF-8 CSV outputs under `data/cleaned/`, one file per destination table: `game.csv`, `developer.csv`, `publisher.csv`, `genre.csv`, `tag.csv`, `review.csv`, `player_stats.csv`, `game_developer.csv`, `game_publisher.csv`, `game_genre.csv`, `game_tag.csv`.
- Headers must match destination SQL column names and ordering. Write SQL NULL values as empty CSV cells, with documented distinction from empty strings. Use ISO dates, decimal numbers with dot separator, and explicit `true`/`false` booleans.
- Assign lookup surrogate IDs deterministically (e.g., exact-name sorted order), and ensure junction files use those same IDs. Empty collections yield zero junction rows, not placeholder names.
- Fail cleaning on invalid/duplicate game AppIDs, malformed required fields or collections, or duplicate normalized monthly keys. Report rejected-record reasons rather than silently dropping records.
- For the approved Issue #36 Option A, exclude unmatched monthly rows from `player_stats.csv` while retaining the raw monthly CSV for audit. Baseline: 87/98 matched AppIDs, 4,738/5,271 eligible observations, 533 excluded observations across 11 AppIDs. Do not invent games or use title matching.
- Produce a machine-readable validation summary with raw counts, cleaned counts by table, excluded counts/reasons, null/sentinel transformations, duplicate checks, and source fingerprint; reconcile `eligible + excluded = total` for monthly observations.
- #29 owns execution and measured validation output. #30 consumes the cleaned CSVs to generate reproducible INSERTs; neither issue should assume data has already been loaded.

## Known limits and verification gates

- Snapshot review counts and price fields do not support historical trends. Price currency/meaning and review percentage scale must be verified before monetary/percentage comparisons.
- `review` is a single aggregate snapshot per AppID, not individual reviews. Preserve independent review metrics.
- DLC links are deferred (ADR 003); `dlc_count` is only an aggregate.
- Source collection parsing must use safe literal parsing and type checks, never `eval`.
- Verify actual raw CSV headers, month parsing, duplicate keys, null distributions and precision before treating this as an executable loader specification. The exact monthly header spellings and review percentage semantics are not established by the two supplied design documents.

## References
- `docs/diagrams/schema-design.md` (ER-to-relational mapping)
- `docs/design/catalog-import.md` (import architecture and validation)
- `docs/decisions/002-catalog-source.md` and `docs/decisions/004-unmatched-player-appids.md`
