# Steam Dataset Application - Project Proposal

**Course:** CSE 412 - Database Systems
**Project:** LLM-Agent-Powered Database Application
**Proposal date:** September 18, 2026
**Group members:** Arsene Babin, Diego Gayosso Hernandez, Faris Abujolban, Caden Foley
**Proposal presentation:** [YouTube demo](https://youtu.be/E3JzYQkC6EQ)

This document summarizes the substantive content of the submitted
`Proposal-Phase1 (1).pdf`, including its ER diagram. Template prompts are
omitted. The features and technologies below describe the proposal, not
completed implementation.

## Application and users

The application helps casual gamers decide what to play and helps analysts
and hobbyists explore trends in the Steam catalog, including pricing,
genre popularity, reviews, and player counts.

Users ask natural-language questions through a web interface. An LLM agent
identifies the request, selects database tools, retrieves results from
PostgreSQL, and synthesizes a readable answer. Multi-part questions can
require multiple tool calls and combined results.

Core functionality:

- Browse and filter games using metadata, genres, tags, prices, dates, and reviews.
- Compare games.
- Analyze catalog and player-count trends.
- Recommend similar games using shared genres and tags.

## Example user requests

1. Show all strategy games released after 2020 with over 90% positive reviews.
2. Which publisher has the highest average player count across its catalog?
3. Find games similar to Stardew Valley using shared tags and genres.
4. What is the best-rated free-to-play shooter?
5. Compare pricing and review trends for Hades and Hollow Knight.
6. Which developers have released the most DLC relative to their base games?

## Data model and ER design

| Object | Proposed attributes or role |
| --- | --- |
| Game | GameID / Steam AppID, title, release date, price, supported platforms, required age |
| Developer | Developer name; many-to-many relationship with Game |
| Publisher | Publisher name; many-to-many relationship with Game |
| Genre | Genre name; many-to-many relationship with Game |
| Tag | Tag name; many-to-many relationship with Game |
| Review | Positive and negative review counts associated with a game; total review count is derived |
| PlayerStats | Monthly statistics associated with a game: Month_year, average playtime, estimated owners, peak concurrent players; the narrative also mentions median playtime |
| DLC | Recursive relationship between a base Game and another Game representing its additional content |

Game is the central entity. A game can have multiple developers, publishers,
genres, and tags, and each of those can be associated with multiple games.

The diagram models Review and PlayerStats as weak entities dependent on
Game. Month_year distinguishes a game's player statistics over time.
TotalReviewCount is calculated from positive and negative counts. Both base
games and DLC are represented as games, linked through the HasDLC relationship.

The relational implementation must translate these relationships into
appropriate tables, keys, and constraints. The executable DDL belongs in
`../sql/schema.sql`; implementation decisions belong in `design.md`.

## Planned data sources

- [Steam Store Games (Clean Dataset)](https://www.kaggle.com/datasets/nikdavis/steam-store-games): described in the proposal as approximately 27,000 games with developers, publishers, platforms, genres, SteamSpy tags, review counts, playtime, and estimated owners.
- [Steam Games Dataset (2025)](https://www.kaggle.com/datasets/artermiloff/steam-games-dataset): optional larger catalog for expanded coverage.
- [Steam Player Data](https://www.kaggle.com/datasets/jackogozaly/steam-player-data): described in the proposal as monthly average and peak player counts for the top 100 games from 2012 through 2021, sourced from SteamCharts.
- [SteamCharts](https://steamcharts.com): secondary source for current or missing player-count history; not proposed for bulk loading.

These descriptions reflect the submitted proposal. Dataset availability,
columns, coverage, and joins have not yet been verified in this repository.

## Agent and database operations

Proposed flow:

```text
User request -> Agent -> Tool selection -> Tool execution -> PostgreSQL
PostgreSQL results -> Agent -> Natural-language answer -> User
```

The agent needs schema lookup, keyword and tag/genre search, multi-table
joins, aggregation and top-N ranking, shared-tag/genre similarity,
sorting, and range filtering.

### Proposed tools

| Tool | Inputs | Outputs and behavior |
| --- | --- | --- |
| `get_database_schema()` | None | Table and column structure used to construct queries |
| `search_games(keywords, filters)` | Keywords and structured filters | Matching game records; backend converts parameters into parameterized PostgreSQL queries |
| `execute_sql(query)` | SQL query string | Analytical query results; backend validates that the query is read-only before execution |

The proposal limits generated analytical SQL to validated read-only
operations. Application database access goes through the defined tools.

## Implementation plan

- Use PostgreSQL as the primary DBMS.
- Clean and transform the Steam Store Games and Steam Player Data datasets with Python and pandas, then load them according to the ER design.
- Build a simple web interface with Python.
- Connect the interface to the database through one LLM agent and its predefined tools.
- The agent-design section specifies LangChain. The implementation-plan section proposes Gemini Flash 2.5 using its free tier and a custom function-calling loop. The group still needs to clarify how those two orchestration descriptions fit together.

## Details to resolve during implementation

- Confirm actual dataset columns and coverage, including AppID mappings, DLC relationships, and monthly statistics.
- Distinguish playtime measurements from monthly player-count measurements when mapping PlayerStats.
- Determine whether additional historical data is needed for the example about pricing and review trends; the proposed diagram does not explicitly model price or review history.
- Resolve the LangChain/custom-loop choice and document the implemented approach.

These are implementation questions identified while summarizing the
proposal, rather than additional submitted requirements.
