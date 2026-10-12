# Project Design

## Current decisions and status

- The proposal specifies PostgreSQL and a Python web interface.
- Docker configuration is implemented, verified, and merged into `main`. See [the README](../README.md#run-the-database) for setup.
- The Python application and agent tools have not been implemented.
- The ER entities and relationships are described in [the proposal](proposal.md#data-model-and-er-design). The relational schema is not finalized; [schema.sql](../sql/schema.sql) is a placeholder.

## Decision tracking

GitHub issues track unresolved decisions, owners, and completion. Record the
agreed outcomes here once resolved; an open issue is not an approved design.

| Decision | Issue |
| --- | --- |
| Catalog source and compatible examples | [#35](https://github.com/farisabujolban/lootern/issues/35) |
| Unmatched player-data AppIDs | [#36](https://github.com/farisabujolban/lootern/issues/36) |
| Snapshot metrics and monthly player statistics | [#37](https://github.com/farisabujolban/lootern/issues/37) |
| DLC data and scope | [#38](https://github.com/farisabujolban/lootern/issues/38) |
| [Price/review snapshot comparison](#price-and-review-snapshot-comparison) | [#39](https://github.com/farisabujolban/lootern/issues/39) |
| Ranking, similarity, and free-to-play definitions | [#40](https://github.com/farisabujolban/lootern/issues/40) |
| Python framework and agent orchestration | [#41](https://github.com/farisabujolban/lootern/issues/41) |
| Agent tool contracts and execution limits | [#42](https://github.com/farisabujolban/lootern/issues/42) |
| Restricted application database role | [#43](https://github.com/farisabujolban/lootern/issues/43) |
| Review enforcement and branch protection | [#44](https://github.com/farisabujolban/lootern/issues/44) |

[Dataset research](dataset-mapping.md) contains the verified mappings,
coverage limitations, and recommendations for those database decisions.
Dataset and schema decisions come first for the midterm; later agent choices
do not block independent database work.

The schema, data, and query implementation tasks are tracked in the
[Midterm-Report milestone](https://github.com/farisabujolban/lootern/milestone/1).
Keep the proposal as the record of submitted scope.

## Price and review snapshot comparison

The initial implementation will compare catalog snapshot prices and aggregate
review counts for Hades and Hollow Knight. Historical price and review trends
are deferred. The replacement for proposal example 5 is:

> Compare the dataset prices and positive-review percentages for Hades and Hollow Knight.

This resolves the scope question in [#39](https://github.com/farisabujolban/lootern/issues/39)
without requiring another historical-data search for the initial version.
The [submitted proposal](proposal.md#example-user-requests) remains the record
of the original example.

### Evidence and rationale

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

### Comparison behavior and limitations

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

### Implementation and acceptance

The schema and queries are placeholders; this section defines intended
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

The [midterm report](midterm-report.md#price-and-review-comparison) records the
same scope. Agreement on this documented alternative resolves #39's decision;
schema, import, query, and application implementation remain separate work.
