# ADR 001: Separate snapshot metrics from monthly player statistics

**Status:** Proposed — accepted by Faris on October 7, 2026; awaiting team approval.  
**Issue / review:** [#37](https://github.com/farisabujolban/lootern/issues/37) · [PR #47](https://github.com/farisabujolban/lootern/pull/47)

## Context

The original PlayerStats entity associates Month_year with playtime, estimated
owners, and peak concurrent players. Available catalog playtime and ownership
are snapshots, while the monthly source provides average and peak concurrent
players. Repeating snapshot values each month would imply unsupported history.
The publisher-ranking request also needs average concurrent players.

## Decision

Separate GameSnapshotMetrics from MonthlyPlayerStats, linked to Game by AppID.
Track source artifacts independently through SourceSnapshot. Store verified
playtime in minutes, ownership as numeric bounds, and unknown values as NULL
while preserving raw inputs. Derive changes only across adjacent calendar months.

The [metrics design](../design/metrics.md) is the specification for fields,
keys, ER relationships, constraints, time semantics, and source verification.
The [original ER diagram](../diagrams/README.md) remains the baseline.

## Alternatives considered

| Alternative | Benefit | Reason for choosing the proposed approach |
| --- | --- | --- |
| Put every metric in monthly PlayerStats | Fewer tables | Snapshot repetition implies monthly observations the sources do not supply. |
| Put snapshot values on Game | Simple for one fixed catalog | A separate metrics entity supports source/version provenance and multiple snapshots. |
| Use a generic metric/value table | Flexible additions | Typed columns make this project's constraints and common queries simpler. |
| Use raw zeros, ownership midpoints, and imported trend columns analytically | Convenient single values | Unknown zeros can bias results, midpoints hide uncertainty, and stored trends can disagree with underlying monthly values. |

## Consequences

Additional tables and joins separate measurement periods and preserve provenance.
Explicit units distinguish playtime from player counts; owner bounds retain
uncertainty, and derived trends avoid stale values. Conservative NULL handling
reduces coverage, so answers must report usable counts and limitations. Fronkon
zeros remain ambiguous despite verified units. Catalog adoption (#35), unmatched
AppIDs (#36), and ranking rules (#40) remain separate.

## Approval and future changes

Record team approval here before closing #37. If replaced, mark this ADR
superseded and link to its successor.
