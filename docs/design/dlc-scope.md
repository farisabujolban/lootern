# Design: Defer DLC relationships and analytics

**Audience:** Project contributors reviewing the scope change and implementing the database.

**Decision:** [ADR 003](../decisions/003-defer-dlc.md) · [Issue #38](https://github.com/farisabujolban/lootern/issues/38)

The proposed change removes downloadable-content (DLC) relationships and analytics from the current implementation and midterm demonstration. Removing `HasDLC` from the proposed entity–relationship (ER) diagram is the main model change. The later SQL schema, imports, demonstrations, and application scope must follow it.

Users retain the planned discovery, comparison, player-statistics, and genre/tag similarity functions, subject to their separately tracked data limits. DLC questions receive an explicit scope limitation rather than an unsupported ranking.

Navigation: [current state](#problem-and-current-state) · [requirements](#goals-and-requirements) · [model change](#model-change) · [data and request behavior](#data-and-query-behavior) · [risks](#risks-and-boundaries) · [delivery and validation](#delivery-and-validation) · [full diagram](#full-combined-proposed-diagram).

## Problem and current state

The [submitted proposal](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/docs/proposal.md) models base games and DLC through one `Game` entity with a recursive `HasDLC` relationship. It includes the example “Which developers have released the most DLC relative to their base games?”

[ADR 003's evidence](../decisions/003-defer-dlc.md#supporting-evidence-and-methods) explains why the available data cannot fulfill that promise: no exported child IDs or parent links, soundtrack inclusion and ambiguous zeros in `dlc_count`, and several source IDs resolving to one game. These findings constrain DLC analysis; the choice to prioritize other functions is the scope judgment recorded in the ADR.

At the inspected `main` revision, [schema.sql](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/sql/schema.sql), [seed.sql](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/sql/seed.sql), and [queries.sql](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/sql/queries.sql) are placeholders. The [design index](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/docs/design.md) states that the application and agent tools are not implemented. This is a planned initial-model change; no existing DLC table, endpoint, or live-data migration was identified.

PR #47 separately proposes a metrics model whose full diagram retains `HasDLC`. Deferral applies independently of that proposal. The final combined model must reflect the actual outcomes of both decisions.

## Goals and requirements

The goal is a coherent current scope: modeled relationships, analytical data, examples, and user-facing capabilities agree. The requirements below define the proposed implementation.

| ID | Requirement | Applies when |
| --- | --- | --- |
| R1 | Remove only `HasDLC` and its two role edges from the selected ER baseline. Preserve all unrelated model statements. | Model/documentation integration |
| R2 | Omit the DLC association or parent link from the relational implementation. Preserve other approved relationships and constraints. | Initial schema implementation |
| R3 | Exclude DLC relationships and counts from the analytical projection and seed data; preserve downloaded raw files. | Import/seed implementation |
| R4 | Remove the active DLC demonstration promise and SQL examples, and explain the submitted-scope change in the report. Preserve historical proposal/diagram. | Scope documentation and demonstrations |
| R5 | Advertise only supported capabilities. For DLC questions, return a scope limitation without invented rankings, zero-DLC conclusions, or silent count-based substitution. | Future application implementation |
| R6 | Keep DLC deferral separate from catalog, metrics, history, ranking, and agent-contract decisions. | Every stage |

**Non-goals:** collecting a DLC supplement, generating synthetic DLC links, adding an additional-content ranking, finalizing unrelated schema keys/types, or implementing the agent framework. No performance or availability target changes are proposed for this feature omission.

## Model change

`HasDLC` relates two roles of the same `Game` entity. Removing it preserves `Game`.

The focused diagram shows the relationship being deferred; the two Game boxes represent roles of one entity, not separate tables.

```mermaid
flowchart LR
    Base["Game: base-game role"] --- Relation{HasDLC}
    Relation --> Child["Game: DLC role"]
```

Remove exactly these three statements from the full model selected by the team:

```text
HasDLC{HasDLC}
HasDLC ==>|DLC| Game
Game ---|BaseGame| HasDLC
```

The [full diagram below](#full-combined-proposed-diagram) applies that removal to PR #47's proposed metrics model. Its metrics changes still depend on #37. If those changes are not adopted, apply the same removal to the original-model baseline. The original submitted diagram remains historical evidence.

### Relational mapping

During initial schema implementation, omit a `HasDLC` table, a DLC-parent foreign key, or an equivalent association. An empty table would preserve schema shape without supporting the deferred feature.

Other entities and relationships keep their approved constraints. Their physical names, keys, cardinalities, and types are determined under #23/#27 and the applicable designs, not this scope change.

The inspected schema requires no database drop or data deletion. If implementation has advanced before integration, inspect any DLC objects, dependencies, and stored records first. An already populated relationship would require a separately reviewed migration/recovery plan; this draft does not assume one exists.

## Data and query behavior

### Imports and seed data

The import projection excludes DLC counts and relationships while retaining downloaded inputs, including raw `dlc_count`. No new enrichment service or network collection is introduced. Seeds populate the approved current relationships without manufacturing child IDs from counts or inferring links from names.

The seed/import implementation is responsible for R3; the database implementer is responsible for R2. These responsibilities describe existing work areas rather than assigning people.

DLC deferral is not a classification rule. It does not establish that every source row is a distinct base game. Known DLC and soundtrack applications must not be promoted into base-game records to compensate for the missing relationship. Canonical identity and application-type checks remain catalog-import concerns under #35/#23.

### SQL demonstrations and examples

Remove the DLC-ratio request from active implementation examples and omit DLC SQL from `queries.sql`. The report explains its deferral while the submitted proposal retains the original example.

Other examples retain their separate coverage requirements. This change does not establish price/review histories under #39. A developer catalog-size query could be considered later but is not selected or required here; its identity and counting rules would still need validation.

### Future application behavior

When the agent is built, schema lookup, tool descriptions, prompts, and help text must reflect the active scope. They do not advertise DLC relationships or a count-based replacement.

A representative DLC-only request should behave as follows:

1. A user asks which developers have the most DLC relative to their base games.
2. The agent evaluates the request against the documented capabilities and actual schema, which has no DLC association or analytical DLC-count field.
3. The agent explains that DLC analysis is deferred and the database lacks the relationship data needed to answer it. It performs no DLC query or substitute ranking.
4. The database receives no write and no speculative DLC query. The user gets a scope limitation, not an empty-result claim that developers have zero DLC.

For a mixed request containing an independently supported game question and a DLC question, the future application may answer the supported part through its existing validated read-only tools, while labeling the DLC part as unsupported. The exact handling of compound requests remains #41/#42; success on one part must not be presented as an answer to the other.

If a generated query still references a missing DLC object, that failure is not evidence of zero DLC. SQL validation/error handling under #42 must keep failed queries distinct from valid empty results. The mechanism is not specified here; R5 defines the required outcome.

### Access and scope boundaries

This deferral introduces no new input collection, storage, public endpoint, credential, or privileged operation. Existing read-only SQL validation and restricted database-role work remain responsible for tool execution. An out-of-scope natural-language question must not create tables, trigger enrichment, or bypass those controls.

## Alternatives and rationale

The meaningful choice is between preserving the submitted DLC feature and reducing current scope. A verified supplement preserves real links but adds collection and validation. A counts-only query uses existing exports but changes the question and still requires identity and attribution rules. Synthetic records demonstrate database behavior rather than factual Steam analysis. An empty association preserves schema shape without an answerable feature.

Deferral fits the selected priority: implement supported core discovery and comparison functions first, accepting the loss of one submitted example and its recursive relationship demonstration. The choice could change if DLC becomes a core use case or a required course demonstration. Neither technical impossibility nor benchmarked effort is claimed. [ADR 003](../decisions/003-defer-dlc.md) retains the full comparison and evidence.

## Risks and boundaries

| Risk | Effect | Design response |
| --- | --- | --- |
| Course expects the submitted recursive relationship | The demonstration may omit required coverage | Resolve the course-scope question before finalizing the demonstration model. Reconsider the alternative if required. |
| Diagram, SQL, imports, and prompts disagree | Reviewers or users see capabilities the database cannot support | Trace each artifact to R1–R5 and verify them at their implementation stage. |
| Missing objects or empty results become “zero DLC” | The application makes unsupported factual claims | R5 requires an explicit scope limitation and separation of query failures from valid empty results. |
| Count and alias findings are treated as solved | Ordinary developer/game queries can still be biased | Keep catalog identity/type validation under #35/#23; deferral is not data certification. |
| The combined diagram is taken to adopt PR #47's metrics choice | An unrelated model change is adopted accidentally | R6 keeps metrics adoption separate and preserves the selected baseline. |

The evidence appendix records historical observations, including dataset freshness and type/identity limitations. Editing this design does not refresh or extend that evidence.

## Delivery and validation

### Stage 1: Align scope documentation

Resolve the course-scope question and integrate the ADR, this design, and the revised proposed model. Record the deviation in the design index, dataset mapping, and midterm report.

| Repository artifact | Integration requirement |
| --- | --- |
| `docs/decisions/003-defer-dlc.md` | Record the decision and rationale. |
| `docs/design/dlc-scope.md` | Record model, behavior, and acceptance criteria. |
| `docs/design.md` | Identify DLC as deferred and link the ADR/design. |
| Proposed ER source/comparison | Remove `HasDLC`; explain deferral independently of #37. |
| `docs/dataset-mapping.md` | Remove DLC links as a prerequisite for the active model; record the scope boundary. |
| `docs/midterm-report.md` | Explain the submitted-scope deviation and omit the active DLC promise. |

Where PR #47 claims preservation of every non-metrics relationship, later integration must explain the separate DLC deferral. Preserve its original baseline rather than silently changing the historical record.

After the scope revision is integrated, #38 can close as a resolved scope decision. This does not claim that the SQL or future application is implemented.

### Stage 2: Implement the initial database

The existing work under #23, #27, #24, #30, and #32 carries the revised model into DDL, data, queries, and the report. Apply R2–R4 and verify the implemented artifacts on a fresh PostgreSQL database when those tasks are ready. No standalone DLC deployment or production migration is planned for the inspected placeholder schema.

### Stage 3: Align the future application

The later agent/tool work under #41/#42 implements and verifies R5. It follows the existing application release process once one is defined. This is not a prerequisite for approving the database scope decision now.

### Requirement-to-verification mapping

| Requirement | Verification | Completion stage |
| --- | --- | --- |
| R1: exact model removal | Compare the selected baseline and draft: only `HasDLC` and its two role edges removed. | 1 |
| R2: relational omission | Inspect implemented DDL for no DLC association/parent link; verify other approved constraints. | 2 |
| R3: data projection | Inspect mappings and seeds; compare raw-file fingerprints; run schema and seeds in order on a fresh database. | 2 |
| R4: consistent examples/history | Inspect active examples/report; verify unchanged historical proposal/diagram and retained required SELECT/INSERT/UPDATE/DELETE demonstrations. | 1 for scope, 2 for executable demonstrations |
| R5: honest request behavior | Exercise DLC-only and supported-plus-DLC requests; verify explicit limitation, no fabricated ranking, and no false zero conclusion after query failure. | 3 |
| R6: independent decisions | Check that catalog, metrics, history, ranking, and agent choices remain separate decisions with their own validation obligations. | 1–3 |

**Obtained during drafting:** document-link and consistency checks, and an exact comparison of the combined diagram against the pinned #47 baseline. Markdown structure was checked; no rendered-layout assessment is claimed.

**Still proposed:** database execution and future agent behavior checks. No live schema migration, SQL demonstration, or agent test is reported as passed.

### Ownership and ongoing checks

Implementation responsibility stays with the owners of the associated database, report, and agent tasks. Named owners for this deferral integration have not been recorded and must be assigned through those tasks.

The principal regression signal is scope drift: reintroduced DLC objects, projections, active examples, or advertised capabilities. Check these artifacts when schema or prompt changes are reviewed. Future DLC-request checks belong with the application's capability tests. This feature omission does not justify a separate monitor, alert, service, or log stream; existing operational facilities can be used once the application is built.

### Recovery

Before acceptance, rejected scope edits can be reverted while preserving the original submitted artifacts. If course feedback requires DLC, stop treating the reduced demonstration scope as final and choose a supported alternative.

After acceptance, adding DLC requires a successor ADR and a data/schema design. Reinstating an empty relationship would not restore the feature. If a populated implementation appears before this design is applied, the separate migration review described above must address preservation and recovery of its records.

## Open questions and next decisions

- Do course expectations allow this documented revision? Resolve this before finalizing the demonstration model; the report template's instruction to explain changes is not specific instructor approval.
- Which metrics baseline is adopted under #37? Compose the final model only from the applicable decisions.
- Who owns the integration and later checks? Assign through the existing tasks; no owner is invented here.

All measurement evidence, methods, sources, and limitations remain in [ADR 003](../decisions/003-defer-dlc.md#supporting-evidence-and-methods). This design requires no separate research document or supporting review files.

## Full combined proposed diagram

This review diagram uses [PR #47's proposed metrics diagram at revision d8c76b1](https://github.com/farisabujolban/lootern/blob/d8c76b1c038813f253a09b32c7af735ead1b73bf/docs/diagrams/er-diagram-proposed.mmd) as its baseline and removes only `HasDLC` and its two role edges. All other model statements are preserved. The metrics choice remains separate under #37.

The original submitted ER model remains the historical baseline. If #37 is not adopted, apply the same three-line DLC removal to that baseline instead.

```mermaid
%% Full conceptual ER diagram: PR #47 metrics plus DLC deferral under ADR 003.
%% The metrics choice remains separate under issue #37.
%% Preserves the PR #47 baseline except for HasDLC and its two role edges.
%% No explicit cardinalities are invented.
%% Metrics replace PlayerStats; exact keys, types, and NULL rules are in design/metrics.md.
%% Underline = entity key; dashed underline = partial key relative to Game.
%% SnapshotRef is also a foreign key to SourceSnapshot; source lineage does not identify monthly rows.
flowchart TB
    Game[Game]
    Genre[Genre]
    Tag[Tag]
    Publisher[Publisher]
    Developer[Developer]
    Review[Review]
    GameSnapshotMetrics[GameSnapshotMetrics]
    MonthlyPlayerStats[MonthlyPlayerStats]
    SourceSnapshot[SourceSnapshot]

    GameID(["<u>GameID</u>"])
    Title([Title])
    ReleaseDate([ReleaseDate])
    SupportedPlatforms(["Supported<br/>Platforms"])
    Price([Price])
    RequiredAge([RequiredAge])
    Game --- GameID
    Game --- Title
    Game --- ReleaseDate
    Game --- SupportedPlatforms
    Game --- Price
    Game --- RequiredAge

    GenreName(["<u>GenreName</u>"])
    TagName(["<u>TagName</u>"])
    PublisherName(["<u>PublisherName</u>"])
    DeveloperName(["<u>DeveloperName</u>"])
    Genre --- GenreName
    Tag --- TagName
    Publisher --- PublisherName
    Developer --- DeveloperName

    PositiveReviewCount([PositiveReviewCount])
    NegativeReviewCount([NegativeReviewCount])
    TotalReviewCount([TotalReviewCount])
    Review --- PositiveReviewCount
    Review --- NegativeReviewCount
    Review --- TotalReviewCount

    Month_year(["<span style='border-bottom: 1px dashed'>month</span>"])
    AvgConcurrentPlayers([avg_concurrent_players])
    PeakConcurrentPlayers([peak_concurrent_players])
    MonthlySourceRef([source_snapshot_id])
    MonthlyPlayerStats --- Month_year
    MonthlyPlayerStats --- AvgConcurrentPlayers
    MonthlyPlayerStats --- PeakConcurrentPlayers
    MonthlyPlayerStats --- MonthlySourceRef

    SnapshotRef(["<span style='border-bottom: 1px dashed'>source_snapshot_id</span>"])
    AvgPlaytimeMinutes([average_playtime_minutes])
    MedianPlaytimeMinutes([median_playtime_minutes])
    OwnersLower([owners_lower])
    OwnersUpper([owners_upper])
    AveragePlaytimeQuality([average_playtime_quality])
    MedianPlaytimeQuality([median_playtime_quality])
    GameSnapshotMetrics --- SnapshotRef
    GameSnapshotMetrics --- AvgPlaytimeMinutes
    GameSnapshotMetrics --- MedianPlaytimeMinutes
    GameSnapshotMetrics --- OwnersLower
    GameSnapshotMetrics --- OwnersUpper
    GameSnapshotMetrics --- AveragePlaytimeQuality
    GameSnapshotMetrics --- MedianPlaytimeQuality

    SourceSnapshotID(["<u>source_snapshot_id</u>"])
    SourceName([source_name])
    SourceURL([source_url])
    DatasetVersion([dataset_version])
    FileSHA256([file_sha256])
    DownloadedAt([downloaded_at])
    ImportedAt([imported_at])
    ObservedAt(["observed_at<br/>nullable; only if known"])
    SourceSnapshot --- SourceSnapshotID
    SourceSnapshot --- SourceName
    SourceSnapshot --- SourceURL
    SourceSnapshot --- DatasetVersion
    SourceSnapshot --- FileSHA256
    SourceSnapshot --- DownloadedAt
    SourceSnapshot --- ImportedAt
    SourceSnapshot --- ObservedAt

    HasGenre{HasGenre}
    HasTag{HasTag}
    HasPublishers{HasPublishers}
    HasDevelopers{HasDevelopers}
    HasReview{"Has Review"}
    HasSnapshotMetrics{HasSnapshotMetrics}
    HasMonthlyPlayerStats{HasMonthlyPlayerStats}
    SuppliesSnapshotMetrics{SuppliesSnapshotMetrics}
    SuppliesMonthlyPlayerStats{SuppliesMonthlyPlayerStats}

    Game --- HasGenre --- Genre
    Game --- HasTag --- Tag
    Game --- HasPublishers --- Publisher
    Game --- HasDevelopers --- Developer
    Review === HasReview --> Game
    GameSnapshotMetrics === HasSnapshotMetrics --> Game
    MonthlyPlayerStats === HasMonthlyPlayerStats --> Game
    GameSnapshotMetrics --- SuppliesSnapshotMetrics --- SourceSnapshot
    MonthlyPlayerStats --- SuppliesMonthlyPlayerStats --- SourceSnapshot

    classDef weak fill:#111,color:#fff,stroke:#ddd,stroke-width:3px,outline:1px solid #ddd,outline-offset:4px;
    classDef derived stroke-dasharray:5 5;
    class Review,GameSnapshotMetrics,MonthlyPlayerStats,HasReview,HasSnapshotMetrics,HasMonthlyPlayerStats weak;
    classDef changed fill:#e8f0fe,color:#102a43,stroke:#2563eb,stroke-width:3px;
    class GameSnapshotMetrics,MonthlyPlayerStats,SourceSnapshot,HasSnapshotMetrics,HasMonthlyPlayerStats,SuppliesSnapshotMetrics,SuppliesMonthlyPlayerStats changed;
    class TotalReviewCount derived;
```
