# Project Design

Lootern is a planned Steam game explorer using a Python web interface and an
LLM agent that retrieves PostgreSQL results. This page gives engineers reviewing
the proposal and implementation an overview of the architecture, current
behavior, and remaining decisions.

## Intended request flow

A user asks a question. The agent selects a database tool, the backend retrieves
PostgreSQL results, and the agent explains the answer and coverage limitations.
Schema lookup, structured search, and analytical SQL are the proposed tools in
the [submitted proposal](proposal.md#proposed-tools). The backend must parameterize
search inputs and validate analytical SQL as read-only using a restricted role.
Tool contracts and access controls remain separate work under #42/#43.

## Current decisions and status

- The proposal specifies PostgreSQL and a Python web interface.
- The prior Docker database setup is implemented, runtime-tested, and merged
  into `main`. The proposed Lootern project/volume naming update passed local
  runtime checks on October 11, 2026: default startup, authenticated connections,
  persistence across container recreation, and legacy-volume reattachment using
  a disposable database. Existing databases were preserved. See
  [the README](../README.md#verification) for the test scope and results.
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
| DLC deferral — [ADR 003](decisions/003-defer-dlc.md) · [Design](design/dlc-scope.md) | [#38](https://github.com/farisabujolban/lootern/issues/38) |
| Price/review history and scope | [#39](https://github.com/farisabujolban/lootern/issues/39) |
| Ranking, similarity, and free-to-play definitions | [#40](https://github.com/farisabujolban/lootern/issues/40) |
| Python framework and agent orchestration | [#41](https://github.com/farisabujolban/lootern/issues/41) |
| Agent tool contracts and execution limits | [#42](https://github.com/farisabujolban/lootern/issues/42) |
| Restricted application database role | [#43](https://github.com/farisabujolban/lootern/issues/43) |
| Review enforcement and branch protection | [#44](https://github.com/farisabujolban/lootern/issues/44) |

[Dataset inspection](dataset-inspection.md) contains the verified mappings,
coverage limitations, and recommendations for those database decisions.
Dataset and schema decisions come first for the database implementation; later agent choices
do not block independent database work.

The schema, data, and query implementation tasks are tracked in the
[Database implementation milestone](https://github.com/farisabujolban/lootern/milestone/1).
Keep the proposal as the record of submitted scope. DLC relationships and
DLC-focused analytics are deferred from the current implementation and
database demonstration; the linked ADR records the rationale and evidence.
