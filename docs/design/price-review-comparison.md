# Price and review snapshot comparison

Project overview: [Design index](README.md).
Scope issue: [#39](https://github.com/farisabujolban/lootern/issues/39).

Status: Initial development baseline for #39. Proceed with implementation
against this scope; later feedback can revise it through a follow-up PR.
Comparison queries and application behavior remain unimplemented.

The initial implementation compares catalog snapshot prices and aggregate
review counts for Hades and Hollow Knight. Historical price and review trends
are deferred. The replacement for proposal example 5 is:

> Compare the dataset prices and positive-review percentages for Hades and Hollow Knight.

This records the initial scope for
[#39](https://github.com/farisabujolban/lootern/issues/39) without requiring
another historical-data search before development can proceed.
The [submitted proposal](../proposal.md#example-user-requests) remains the record
of the original example.

## Evidence and rationale

The [selected March 2025 catalog](../decisions/002-catalog-source.md) contains
Hades and Hollow Knight, as recorded in the
[catalog evidence](../catalog-validation/README.md). Its snapshot prices and aggregate
review counts do not supply verified historical observations. This evidence
supports a snapshot comparison; it does not establish that no suitable
historical source exists. Fronkon JSON is excluded from the import and is not
a fallback.

Snapshot comparisons fit the initial game-discovery task and avoid adding a
historical-data collection dependency. Keeping the original trend example
would require a verified supplementary source or a different catalog, dated
observations, and historical tables. Revisit that alternative if users need
discount history or evidence of review changes after updates.

## Comparison behavior and limitations

Use Steam AppIDs to retrieve each game's snapshot price and positive/negative
review counts. Derive the positive-review percentage as
`100 * positive / (positive + negative)` where the counts are available and
their total is nonzero. Report an unavailable percentage for missing counts
or a zero total. A zero count pair does not establish that the game has no
reviews. Show the counts alongside the percentage. Use the positive/negative
count pair as the denominator, not the separately exported `num_reviews_total`,
which can disagree with that pair under the
[catalog import contract](catalog-import.md#input-and-normalization).

Label results as dataset snapshots. Dataset release dates, download dates,
and game release dates do not establish per-game observation dates. Where
freshness is unknown, say so. Aggregate review counts do not establish a
recent-review score or how a game changed after an update.

Verify price currency and meaning before displaying currency symbols,
calculating monetary differences, or calling one game cheaper. If that
information remains unverified, explain that price comparison is unavailable
and return the usable review information.

A request for historical price or review trends must explain that those
observations are unavailable and offer the supported snapshot comparison.
Do not construct a history by attaching monthly player dates to catalog
values. Monthly player-count analysis remains a separate supported data
scope.

## Implementation and acceptance

The application schema and standalone SQL examples implement snapshot storage
and demonstration queries. Agent comparison behavior remains future work. Initial schema work does not require
price/review history tables. Catalog selection follows
[ADR 002](../decisions/002-catalog-source.md), and the initial metrics contract
is recorded in [ADR 001](../decisions/001-metrics-model.md). March field mappings
and source verification follow the [catalog import design](catalog-import.md).
Source-aware imports follow [ADR 011](../decisions/011-source-aware-imports.md).
The application has retired the isolated fixture; no verified historical price or
review observations are introduced.

For the SQL demonstration, verify both titles' AppIDs and usable fields in
the adopted catalog, check percentages against the source counts, and report
missing values and unverified price metadata explicitly. Later application
checks must verify the snapshot labels and the response to a trend request.
If either title lacks usable fields, document the limitation or use an
available equivalent rather than inventing values.

The [midterm report](../midterm-report.md#price-and-review-comparison) records the
same initial scope. Schema, import, query, and application implementation
remain separate work.

Later feedback is handled through a follow-up PR that updates the design and
affected queries. Changes to implemented tables require an explicit Alembic
revision under [ADR 009](../decisions/009-use-alembic-sql-migrations.md), with
any required data backfill and recovery checks. Preserve applied migrations.
Adding historical comparisons also requires verified historical observations;
a migration alone cannot supply missing source data.
