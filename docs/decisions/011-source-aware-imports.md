# ADR 011: Preserve source measurements through explicit, repeatable imports

Related decisions: [metrics separation](001-metrics-model.md),
[catalog selection](002-catalog-source.md), and [migration history](009-use-alembic-sql-migrations.md).
Implementation contract: [catalog import](../design/catalog-import.md).

## Context and drivers

The selected catalog supplies game metadata, review counts, tag votes, and
snapshot measurements. A file's identity does not establish its observation date.
Replacing measurements on each import loses their source context; treating a
previously seen file as permanently finished prevents correcting loader defects.
The application needs one clear catalog selection without building historical
metadata comparisons. Invalid or conflicting measurements must remain auditable
without appearing in normal analytical answers.

## Decision

Identify each source artifact by source name and SHA-256 content hash. Record
import attempts and processing versions separately. Preserve review and snapshot
metrics by game/artifact and tag membership/votes by game/tag/artifact. Select one
active catalog for application queries. Titles and other catalog metadata remain
current-state values with their supplying artifact recorded.

Serialize maintenance imports. An ordinary repeat of a successful artifact and
processing version is a no-op. Corrected processing requires an explicit rerun;
it must report conflicts rather than silently replace accepted measurements.
Keep one authoritative monthly measurement per game/month. Replacement requires
an explicit correction identifying the accepted source being replaced.

Keep incomplete review count pairs and conflicting measurements in maintenance
staging, including their original fields, provenance, and reason. Require both
counts in retained analytical review rows. Fatal required-field errors prevent
partial analytical loading; expected optional exclusions do not remove a game.
Staging and import journals are outside the application reader's access.

Exclude unmatched monthly AppIDs from PostgreSQL, preserve the original CSV,
and report exclusions. This follows the separately merged
[unmatched-AppID decision](https://github.com/farisabujolban/lootern/blob/ce810009e9e8d1a31e7515cc992b358a1842d764/docs/decisions/004-unmatched-player-appids.md).
It does not replace that policy or invent catalog games.

## Alternatives and rationale

| Alternative | Benefit | Reason for this choice |
| --- | --- | --- |
| Keep only current measurements | Fewer keys and simpler loading | Loses artifact-specific reviews and votes on later imports. |
| Version every metadata field and expose historical comparisons | Complete metadata history | Adds a feature and query rules not needed for one selected catalog. |
| Reject every incomplete record | Uniform all-or-nothing validation | Missing optional measurements would exclude usable games. |
| Silently accept the latest conflicting value | Easy reruns | Import order would decide correctness and hide corrections. |
| Permanently skip an imported file | Minimal import tracking | Cannot safely reprocess the same bytes after a mapping fix. |

Artifact-specific measurements plus current metadata preserve the evidence needed
now. Full metadata history becomes appropriate if historical comparisons become a
requirement. Multiple competing monthly sources would require revisiting its key
and analytical source-selection policy.

## Consequences and implementation boundary

Imports need a journal, staging, source-selection rules, and explicit recovery
operations. Queries must select a catalog artifact before joining its reviews,
tags, and snapshot metrics. Raw inputs remain immutable. Source definitions that
are not verified remain analytical NULL with a reason, reducing usable coverage.

Revision 0004 implements the supporting tables and views. Import commands,
reprocessing, and correction behavior remain deferred. A schema upgrade alone
does not establish a successful catalog load. The six optional discovery/display
fields remain deferred. Preserve applied revisions and evolve the schema through
successor migrations; the linked designs own contracts and acceptance checks.
