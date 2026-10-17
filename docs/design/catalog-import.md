# Import the March 2025 catalog

The game catalog will use `games_march2025_cleaned.csv`, Kaggle version 2,
as selected in [ADR 002](../decisions/002-catalog-source.md). It contains the
proposal's example titles and supports discovery queries without a second
catalog. This design explains the explicit import for engineers maintaining
the database. Root Alembic revisions implement the catalog schema; explicit loaders implement
the agreed contract below.

## Scope and current behavior

Preserve the original CSV, normalize the required fields, and load games and
associations using Steam AppIDs as stable identifiers. Join the separate
monthly-player data by AppID. Fronkon JSON, automatic source fallback, and
cross-catalog reconciliation are outside this import.

Migrations create the relational catalog schema in `public`. The schema snapshot and read-only query examples are generated/maintained
separately; seed inserts remain explicit. See the [database design](database-access.md)
for implemented fields and constraints. The earlier [inspection](https://github.com/farisabujolban/lootern/blob/0f0c7b205b25d33c659298deb84c66e5c1d7e54a/docs/dataset-inspection.md)
describes the 2019 source; its semicolon mappings and GBP price provenance do
not apply to March. The [validator](../../scripts/validate_catalogs.py) profiles
CSV data and writes evidence; it is not a database loader.

## Input and normalization

Use the pinned input and hash in [catalog research](../catalog-validation/README.md#reproduce-the-selected-source-validation).
Parse into a separate cleaning copy, preserving the raw CSV. A relevant field
subset is sufficient; the implemented fields are listed in [database access](database-access.md).
Additional mappings remain import work under #23/#27. Do not import all 47 columns solely because they exist.

| Source fields | Planned handling |
| --- | --- |
| `appid`, `name`, `release_date` | Require positive, unique AppIDs; retain titles and parse ISO dates. Join by AppID rather than title. |
| `windows`, `mac`, `linux` | Convert explicit `True`/`False` values to booleans; do not use string truthiness. |
| `developers`, `publishers`, `genres` | Parse serialized lists without executing code. Trim and deduplicate nonblank names; create distinct names and game/name associations. |
| `tags` | Accept a dictionary of tag names/weights or an empty list. Create associations from nonblank names; weights are not review ratings. |
| `price`, `required_age` | Use decimal prices with unresolved currency. Preserve raw age `-1` and map its analytical value to unknown under a documented rule. |
| `positive`, `negative` | Keep source counts; derive a count-pair total and positive share only when the denominator is greater than zero. |
| Separate total/recent review fields | Import only if needed, under distinct names; do not require equality with the count-pair total. |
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

The explicit loader checks the fingerprint, parses records, validates selected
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

Unmatched monthly observations are excluded from PostgreSQL and retained only in
the unmodified source CSV. Report their AppIDs and counts. Do not create staging
rows for them. This follows the separately merged unmatched-AppID ADR.
Monthly average/peak concurrent players differ from catalog playtime and
snapshot `peak_ccu`. [ADR 001](../decisions/001-metrics-model.md) records the
accepted model; March-specific mapping verification remains import work.
Fronkon-specific verification does not establish March's metric semantics.

## Validation and delivery

The [validation appendix](../catalog-validation/README.md) records source
counts, collection/type parsing, query coverage, and unresolved semantics.
These are source checks, not evidence of a successful database import.

Using the migrated schema and agreed field selection, implement the March loader
and verify in a disposable PostgreSQL database:

- Game counts reconcile to 89,618 input records or explicitly reported
  exclusions; optional empty collections do not remove games.
- Game AppIDs and association pairs are unique, and foreign keys hold.
- Hades, Hollow Knight, and Stardew Valley retain their expected AppIDs.
- The exact post-2020 Strategy count-pair query reproduces 2,856 candidates
  using the same source fields and eligibility rules.
- The monthly join reproduces 87 matched AppIDs and 4,738 observations;
  unmatched records are reported and excluded from PostgreSQL.
- Zero denominators produce unknown percentages, reruns avoid duplicates,
  and a failed load leaves no partial committed game/association load.

Then update the midterm report with actual schema, loaded counts, exclusions,
and SQL results. Preserve existing setup and volumes. Import duration and
resource use need measurement; this design claims no performance advantage.
Revisit ADR 002 if usable coverage or measured effort fails the project's needs.

## Agreed import contract

[ADR 011](../decisions/011-source-aware-imports.md) owns source retention and
reprocessing rationale. The explicit loader implements this contract; a migrated schema alone does not
establish that a particular database has imported the catalog. The primary readers are teammates implementing
and reviewing the database.

Use generated INTEGER lookup IDs and unique trimmed names for developers,
publishers, genres, and tags. Exact source labels are not verified corporate
identities. Use Steam AppID BIGINT for game identity. Current game metadata and
price identify their supplying catalog artifact. One active catalog supplies
application-facing review, tag, and snapshot-metric views; those views must not
join measurements from different artifacts. Historical metadata comparisons are
outside scope.

Keep game/tag membership and optional integer `source_tag_votes` under
`(appid, tag_id, source_snapshot_id)`. Votes are source measurements, not algorithm
weights. Require nonnegative review count pairs, generate `count_pair_total`,
and retain optional `num_reviews_total` and `pct_pos_total` separately. Derive
positive share with decimal arithmetic and NULL for a zero denominator. Never
require exported totals to equal the count-pair sum. Preserve raw -1 sentinels;
use analytical NULL for age/exported review fields. Unverified playtime definitions
and ambiguous zero owner intervals remain unknown with source-specific reasons.
Currency and observation dates remain unknown until supported by evidence.

### Import lifecycle and failure boundaries

1. Verify the selected source's pinned hash and required structure before loading.
   Production commands accept the selected March v2 and monthly v1 artifacts;
   test fixtures may call the loader API directly without claiming source coverage.
2. Acquire the maintenance lock. Register the artifact and an import attempt with
   a processing version. Preserve the original file outside Git. A successful
   identical artifact/version rerun does no analytical work. Reprocessing requires
   an explicit option and records a distinct execution.
3. Parse with safe literal parsing and explicit types. Missing optional collections
   create no associations; malformed required identifiers/structures abort loading.
   Record fatal reasons without exposing credentials. For incomplete count pairs,
   preserve all review source fields in staging and retain the game.
4. Apply eligible analytical changes in one transaction. A conflict aborts that
   file's analytical changes; journal and staged conflict evidence survive. Expected
   incomplete optional measurements can be staged while other valid rows load.
   Catalog metadata is updated only as part of selecting that catalog, never by an
   unrelated monthly import. Reader permissions exclude journals and staging.
5. Monthly imports join AppID only. Report and exclude unmatched records without
   staging them. Equal existing values are harmless; differing accepted values are
   staged and never silently overwritten. An explicit correction must name the
   existing source artifact and is conditional on that identity still matching.
6. Commit the analytical load and successful attempt together, then report input,
   accepted, excluded, staged, and conflicting counts. A failed attempt remains
   identifiable and retryable. Failed activation leaves the previous active catalog.

SourceSnapshot identifies bytes and provenance, not an execution. ImportAttempt
records each execution, processing version, state, counts, and failure reason.
ImportStaging stores source row, AppID if parseable, original selected fields,
reason, and attempt reference. It must not require a Game foreign key. Original
raw files retain all fields, including deferred metadata, DLC, and catalog peak CCU.

### Delivery and acceptance

Implement in this order: document the contract; add a successor schema revision;
add typed parsers and transactional loaders; add schema export/check commands;
then verify fixture failures and a disposable full-source load. Keep already
applied migrations unchanged. Existing unprovenanced tag votes must cause an
explicit upgrade failure rather than be assigned a fabricated source. Inspect
and resolve that legacy condition before retrying; never reset a populated DB.

Verify source-specific tag/review retention and active views; numeric IDs and
unique names; junction cascades and protected measurement/source history; missing
metadata; independent monthly nulls; incomplete-review staging; fatal rollback;
conflict preservation; conditional corrections; ordinary no-ops; explicit
reprocessing; reader exclusion; and reconciliation against pinned source coverage.
Raw files and existing settings/volumes must remain unchanged. The six optional
fields remain deferred. Store seed SQL and demonstration queries separately from
schema migrations; bulk catalog loading uses the explicit loader command.
