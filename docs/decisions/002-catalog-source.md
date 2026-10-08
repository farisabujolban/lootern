# ADR 002: Select the primary Steam catalog and fallback

**Status:** Proposed — awaiting team approval.  
**Created:** October 8, 2026.  
**Team approval:** Pending.  
**Issue:** [#35](https://github.com/farisabujolban/lootern/issues/35)  
**Review:** [PR #46](https://github.com/farisabujolban/lootern/pull/46)

## Context

The original 2019 catalog lacks Hades and post-2020 releases needed by the
proposal examples. Lootern needs usable AppIDs, metadata, genres/tags, review
counts, and compatibility with the existing monthly-player data. Source choice
must balance coverage, completeness, reproducibility, and implementation effort.

The [catalog research](../catalog-selection.md) contains the detailed comparison,
limitations, pinned downloads, and reproduction instructions. The
[validation appendix](../catalog-validation/README.md) holds the full-file evidence.

## Decision

Propose FronkonGames' structured games.json (Kaggle version 52) as the primary
catalog, with Artemiloff's March 2025 cleaned CSV (version 2) as the simpler
fallback. A fallback is an alternative catalog to adopt explicitly if needed,
not an instruction to silently merge conflicting records from both sources.

Fronkon provides broader coverage, structured collections for relational
mapping, and 91/98 monthly-player AppID matches. March provides better metadata
and review-count completeness and 87/98 matches. Both contain the proposal's
example titles. Choose Fronkon for broader discovery coverage while accepting
query-specific missing-data handling; use March if the team prioritizes simpler
loading and completeness over breadth.

## Alternatives considered

| Alternative | Benefit | Reason it is not the proposed primary |
| --- | --- | --- |
| March 2025 cleaned CSV | Better completeness and simpler loading | Smaller catalog and fewer monthly-player matches; retain as fallback. |
| Original Nik Davis 2019 catalog | Already inspected and familiar | Cannot support the post-2020 and Hades examples. |
| Leinstay release | Explicit USD prices | Lacks separate positive/negative counts and requires company reconciliation. |
| VintageDon export | Explicit currency and DLC application rows | Lacks tags, catalog-wide review count pairs, and verified base-game/DLC edges. |
| Crawlora exports | Published aggregates and sample | Popularity-selected coverage is less suited to hidden-gem discovery; bulk data was not tested. |

These comparisons apply to the inspected exports, not every possible release
or upstream database. Detailed evidence and inspection scope remain in the
research documents rather than being duplicated here.

## Consequences

The primary supports broader browsing and more monthly joins, but has more
missing tags/review measurements and requires careful JSON normalization.
Retain incomplete games for supported queries and report coverage limitations.
Do not treat unavailable review measurements as proof that a game has no reviews.

Currency, price semantics, observation freshness, application classification,
DLC relationships, and historical price/review series remain unresolved.
Dataset release dates are not per-record observation dates. Switching to the
fallback requires its own verified field mapping and import plan.

Metrics representation, playtime definitions, and ambiguous-zero handling are
proposed separately under [#37](https://github.com/farisabujolban/lootern/issues/37)
and [PR #47](https://github.com/farisabujolban/lootern/pull/47). See the
[metrics design and verification](https://github.com/farisabujolban/lootern/blob/3569c69b6ca675b0cac8e343d34055d58cf560c5/docs/design/metrics.md)
at its reviewed revision. That link intentionally works before PR #47 merges;
its rules are still awaiting team approval.

## Approval and future changes

Approve the primary and fallback explicitly during team review and record the
approval here. Until then, #35 remains open and this is a recommendation, not an
adopted source or populated database. Update the index and report when adoption
is agreed. If the decision changes later, preserve this rationale and link
to a superseding ADR.
