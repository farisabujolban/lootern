# Original ER diagram

This preserves the supplied Mermaid transcription before the proposed metrics
changes. The [original source](er-diagram-original.mmd) is committed unchanged.
The comments in that source describe its approximations of the original Chen
notation; this transcription does not establish additional cardinalities.

For comparison, see the [proposed metrics relationships and contract](../design.md#metrics-schema-contract--issue-37)
in PR #47. That diagram covers the metrics portion only; it is not a replacement
for the full ER diagram below.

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
