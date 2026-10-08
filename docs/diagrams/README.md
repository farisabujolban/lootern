# ER diagram comparison

**Status:** Proposed changes awaiting team review in [PR #47](https://github.com/farisabujolban/lootern/pull/47).

Compare the [original](#original-diagram) with the [full proposed diagram](#full-proposed-diagram).
Mermaid source files: [original](er-diagram-original.mmd) and [proposed](er-diagram-proposed.mmd).

## What changes

| Original | Proposed | Reason |
| --- | --- | --- |
| PlayerStats combines month, playtime, owners, and peak players | GameSnapshotMetrics and MonthlyPlayerStats | Separate snapshot measurements from monthly observations |
| AvgPlayTime | Snapshot average/median playtime in minutes; monthly average concurrent players | Different quantities and measurement periods |
| EstimatedOwners | Snapshot owners_lower / owners_upper | Preserve the source's estimated interval |
| Month_year partial key | Monthly month partial key, giving (GameID, month) | Preserve game/month identity |
| No snapshot provenance entity | SourceSnapshot, linked to both metrics entities | Track source artifacts without inventing observation dates |

Snapshot metrics use (GameID, source_snapshot_id); monthly metrics use
(GameID, month). The snapshot source reference is a partial key relative to
Game, while the monthly source reference is provenance only and is not part
of its key. Blue entities and relationships mark the proposed metrics changes.
Playtime values and owner bounds may be NULL under the
[metrics contract](../design/metrics.md); date and quality rules are specified
there rather than encoded in every attribute label.

Game, Genre, Tag, Publisher, Developer, Review, and the recursive HasDLC
relationship are preserved from the original. DLC data availability remains
#38. These conceptual flowcharts do not introduce cardinalities absent from
the original transcription or finalize the full relational schema under #23/#27.

## Original diagram

The supplied Mermaid transcription is preserved unchanged. Its source comments
describe the approximations of Chen notation.

```mermaid
%% Transcription of the supplied image, before applying the suggestions.
%% Flowchart syntax preserves Chen entities, relationships, and attributes
%% without inventing the explicit cardinalities required by erDiagram syntax.
%% Underlined attributes = keys; Month_year has a dashed underline (partial key).
%% Double-outline styling approximates weak entities / identifying relationships.
%% Thick links reproduce the double participation lines in the image.
%% TotalReviewCount is drawn as a dashed oval (derived attribute).
flowchart TB
    Game[Game]
    Genre[Genre]
    Tag[Tag]
    Publisher[Publisher]
    Developer[Developer]
    Review[Review]
    PlayerStats[PlayerStats]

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

    Month_year(["<span style='border-bottom: 1px dashed'>Month_year</span>"])
    AvgPlayTime([AvgPlayTime])
    EstimatedOwners([EstimatedOwners])
    PeakConcurrentPlayer([PeakConcurrentPlayer])
    PlayerStats --- Month_year
    PlayerStats --- AvgPlayTime
    PlayerStats --- EstimatedOwners
    PlayerStats --- PeakConcurrentPlayer

    HasGenre{HasGenre}
    HasTag{HasTag}
    HasPublishers{HasPublishers}
    HasDevelopers{HasDevelopers}
    HasReview{"Has Review"}
    HasPlayerStats{HasPlayerStats}
    HasDLC{HasDLC}

    Game --- HasGenre --- Genre
    Game --- HasTag --- Tag
    Game --- HasPublishers --- Publisher
    Game --- HasDevelopers --- Developer
    Review === HasReview --> Game
    PlayerStats === HasPlayerStats --> Game
    HasDLC ==>|DLC| Game
    Game ---|BaseGame| HasDLC

    classDef weak fill:#111,color:#fff,stroke:#ddd,stroke-width:3px,outline:1px solid #ddd,outline-offset:4px;
    classDef derived stroke-dasharray:5 5;
    class Review,PlayerStats,HasReview,HasPlayerStats weak;
    class TotalReviewCount derived;
```

## Full proposed diagram

This is the complete original conceptual model with the proposed metrics
adjustment applied. Decision rationale: [ADR 001](../decisions/001-metrics-model.md).

```mermaid
%% Proposed full conceptual ER diagram for PR #47, pending team approval.
%% Preserves original non-metrics entities/relationships without inventing cardinalities.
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
    HasDLC{HasDLC}

    Game --- HasGenre --- Genre
    Game --- HasTag --- Tag
    Game --- HasPublishers --- Publisher
    Game --- HasDevelopers --- Developer
    Review === HasReview --> Game
    GameSnapshotMetrics === HasSnapshotMetrics --> Game
    MonthlyPlayerStats === HasMonthlyPlayerStats --> Game
    GameSnapshotMetrics --- SuppliesSnapshotMetrics --- SourceSnapshot
    MonthlyPlayerStats --- SuppliesMonthlyPlayerStats --- SourceSnapshot
    HasDLC ==>|DLC| Game
    Game ---|BaseGame| HasDLC

    classDef weak fill:#111,color:#fff,stroke:#ddd,stroke-width:3px,outline:1px solid #ddd,outline-offset:4px;
    classDef derived stroke-dasharray:5 5;
    class Review,GameSnapshotMetrics,MonthlyPlayerStats,HasReview,HasSnapshotMetrics,HasMonthlyPlayerStats weak;
    classDef changed fill:#e8f0fe,color:#102a43,stroke:#2563eb,stroke-width:3px;
    class GameSnapshotMetrics,MonthlyPlayerStats,SourceSnapshot,HasSnapshotMetrics,HasMonthlyPlayerStats,SuppliesSnapshotMetrics,SuppliesMonthlyPlayerStats changed;
    class TotalReviewCount derived;
```
