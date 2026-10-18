# ER diagram comparison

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

Keys: snapshot `(GameID, source_snapshot_id)`; monthly `(GameID, month)`.
The monthly source reference is provenance only. Blue marks the metrics changes;
[the contract](../design/metrics.md) defines NULL, date, and quality rules.

Non-metrics entities and relationships are preserved except DLC, deferred under
[ADR 003](../decisions/003-defer-dlc.md). The original diagram stays unchanged.
These conceptual flowcharts preserve the original's unspecified cardinalities;
full relational schema work remains #23/#27.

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

This is the revised conceptual model with the metrics adjustment and the
accepted DLC deferral applied. Revision `0002_discovery_fields` adds an optional
Game description and many-to-many category relationships for discovery filters.
Revision `0003_lookup_ids` gives the four original lookups numeric keys; revision
`0004_review_source_fields` retains separate exported review totals and percentages.
The [relational mapping](schema-design.md) describes the current 15 tables.
Decision rationale: [ADR 001](../decisions/001-metrics-model.md).

```mermaid
%% Current conceptual ER diagram at application revision 0004.
%% Preserves non-metrics relationships except DLC, deferred under ADR 003.
%% Metrics replace PlayerStats; exact keys, types, and NULL rules are in design/metrics.md.
%% Underline = entity key; dashed underline = partial key relative to Game.
%% SnapshotRef is also a foreign key to SourceSnapshot; source lineage does not identify monthly rows.
flowchart TB
    Game[Game]
    Genre[Genre]
    Category[Category]
    Tag[Tag]
    Publisher[Publisher]
    Developer[Developer]
    Review[Review]
    GameSnapshotMetrics[GameSnapshotMetrics]
    MonthlyPlayerStats[MonthlyPlayerStats]
    SourceSnapshot[SourceSnapshot]

    GameID(["<u>GameID</u>"])
    Title([Title])
    ShortDescription([short_description])
    ReleaseDate([ReleaseDate])
    SupportedPlatforms(["Supported<br/>Platforms"])
    Price([Price])
    RequiredAge([RequiredAge])
    Game --- GameID
    Game --- Title
    Game --- ShortDescription
    Game --- ReleaseDate
    Game --- SupportedPlatforms
    Game --- Price
    Game --- RequiredAge

    GenreName([GenreName])
    CategoryName(["<u>CategoryName</u>"])
    TagName([TagName])
    PublisherName([PublisherName])
    DeveloperName([DeveloperName])
    GenreID(["<u>genre_id</u>"])
    Genre --- GenreID
    Genre --- GenreName
    Category --- CategoryName
    TagID(["<u>tag_id</u>"])
    Tag --- TagID
    Tag --- TagName
    PublisherID(["<u>publisher_id</u>"])
    Publisher --- PublisherID
    Publisher --- PublisherName
    DeveloperID(["<u>developer_id</u>"])
    Developer --- DeveloperID
    Developer --- DeveloperName

    PositiveReviewCount([PositiveReviewCount])
    NegativeReviewCount([NegativeReviewCount])
    TotalReviewCount(["total_review_count: count-pair sum"])
    ExportedReviewTotal([num_reviews_total])
    ExportedReviewPercentage([pct_pos_total])
    Review --- PositiveReviewCount
    Review --- NegativeReviewCount
    Review --- TotalReviewCount
    Review --- ExportedReviewTotal
    Review --- ExportedReviewPercentage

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
    HasCategory{HasCategory}
    HasTag{HasTag}
    HasPublishers{HasPublishers}
    HasDevelopers{HasDevelopers}
    HasReview{"Has Review"}
    HasSnapshotMetrics{HasSnapshotMetrics}
    HasMonthlyPlayerStats{HasMonthlyPlayerStats}
    SuppliesSnapshotMetrics{SuppliesSnapshotMetrics}
    SuppliesMonthlyPlayerStats{SuppliesMonthlyPlayerStats}

    Game --- HasGenre --- Genre
    Game --- HasCategory --- Category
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
    class Category,CategoryName,HasCategory,ShortDescription changed;
```

## Earlier team diagram

The [Draw.io source](Steam_ER_diagram.drawio) and [PNG export](Steam_ER_diagram.png)
preserve the earlier eleven-table proposal contributed with the original schema
mapping. They show numeric lookup IDs, PlayerStats, and DLC counts, but do not
describe the current schema. Use the Mermaid diagram above and the
[relational mapping](schema-design.md) for current implementation work.
