# Import the March 2025 catalog

The game catalog will use `games_march2025_cleaned.csv`, Kaggle version 2,
as selected in [ADR 002](../decisions/002-catalog-source.md). It contains the
proposal's example titles and supports discovery queries without a second
catalog. This design explains the planned import for engineers implementing
the database. The application schema is implemented; the loader is not.

## Scope and current behavior

Preserve the original CSV, normalize the required fields, and load games and
associations using Steam AppIDs as stable identifiers. Join the separate
monthly-player data by AppID. Fronkon JSON, automatic source fallback, and
cross-catalog reconciliation are outside this import.

Alembic implements the application schema and generates `sql/schema.sql`.
`sql/seed.sql` and `sql/queries.sql` remain placeholders. The earlier [inspection](https://github.com/farisabujolban/lootern/blob/0f0c7b205b25d33c659298deb84c66e5c1d7e54a/docs/dataset-inspection.md)
describes the 2019 source; its semicolon mappings and GBP price provenance do
not apply to March. The [validator](../../scripts/validate_catalogs.py) profiles
CSV data and writes evidence; it is not a database loader.

## Input and normalization

Use the pinned input and hash in [catalog research](../catalog-validation/README.md#reproduce-the-selected-source-validation).
Parse into a separate cleaning copy, preserving the raw CSV. A relevant field
subset is sufficient; follow the implemented [schema mapping](../diagrams/schema-design.md). Do not import all 47 columns solely because they exist.

| Source fields | Planned handling |
| --- | --- |
| `appid`, `name`, `release_date` | Require positive, unique AppIDs; retain titles and parse ISO dates. Join by AppID rather than title. |
| `windows`, `mac`, `linux` | Convert explicit `True`/`False` values to booleans; do not use string truthiness. |
| `developers`, `publishers`, `genres` | Parse serialized lists without executing code. Trim and deduplicate nonblank names; create distinct lookup rows and game/integer-ID associations. |
| `tags` | Accept a dictionary of tag names/weights or an empty list. Create associations from nonblank names; weights are not review ratings. |
| `price`, `required_age` | Use decimal prices with unresolved currency. Preserve raw age `-1` and map its analytical value to unknown under a documented rule. |
| `positive`, `negative` | Keep source counts; derive a count-pair total and positive share only when the denominator is greater than zero. |
| `num_reviews_total`, `pct_pos_total` | Retain as optional exported measurements, distinct from the generated count-pair total. Map missing values and source `-1` sentinels to NULL; validate nonnegative totals and percentages from 0 to 100 without inventing values. |
| Playtime, owners, `peak_ccu` | Keep catalog snapshots separate from monthly concurrency under ADR 001. Verify March-specific units and ambiguous-zero rules before labeling them. |

Empty collections produce no associations. They do not require discarding the
game or creating an empty-name company or tag. Match trimmed company names
exactly; fuzzy merging needs a separate reconciliation rule. Preserve zero
source counts without treating them as proof of no Steam reviews. A zero
denominator produces an unknown positive share.

Optional descriptions, links, and `dlc_count` do not create new requirements.
A DLC count cannot identify parent/DLC AppID relationships (#38). Snapshot
prices and review counts cannot provide historical trends (#39). Ranking and
free-to-play definitions remain #40.

## Data flow and failures

The planned loader checks the fingerprint, parses records, validates selected
fields, and prepares games plus deduplicated associations. It then inserts
them according to the final schema. For example, Stardew Valley's AppID 413150
identifies one game; its genre and tag names create association rows rather
than storing a literal collection in a relational field.

Validate before committing. A wrong fingerprint, duplicate/invalid AppID,
or malformed required field must stop the load with a record identifier and
reason. Use safe literal parsing with type checks, not `eval`. Known empty
collections and the age sentinel follow the rules above. Keep generated
outputs separate from raw inputs, parameterize inserted values, and do not
print database credentials.

Use a disposable database for the first load. Commit games and associations
together; on failure, roll back the load. Design reruns to avoid duplicate
AppIDs and associations, and verify that behavior before reuse. Do not reset
an existing database or volume as recovery. Record loaded and excluded counts
so the report distinguishes source coverage from actual database contents.

## Monthly-player joins and remaining decisions

Extract AppIDs from SteamCharts URLs in `Valve_Player_Data.csv`. March matches
87 of 98 AppIDs and 4,738 of 5,271 observations. The other 533 observations
cover 11 unmatched AppIDs. Preserve the raw input; do not fabricate games,
reassign observations, or violate the final foreign key to Game.

[ADR 011](../decisions/011-unmatched-player-appids.md) resolves #36: exclude
unmatched observations from PostgreSQL and retain the original CSV for audit.
No database staging table is required. The loader must reconcile eligible and
excluded counts, verify the unmatched AppID set, and stop on unexpected input
differences. The baseline is 4,738 eligible plus 533 excluded = 5,271 source rows.
Monthly average/peak concurrent players differ from catalog playtime and
snapshot `peak_ccu`. [ADR 001](../decisions/001-metrics-model.md) records the
accepted model; March-specific mapping verification remains import work.
Fronkon-specific verification does not establish March's metric semantics.

## Validation and delivery

The [validation appendix](../catalog-validation/README.md) records source
counts, collection/type parsing, query coverage, and unresolved semantics.
These are source checks, not evidence of a successful database import.

After finalizing the schema and field selection, implement the March loader
and verify in a disposable PostgreSQL database:

- Game counts reconcile to 89,618 input records or explicitly reported
  exclusions; optional empty collections do not remove games.
- Game AppIDs and association pairs are unique, and foreign keys hold.
- Hades, Hollow Knight, and Stardew Valley retain their expected AppIDs.
- The exact post-2020 Strategy count-pair query reproduces 2,856 candidates
  using the same source fields and eligibility rules.
- The monthly join reproduces 87 matched AppIDs and 4,738 observations;
  unmatched handling follows #36.
- Zero denominators produce unknown percentages, reruns avoid duplicates,
  and a failed load leaves no partial committed game/association load.

Then update the midterm report with actual schema, loaded counts, exclusions,
and SQL results. Preserve existing setup and volumes. Import duration and
resource use need measurement; this design claims no performance advantage.
Revisit ADR 002 if usable coverage or measured effort fails the project's needs.
