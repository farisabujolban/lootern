# ADR 002: Select the primary Steam catalog and fallback

**Status:** Proposed — awaiting team approval. Created October 8, 2026.  
**Issue / review:** [#35](https://github.com/farisabujolban/lootern/issues/35) · [PR #46](https://github.com/farisabujolban/lootern/pull/46)

## Context

The 2019 catalog lacks Hades and post-2020 releases required by the proposal.
A replacement must balance catalog coverage, metadata completeness,
monthly-player joins, reproducibility, and loading effort. See the
[catalog research](../catalog-selection.md) and
[validation appendix](../catalog-validation/README.md) for evidence and reproduction.

## Decision

Propose FronkonGames' structured games.json (Kaggle version 52) as the primary
catalog, with Artemiloff's March 2025 cleaned CSV (version 2) as the simpler
fallback. A fallback is an alternative catalog to adopt explicitly if needed,
not an instruction to silently merge conflicting records from both sources.

Fronkon offers broader discovery coverage, structured collections, and 91/98
monthly-player AppID matches. March is more complete, simpler to load, and
matches 87/98. Both contain the example titles; choose the fallback if loading
effort and completeness take priority over breadth.

## Alternatives considered

| Alternative | Benefit | Reason it is not the proposed primary |
| --- | --- | --- |
| March 2025 cleaned CSV | Better completeness and simpler loading | Smaller catalog and fewer monthly-player matches; retain as fallback. |
| Original Nik Davis 2019 catalog | Already inspected and familiar | Cannot support the post-2020 and Hades examples. |
| Leinstay release | Explicit USD prices | Lacks separate positive/negative counts and requires company reconciliation. |
| VintageDon export | Explicit currency and DLC application rows | Lacks tags, catalog-wide review count pairs, and verified base-game/DLC edges. |
| Crawlora exports | Published aggregates and sample | Popularity-selected coverage is less suited to hidden-gem discovery; bulk data was not tested. |

Comparisons apply to the inspected exports; the research documents record scope.

## Consequences

The primary supports broader browsing and more monthly joins, but has more
missing tags/review measurements and requires careful JSON normalization.
Retain incomplete games for supported queries and report coverage limitations.
Do not treat unavailable review measurements as proof that a game has no reviews.

Currency, price semantics, observation freshness, application classification,
DLC relationships, and historical price/review series remain unresolved.
Dataset release dates are not per-record observation dates. Switching to the
fallback requires its own verified field mapping and import plan.

Playtime definitions and ambiguous-zero handling follow the proposed
[metrics contract](https://github.com/farisabujolban/lootern/blob/3569c69b6ca675b0cac8e343d34055d58cf560c5/docs/design/metrics.md)
under [#37](https://github.com/farisabujolban/lootern/issues/37) /
[PR #47](https://github.com/farisabujolban/lootern/pull/47), also awaiting team approval.

## Approval and future changes

Record team approval here before closing #35, then update the index and report.
No database has been loaded. If replaced, mark this ADR superseded and link to
its successor.
