# ADR 002: Use the March 2025 Steam catalog

Use Artemiloff's `games_march2025_cleaned.csv`, Kaggle version 2, as the
sole game catalog. FronkonGames JSON is excluded from the import and is not
a fallback. [Issue #35](https://github.com/farisabujolban/lootern/issues/35)
tracks the investigation; [the catalog import design](../design/catalog-import.md)
describes the work still needed to load the selected source.

## Context and decision drivers

The previously inspected 2019 catalog lacks Hades and the post-2020 releases
used by the [proposal's examples](../proposal.md#example-user-requests).
A replacement needs unique Steam AppIDs, discovery metadata, aggregate review
counts, and joins to monthly-player data.

The team prioritizes a manageable catalog and one source to support before
the planned October 23 database demonstration. March contains the example
titles and enough usable records for the core queries. Its higher metadata
completeness favors this priority; smaller coverage is an accepted tradeoff.
Using one source also avoids cross-catalog reconciliation and maintaining a
second importer.

## Alternatives and evidence

The October 7, 2026 full-file validation found:

| Measurement | March CSV, selected | Fronkon JSON, excluded |
| --- | ---: | ---: |
| Unique AppIDs | 89,618 | 143,395 |
| Games with tags | 72,746 (81.17%) | 83,380 (58.15%) |
| Games with nonzero positive+negative counts | 72,563 (80.97%) | 82,983 (57.87%) |
| Empty developer / publisher lists | 221 / 547 | 8,453 / 8,852 |
| Monthly-player AppIDs matched | 87/98 | 91/98 |

March has fewer records and a higher proportion of complete metadata.
Fronkon has more usable games in absolute terms, better player joins, and
native structured collections. March's CSV collections still need parsing;
this choice does not establish that its importer is easier or faster.
Neither PostgreSQL import has been benchmarked.

Keeping the familiar 2019 catalog would require changing the Hades and
post-2020 examples. Other inspected alternatives have gaps in tags, count
pairs, company mappings, or discovery coverage, as recorded below.

The earlier Fronkon-first recommendation was a proposal rather than an
implemented import. Its [comparison evidence](https://github.com/farisabujolban/lootern/tree/207c7c8e67b67e40a7abab5fc31fbf07e500f21f/docs/catalog-validation)
remains in Git history. The current [validation appendix](../catalog-validation/README.md)
covers the selected March source.

### Other inspected sources

These findings concern the inspected exports, not all releases of each source.
They preserve the alternatives assessment behind this decision.

| Source | Finding against the discovery/query needs |
| --- | --- |
| [FronkonGames JSON](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset), version 52 | Broader usable coverage and native collections, but more incomplete records. Excluded in favor of March; no fallback or combined import. |
| Nik Davis 2019 catalog | Smaller and familiar, but lacks Hades and post-2020 releases. Full inspection remains in [original inspection](https://github.com/farisabujolban/lootern/blob/0f0c7b205b25d33c659298deb84c66e5c1d7e54a/docs/dataset-inspection.md). |
| [Leinstay October 6 release](https://github.com/leinstay/steamdb/releases/tag/2026-10-06) | Explicit USD prices, but no separate positive/negative counts; tags cover 68,023 of 187,815 records, and company names need reconciliation. Full records inspected; 82/98 player AppIDs matched. |
| [VintageDon 2025 CSV release](https://zenodo.org/records/17266923) | Explicit currency and DLC application rows, but no tags, catalog-wide count pairs, or base-game edges. All 239,664 application-export rows inspected; full database not restored. |
| [Crawlora exports](https://github.com/Crawlora-org/steam-catalog-data) | Aggregates and a 200-record sample; popularity-selected coverage limits hidden-gem discovery. Bulk data untested. |

## Consequences and boundaries

Only March catalog records supply game metadata. Retain incomplete games for
queries they support and report usable coverage. March leaves 11 monthly-player
AppIDs and 533 observations unmatched. [ADR 011](011-unmatched-player-appids.md)
resolves #36 by excluding them from PostgreSQL while preserving the original CSV.

March has 16,872 empty tag collections and 17,055 zero review-count pairs.
Zero pairs do not establish that Steam has no reviews. Separate exported
review totals often disagree with positive+negative; do not impose equality
between those measurement families or divide by a zero denominator.

Currency, price semantics, per-record observation dates, application type,
and ambiguous metric zeros remain unresolved. The older catalog's GBP
provenance and Fronkon-specific verification do not establish March's semantics.
The metrics model is recorded in [ADR 001](001-metrics-model.md), DLC deferral
in [ADR 003](003-defer-dlc.md), and the price/review snapshot scope in
[its design](../design/price-review-comparison.md). Ranking rules remain
unresolved under #40. Catalog selection does not implement those contracts.

This decision does not implement a loader or finalize the relational schema.
Preserve raw data, verify mappings, and validate the first import under
[the import design](../design/catalog-import.md). Revisit if required queries
lack adequate coverage, March cannot be imported within delivery constraints,
or source access/licensing changes. A later replacement should preserve this
record and link its successor.
