# Project Design

Lootern helps users explore Steam games through a Python web interface and an
LLM agent that retrieves PostgreSQL results. This page gives engineers reviewing the proposal and implementation
an overview of the architecture, current behavior, and remaining decisions.

## Intended request flow

User question → agent selects a database tool → backend retrieves PostgreSQL
results → agent explains the answer and coverage limitations. Schema lookup,
structured search, and analytical SQL are the proposed tools in the
[submitted proposal](proposal.md#proposed-tools). The backend must parameterize
search inputs and validate analytical SQL as read-only using a restricted role;
tool contracts and access controls remain #42/#43.

## Current decisions and implementation state

- The proposal specifies PostgreSQL and a Python web interface.
- The game catalog uses the March 2025 cleaned CSV, Kaggle version 2, as
  selected in [ADR 002](decisions/002-catalog-source.md). Fronkon JSON is
  excluded from the import and is not a fallback. The
  [catalog import design](design/catalog-import.md) defines planned parsing,
  failure handling, and first-import checks. No catalog loader is implemented.
- The prior Docker database setup is implemented, runtime-tested, and merged
  into `main`. The proposed Lootern project/volume naming update passed local
  runtime checks on October 11, 2026: default startup, authenticated connections,
  persistence across container recreation, and legacy-volume reattachment using
  a disposable database. Existing databases were preserved. See
  [the README](../README.md#verification) for the test scope and results.
- The Python application and agent tools have not been implemented.
- The entity–relationship (ER) model and its relationships are described in [the proposal](proposal.md#data-model-and-er-design). The relational schema is not finalized; [schema.sql](../sql/schema.sql) is a placeholder.

## Decision tracking

Issues track unresolved work. Architecture Decision Records (ADRs) explain
the choices and their lasting rationale. ADR 002 records the catalog choice;
other unresolved behavior remains in the linked issues. A recorded decision
does not establish implementation; current behavior is described above.

| Decision | Issue |
| --- | --- |
| March 2025 catalog — [ADR 002](decisions/002-catalog-source.md), [import design](design/catalog-import.md) | [#35](https://github.com/farisabujolban/lootern/issues/35) |
| Unmatched player-data AppIDs | [#36](https://github.com/farisabujolban/lootern/issues/36) |
| Snapshot metrics and monthly player statistics | [#37](https://github.com/farisabujolban/lootern/issues/37) |
| Downloadable content (DLC) data and scope | [#38](https://github.com/farisabujolban/lootern/issues/38) |
| Price/review history and scope | [#39](https://github.com/farisabujolban/lootern/issues/39) |
| Ranking, similarity, and free-to-play definitions | [#40](https://github.com/farisabujolban/lootern/issues/40) |
| Python framework and agent orchestration | [#41](https://github.com/farisabujolban/lootern/issues/41) |
| Agent tool contracts and execution limits | [#42](https://github.com/farisabujolban/lootern/issues/42) |
| Restricted application database role | [#43](https://github.com/farisabujolban/lootern/issues/43) |
| Review enforcement and branch protection | [#44](https://github.com/farisabujolban/lootern/issues/44) |

[March catalog evidence](catalog-selection.md) and the
[import design](design/catalog-import.md) guide the selected source's mappings
and coverage. [Dataset inspection](dataset-inspection.md) preserves the earlier
2019 catalog and monthly-source findings; its catalog mappings are historical.
The database demonstration needs schema definitions, inserted data, SQL demonstrations, and a
report. Finalize March field mappings and keys before implementing loaders and queries;
implement and verify them in PostgreSQL. Later web/agent choices do not block
that database work. No complete schema or loaded application is implied here.

The schema, data, and query implementation tasks are tracked in the
[Database implementation milestone](https://github.com/farisabujolban/lootern/milestone/1).
Keep the proposal as the record of submitted scope.
