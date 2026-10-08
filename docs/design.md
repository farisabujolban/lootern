# Project Design

## Current decisions and status

- The proposal specifies PostgreSQL and a Python web interface.
- Docker configuration is implemented, verified, and merged into `main`. See [the README](../README.md#run-the-database) for setup.
- The Python application and agent tools have not been implemented.
- The submitted ER entities are described in [the proposal](proposal.md#data-model-and-er-design). The proposed metrics adjustment is defined in the [metrics design](design/metrics.md). The full relational schema is not finalized; [schema.sql](../sql/schema.sql) is a placeholder.

## Decision tracking

GitHub issues track unresolved decisions, owners, and completion. This index links to focused design documents and ADRs as they are written.
A proposal accepted by one member remains proposed until team approval is
recorded; an open issue is not evidence of approval.

| Decision | Issue |
| --- | --- |
| Catalog source and compatible examples | [#35](https://github.com/farisabujolban/lootern/issues/35) |
| Unmatched player-data AppIDs | [#36](https://github.com/farisabujolban/lootern/issues/36) |
| Snapshot metrics and monthly player statistics — proposed; accepted by Faris, awaiting team review. [Design](design/metrics.md) · [ADR 001](decisions/001-metrics-model.md) | [#37](https://github.com/farisabujolban/lootern/issues/37) |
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

## Documentation structure

- `docs/design.md`: architecture overview, implementation status, and decision index.
- `docs/design/`: detailed models, contracts, and source verification for each developed design.
- `docs/decisions/`: numbered ADRs recording context, decisions, alternatives, consequences, and approval status.
- `docs/diagrams/`: original diagram sources and previews.

Design documents describe the intended implementation; ADRs record why an
approach was chosen. Link between them rather than duplicate specifications.
Use proposed, approved, or superseded status, recording approval when it occurs.
Add focused documents as decisions develop; unresolved issues remain the work
tracker. Preserve the submitted proposal as the original scope record.
