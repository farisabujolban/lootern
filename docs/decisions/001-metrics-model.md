# ADR 001: Separate snapshot metrics from monthly player statistics

Architecture Decision Record (ADR) 001 documents the proposed metrics model.

**Status:** Proposed — accepted by Faris on October 7, 2026; awaiting team approval.  
**Issue / review:** [#37](https://github.com/farisabujolban/lootern/issues/37) · [PR #47](https://github.com/farisabujolban/lootern/pull/47)

## Context and decision drivers

The original PlayerStats entity combines a month with playtime, owners, and
peak players. Catalog playtime and ownership describe a source snapshot;
the monthly source supplies average and peak concurrent players. Repeating
snapshot values each month would imply history the sources do not provide.

The [proposal's publisher query](../proposal.md#example-user-requests) needs
average concurrent players, distinct from average playtime. The drivers are
correct measurement periods and units, traceable sources, and honest handling
of unknown measurements.

## Proposed decision and rationale

Separate GameSnapshotMetrics from MonthlyPlayerStats, each linked to Game by
Steam AppID (game identifier). SourceSnapshot identifies the source artifact.
Store verified playtime in minutes, ownership as lower/upper bounds, and unknown
values as NULL while preserving raw inputs. Derive trends from adjacent months.

This structure follows the available evidence: [dataset inspection](../dataset-mapping.md#join-and-data-quality-findings)
found 5,271 monthly rows for 98 AppIDs, with no duplicate game/month pairs;
the [verified Fronkon mapping](../design/metrics.md#verified-fronkon-playtime-mapping)
distinguishes accumulated playtime from two-week values and shows that failures
can produce zero placeholders. Source-specific verification therefore precedes
loading, and a raw zero alone cannot establish a measured zero.

The [metrics design](../design/metrics.md) defines fields, keys, constraints,
import behavior, and proposed validation. The
[original/full proposed diagrams](../diagrams/README.md) show the conceptual change.

## Alternatives considered

| Alternative | Benefit | Tradeoff against correctness and provenance |
| --- | --- | --- |
| Keep all metrics in monthly PlayerStats | Fewer tables | Repeated snapshots imply unsupported monthly observations. |
| Put snapshot values on Game | Simple for one fixed catalog | Separate metrics support multiple artifacts and explicit provenance. |
| Use a generic metric/value table | Flexible new measurements | Typed columns simplify this project's constraints and common queries. |
| Analyze raw zeros, owner midpoints, and imported trends | Convenient single values | Unknown zeros bias comparisons; midpoints hide uncertainty; stored trends can disagree with monthly values. |

Snapshot columns on Game could suffice for a permanently fixed single catalog;
the proposed model instead keeps artifact identity explicit. A generic model
becomes more attractive if many additional metric types are required.

## Consequences and boundaries

Extra tables and joins preserve measurement periods, units, and source lineage.
Conservative NULL handling reduces usable coverage; answers must report usable
counts and limitations. Derived trends depend on adjacent observations and
cannot fill missing months.

Catalog adoption (#35), unmatched AppIDs (#36), and publisher ranking
period/weighting/coverage (#40) remain separate. This decision does not create
historical price/review data or change non-metrics entities.

## Approval and revisit conditions

Record team approval here and merge PR #47 before closing #37. Revisit the keys
if competing monthly sources must coexist, or the mapping if a new catalog has
different units/windows. Keep source verification current without silently
changing the approved model; replace a later accepted decision with a linked
successor ADR when its architectural choice changes.
