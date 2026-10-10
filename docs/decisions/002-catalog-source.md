# ADR 002: Select the primary Steam catalog and fallback

Architecture Decision Record (ADR) 002 documents the proposed source choice.

**Issue / review:** [#35](https://github.com/farisabujolban/lootern/issues/35) · [PR #46](https://github.com/farisabujolban/lootern/pull/46)

## Context and decision drivers

The 2019 catalog lacks Hades and post-2020 releases required by the
[proposal](../proposal.md#example-user-requests). A replacement needs stable
Steam AppIDs (game identifiers), usable metadata for discovery, and joins to
monthly-player data. Breadth, completeness, reproducibility, and loading effort
before the planned October 23 database demonstration drive the choice.

## Proposed decision and rationale

Use FronkonGames' structured `games.json` (Kaggle version 52) as primary.
Keep Artemiloff's March 2025 cleaned CSV (version 2) as an explicitly selected
fallback; do not silently combine conflicting records from both.

The [full-file comparison](../catalog-selection.md#why-this-choice) favors
Fronkon for broader discovery coverage despite lower completeness:

| Decisive evidence | Fronkon JSON | March CSV |
| --- | ---: | ---: |
| Unique AppIDs | 143,395 | 89,618 |
| Games with tags | 83,380 (58.15%) | 72,746 (81.17%) |
| Games with nonzero positive+negative counts | 82,983 (57.87%) | 72,563 (80.97%) |
| Monthly-player AppIDs matched | 91/98 | 87/98 |

Both contain the example titles. Fronkon's structured collections also avoid
its CSV's malformed header and flattened company lists. March is simpler to
load and has higher completeness; it wins if the team prioritizes those
properties over breadth. Loading effort is a qualitative assessment, not a
measured benchmark. A nonzero count pair establishes query eligibility, not
a minimum-review ranking policy.

## Alternatives considered

| Alternative | Strength | Limitation against the same discovery/query needs |
| --- | --- | --- |
| March 2025 cleaned CSV | Better completeness and simpler loading | Smaller usable catalog and fewer monthly joins; retain as fallback. |
| Nik Davis 2019 catalog | Already inspected and familiar | Requires changing the Hades and post-2020 examples. |
| Leinstay release | Explicit USD prices | No separate positive/negative counts; company reconciliation required. |
| VintageDon export | Explicit currency and DLC application rows | No tags, catalog-wide count pairs, or verified base-game/DLC edges. |
| Crawlora exports | Published aggregates and sample | Popularity-selected coverage limits hidden-gem discovery; bulk data untested. |

Comparisons apply to inspected exports. [Research](../catalog-selection.md#other-sources-considered)
and the [validation appendix](../catalog-validation/README.md) record scope,
limitations, and reproducible evidence.

## Consequences and unresolved dependencies

The proposed tradeoff is more usable games and joins in exchange for more
missing metadata and JSON normalization. Retain incomplete games for queries
they support; report usable counts and coverage. Unavailable review
measurements do not establish that a game has no reviews.

Currency, price semantics, observation freshness, and application classification
remain unresolved. Release dates are not observation dates. Neither candidate
resolves historical price/review data (#39) or base-game/DLC links (#38).
Playtime and ambiguous-zero rules follow the separately proposed
[metrics contract](https://github.com/farisabujolban/lootern/blob/0933041e496da94e86693b14ff34e98503ec9be1/docs/design/metrics.md)
under #37 / [PR #47](https://github.com/farisabujolban/lootern/pull/47).
Unmatched AppIDs (#36) and ranking rules (#40) need their own decisions.

## Follow-up and revisit conditions

Once the source is adopted through PR review, update the index and report
and close #35. This recommendation does not implement an import.
No database has been loaded. Switching to March requires a verified mapping
and import plan, not just a filename change.

Revisit if Fronkon cannot be loaded in time for the demonstration, required queries
have inadequate usable coverage, or source access/licensing changes. If a later
approved choice replaces this one, preserve this record and link its successor.
