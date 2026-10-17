# ADR 001: Separate snapshot metrics from monthly player statistics

The initial metrics contract separates snapshot and monthly measurements.
Revision 0003 in the application-database branch implements its core tables; the
explicit loader follows the source-aware import contract. [ADR 011](011-source-aware-imports.md) extends import
retention and reprocessing without replacing this measurement model.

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

## Decision and rationale

Separate GameSnapshotMetrics from MonthlyPlayerStats, each linked to Game by
Steam AppID (game identifier). SourceSnapshot identifies the source artifact.
Store verified playtime in minutes, ownership as lower/upper bounds, and unknown
values as NULL while preserving raw inputs. Derive trends from adjacent months.

This structure follows the available evidence: [monthly-source inspection](../design/metrics.md#monthly-player-source-evidence)
found 5,271 monthly rows for 98 AppIDs, with no duplicate game/month pairs;
the historical [verified Fronkon mapping](../design/metrics.md#verified-fronkon-playtime-mapping)
distinguishes accumulated playtime from two-week values and shows that failures
can produce zero placeholders. Source-specific verification therefore precedes
loading, and a raw zero alone cannot establish a measured zero. March 2025 is
the sole selected catalog under [ADR 002](002-catalog-source.md); Fronkon is
excluded, and its verified mapping does not establish March semantics.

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

Catalog selection is recorded in [ADR 002](002-catalog-source.md). Unmatched
AppIDs (#36) and publisher ranking period/weighting/coverage (#40) remain separate. This decision does not create
historical price/review data or change non-metrics entities.

## Follow-up and revisit conditions

PR #47 records the initial contract for #37. Implementation and source-mapping
verification remain separate work. Revisit the keys
if competing monthly sources must coexist, or the mapping if a new catalog has
different units/windows. Keep source verification current without silently
changing the approved model; replace a later accepted decision with a linked
successor ADR when its architectural choice changes.
