# Price and review snapshot comparison

Project overview: [Design index](../design.md).
Scope issue: [#39](https://github.com/farisabujolban/lootern/issues/39).

The initial implementation will compare catalog snapshot prices and aggregate
review counts for Hades and Hollow Knight. Historical price and review trends
are deferred. The replacement for proposal example 5 is:

> Compare the dataset prices and positive-review percentages for Hades and Hollow Knight.

This resolves the scope question in [#39](https://github.com/farisabujolban/lootern/issues/39)
without requiring another historical-data search for the initial version.
The [submitted proposal](../proposal.md#example-user-requests) remains the record
of the original example.

## Evidence and rationale

[PR #46's catalog research](https://github.com/farisabujolban/lootern/blob/207c7c8e67b67e40a7abab5fc31fbf07e500f21f/docs/catalog-selection.md#limitations-reviewers-should-accept)
finds Hades and Hollow Knight in both the proposed FronkonGames JSON and
March 2025 CSV. Neither candidate supplies verified historical price/review
observations. This evidence supports a snapshot comparison; it does not
establish that no suitable historical source exists.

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
reviews. Show the counts alongside the percentage.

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

The schema and queries are placeholders; this document defines intended
behavior. Initial schema work does not require price/review history tables.
Catalog adoption remains under [#35](https://github.com/farisabujolban/lootern/issues/35),
and snapshot-metric mappings remain under [#37](https://github.com/farisabujolban/lootern/issues/37).
This change does not select a different primary catalog.

For the SQL demonstration, verify both titles' AppIDs and usable fields in
the adopted catalog, check percentages against the source counts, and report
missing values and unverified price metadata explicitly. Later application
checks must verify the snapshot labels and the response to a trend request.
If either title lacks usable fields, document the limitation or use an
available equivalent rather than inventing values.

The [midterm report](../midterm-report.md#price-and-review-comparison) records the
same scope. Agreement on this documented alternative resolves #39's decision;
schema, import, query, and application implementation remain separate work.
