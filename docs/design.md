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
| Price/review history and scope | [#39](https://github.com/farisabujolban/lootern/issues/39) |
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

## Catalog selection proposal — #35

The broader October 7 comparison recommends FronkonGames' structured
`games.json` (Kaggle version 52) as the primary catalog, with Artemiloff's
March 2025 cleaned CSV as the fallback. This supersedes the initial narrower
recommendation. See [proposal-based selection criteria](dataset-selection-criteria.md)
and [the measured comparison](catalog-comparison-profile.json).

The selected candidate contains 143,395 unique AppIDs, includes Hades,
Hollow Knight, and Stardew Valley, and matches 91 of 98 monthly-player AppIDs.
A common metadata/tag/review readiness benchmark yields 82,430 records,
compared with 72,109 in the March 2025 file. This benchmark is not a final
ingestion policy. Missing data, playtests, future dates, and analysis eligibility
must be handled explicitly without silently discarding raw inputs.

This remains a recommendation for group review, not an approved schema or
completed data load. Currency remains unverified for both catalogs; release
packaging dates do not establish every record's observation date. History
(#39), DLC relationships (#38), monthly metrics (#37), and unmatched AppIDs
(#36) remain separate decisions. Keep #35 open until source adoption is agreed.

## Catalog validation follow-up

The [full dataset validation](dataset-validation.md) assesses both leading
catalogs without changing raw inputs. Both are usable with caveats. Fronkon
has greater absolute coverage but 41.85% empty tags and 42.13% zero review-count
pairs, compared with 18.83% and 19.03% in March. Missingness concentrates in
newer releases. The all-fields benchmark is diagnostic, not a catalog import
rule. Retain incomplete games and define eligibility per query. Currency,
observation freshness, historical data, and DLC links remain unresolved.
