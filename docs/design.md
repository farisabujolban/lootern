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
| Catalog source and compatible examples — proposed; [ADR 002](decisions/002-catalog-source.md) | [#35](https://github.com/farisabujolban/lootern/issues/35) |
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

## Catalog source proposal — #35

[ADR 002](decisions/002-catalog-source.md) records the proposed decision,
alternatives, consequences, and pending team approval.
[Catalog selection](catalog-selection.md) recommends FronkonGames JSON
(version 52) as primary and the March 2025 cleaned CSV as fallback. The
[validation appendix](catalog-validation/README.md) records full-file checks.
This source choice is proposed for group review; #35 stays open until agreed.
Missing data is handled per query. Currency, observation freshness, history,
DLC edges, and schema/ranking rules remain documented follow-ups.
