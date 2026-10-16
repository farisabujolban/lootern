# ADR 003: Defer DLC relationships and analytics from the current scope

**Status:** Accepted.

**Issue:** [#38](https://github.com/farisabujolban/lootern/issues/38)

**Design:** [DLC scope deferral](../design/dlc-scope.md)

**Evidence collected:** October 8, 2026 (America/Phoenix); this revision adds no new observations.

The decision sections explain the scope choice and tradeoffs. The [evidence appendix](#supporting-evidence-and-methods) retains the complete methods, measurements, examples, and source references. Review requires only this ADR and the design document.

## Context and decision drivers

Lootern's [core functions](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/docs/proposal.md#application-and-users) support game discovery, comparison, player-statistics analysis, and genre/tag similarity. Downloadable content (DLC) appears in one submitted example and the recursive `HasDLC` relationship; those core functions do not depend on it.

The [recorded evidence](#supporting-evidence-and-methods) establishes that neither catalog proposed in PR #46 exports child DLC IDs or parent links. Their `dlc_count` counts additional-content entries, including soundtracks in checked examples, and encodes absent lists as zero. Several Fronkon source IDs resolved to one game in the October 8 checks. These facts prevent counts alone from populating `HasDLC` or establishing a ranking of DLC created by developers.

The decisive driver is **scope priority**: focus on the core functions rather than collect and validate data for a secondary feature. That priority is a project judgment, not a measured user-preference finding. Available evidence defines the additional work and its correctness limits; it does not prove that DLC is intrinsically unimportant. Collection and implementation effort were not benchmarked.

## Decision

**Defer individual DLC relationships and DLC-focused analytics from the current implementation and database demonstration.**

Remove `HasDLC` and its two role edges from the proposed entity–relationship (ER) model. The later relational implementation omits the corresponding association, DLC-specific seed data, and the developer DLC-ranking example. The application identifies DLC questions as outside supported scope.

Preserve the original proposal, original ER diagram, and downloaded inputs as historical evidence. Raw `dlc_count` remains in those inputs but is excluded from the active analytical model and agent tools. No substitute additional-content ranking is selected.

This resolves #38 through the accepted scope revision, rather than acquisition of the missing links. The March 2025 catalog selection is recorded separately in [ADR 002](002-catalog-source.md); metrics (#37), historical data (#39), and other ranking definitions (#40) remain separate.

## Alternatives and rationale

The alternatives were compared by fidelity to the submitted DLC feature, evidence needed for real Steam answers, and fit with the chosen core-function priority. Effort judgments below describe requirements, not measured delivery estimates.

| Alternative | Scope it supports | Evidence or limitation | Why not selected now |
| --- | --- | --- | --- |
| Verified relationship supplement | Real individual relationships and `HasDLC` | Requires child IDs, types, parent links, identity checks, and defined coverage | Adds collection and validation for a secondary feature. |
| Aggregate query using `dlc_count` | A narrower additional-content statistic | Includes soundtracks; needs identity, zero-treatment, and attribution rules | Changes the question and adds a statistic outside the chosen priority. |
| Labeled synthetic relationships | Foreign-key and relationship-query demonstrations | Invented links cannot establish real developer behavior | Fits a database demonstration objective rather than factual DLC analysis. |
| Retain empty `HasDLC` | Submitted schema shape only | No populated relationships; empty results are not proof of no DLC | Leaves an unused relationship without restoring the feature. |

A supplement would win if real DLC relationships became core requirements. Current checks show selected child fields are obtainable, but a bounded sample cannot support a Steam-wide ranking or establish authorship without child-developer evidence.

The aggregate alternative remains viable if the narrower question is useful and its semantics are accepted. Synthetic records could fit a specifically required relationship demonstration, provided they are identified in data, reports, and results. These alternatives are not technically rejected; they lose under the chosen current priority.

## Consequences and boundaries

Deferral avoids DLC-specific collection and an unused relationship, allowing implementation to focus on supported functions. The tradeoff is reduced submitted-scope coverage: one example and the recursive relationship demonstration are omitted. The midterm report must explain this change from the submitted scope.

Removing `HasDLC` does not certify application types or canonical IDs in the remaining catalog. Those quality concerns still affect ordinary imports and developer counts.

At the inspected [repository revision](https://github.com/farisabujolban/lootern/tree/92c1fff74bc53f1cf8c7a3806a365fba706cc91f), schema, seed, and query files are placeholders. The planned effect is an omission during initial implementation, not a known live database migration. Implementation details and checks belong in the [design](../design/dlc-scope.md).

## Integration and revisit conditions

The scope documentation and revised proposed diagram are integrated, resolving
#38. The later production schema, import, query, and tool implementation remains
in its associated tasks; closing a scope decision does not establish that those
implementations passed validation. The separate synthetic fixture rehearses an
empty DLC-table removal as described in [the design](../design/dlc-scope.md#problem-and-current-state).

Revisit if DLC becomes important to discovery or comparison, practical verified data becomes available, or project requirements require coverage. Introducing DLC after this decision is accepted should use a successor ADR and explicit data/type/identity/coverage/attribution rules. Preserve this record's rationale when the choice changes.

## Supporting evidence and methods

This section records the evidence behind the decision without requiring a separate report or audit artifact. Methods and observations were collected on October 8, 2026; the later deferral choice reflects application priorities as well as those findings.

Navigation: [source versions](#source-versions-and-provenance) · [field meaning](#collection-semantics) · [full-file measurements](#full-file-measurements) · [Steam checks](#current-steam-response-checks) · [identity impact](#canonical-identity-and-ranking-impact) · [aggregation limits](#limits-of-a-developer-aggregate) · [reproduction](#reproduction-method) · [remaining uncertainty](#validation-boundaries).

### Source versions and provenance

At the October 8 investigation, the then-current [PR #46](https://github.com/farisabujolban/lootern/pull/46) proposal used FronkonGames `games.json` (Kaggle version 52) as primary and Artemiloff's March 2025 cleaned CSV (version 2) as fallback. The final selection in [ADR 002](002-catalog-source.md) uses March alone; the comparison below remains historical evidence. Both publishers identify the [Steam Games Scraper](https://github.com/FronkonGames/Steam-Games-Scraper) as a collection source. March additionally uses store-page scraping; its exact generator revision and cleaning implementation were not recovered.

The audit read every record in these specific downloaded dataset versions. “Fixed versions” here means copies identified by their contents, not technically locked files. SHA-256 fingerprints match the inputs documented in PR #46.

| Dataset | Audited filename | Size in bytes | Rows / unique source AppIDs |
| --- | --- | ---: | ---: |
| Fronkon, version 52 | `fronkon_games_2026.json` (downloaded as `games.json`) | 961,591,282 | 143,395 / 143,395 |
| March cleaned, version 2 | `games_march2025_cleaned.csv` | 468,641,107 | 89,618 / 89,618 |

| Input | SHA-256 |
| --- | --- |
| Fronkon JSON v52 | `4d759e57661a948bd1e302659bfd38443a736e5aa7e05e4587033ce53049b4ad` |
| March cleaned CSV v2 | `04d8df2778aaa8f8b575934b7072d55224d37a2ded23e8261583f0fcf668dfab` |

Version-specific inputs are available through [Fronkon's JSON download](https://www.kaggle.com/api/v1/datasets/download/fronkongames/steam-games-dataset/games.json?datasetVersionNumber=52) and [March's cleaned CSV download](https://www.kaggle.com/api/v1/datasets/download/artermiloff/steam-games-dataset/games_march2025_cleaned.csv?datasetVersionNumber=2). The [March author description](https://www.kaggle.com/datasets/artermiloff/steam-games-dataset) identifies its March 2025 snapshot; a dataset update or filename does not establish each record's observation time.

### Collection semantics

The inspected scraper revisions preceding the respective releases use the same assignment:

```python
game['dlc_count'] = len(app['dlc']) if 'dlc' in app else 0
```

Sources: [Fronkon revision a91bd6f, line 209](https://github.com/FronkonGames/Steam-Games-Scraper/blob/a91bd6f1f02e1946714a0ea17a173a6b9479a0a6/SteamGamesScraper.py#L195-L209) and [pre-March revision 6f0398a, line 196](https://github.com/FronkonGames/Steam-Games-Scraper/blob/6f0398a0d3037eb1e68f2347ebc5a5866e24ca26/SteamGamesScraper.py#L182-L196). These revisions support the semantic interpretation; they do not prove that every exported row was generated by those exact commits.

| Usable Steam response | Exported value | What is lost |
| --- | --- | --- |
| `dlc` list with entries | List length | Child IDs and their types |
| Empty `dlc` list | `0` | Distinction from an absent list |
| No `dlc` field | `0` | Distinction from an empty list |

**Supported interpretation:** “Number of entries reported in the source's Steam additional-content list at collection time; absent lists were encoded as zero.”

The inspected collection process has six relevant behaviors:

1. It requests Steam Store `api/appdetails`; this count does not come from SteamSpy.
2. It accepts returned applications of type `game`. Whole-request failures are discarded rather than automatically converted into stored count zeros. The zero fallback concerns a missing field inside a usable response.
3. It counts the list without checking each child's type, developer, price, availability, or uniqueness.
4. It exports the count and omits the list, preventing reconstruction of individual edges.
5. It stores results under the requested AppID rather than establishing canonical identity from the returned `steam_appid`.
6. Its ordinary collection path skips IDs already present in the dataset, so a distribution update does not establish that all records were refreshed.

The [collection loop](https://github.com/FronkonGames/Steam-Games-Scraper/blob/a91bd6f1f02e1946714a0ea17a173a6b9479a0a6/SteamGamesScraper.py#L394-L431) shows the requested-ID storage and existing-record behavior. *Canonical AppID* means the application ID Steam returns for a record, which may differ from the requested ID.

Neither export retains the raw Steam response or a per-record observation timestamp. A structurally valid integer therefore does not establish an exact count of gameplay expansions, purchased or owned DLC, DLC made by the base game's developer, distinct children across a developer's portfolio, or a current/lifetime total.

The Steamworks client SDK's `GetDLCCount` is a different method from this Store response. Its limits should not be transferred to the exported field.

### Full-file measurements

Relevant types, field missingness, source keys, developer normalization, distributions, and cross-file agreement were checked across every record. No raw input was modified, and no canonical mappings were applied during these measurements.

| Check | Fronkon v52 | March cleaned v2 |
| --- | ---: | ---: |
| DLC-related exported fields | `dlc_count` only | `dlc_count` only |
| Duplicate source AppID rows beyond the first | 0 | 0 |
| Blank, absent, invalid, fractional, or negative counts | 0 | 0 |
| Zero counts | 122,903 (85.71%) | 75,388 (84.12%) |
| Positive counts | 20,492 | 14,230 |
| No usable developer after name normalization | 8,454 | 221 |
| Multiple usable developers | 8,689 | 6,007 |
| Mean count | 0.4991 | 0.5956 |
| Median / mode / minimum | 0 / 0 / 0 | 0 / 0 / 0 |
| 95th / 99th percentile | 1 / 6 | 2 / 7 |
| Maximum | 3,703 | 3,427 |
| Share of count sum contributed by ten highest source rows | 17.50% | 19.94% |

Developer names were stripped of surrounding whitespace and deduplicated within each row for the analysis. March's string lists were parsed with `ast.literal_eval`, not evaluated as executable code. Blank members were omitted. Fronkon's no-usable-developer count includes one list with no nonblank member, explaining its difference from earlier empty-list counts.

**Distribution.** The table below contains the full binned data previously plotted. Percentages use all valid count rows, with the ranges inclusive at both ends.

| Reported count range | Fronkon rows | Fronkon % | March rows | March % |
| --- | --- | --- | --- | --- |
| 0 | 122,903 | 85.71% | 75,388 | 84.12% |
| 1 | 13,392 | 9.34% | 9,007 | 10.05% |
| 2-5 | 5,551 | 3.87% | 3,978 | 4.44% |
| 6-10 | 836 | 0.58% | 652 | 0.73% |
| 11-50 | 590 | 0.41% | 507 | 0.57% |
| 51-100 | 82 | 0.06% | 57 | 0.06% |
| >100 | 41 | 0.03% | 29 | 0.03% |

Most records have zero counts, while a small upper tail contains large values. Those values are plausible for content packs, songs, or virtual-tabletop products and were retained. Structural completeness does not resolve the empty-list/absent-list ambiguity.

**Subgroups.** Name-based playtest screening is a case-insensitive substring check, not an application-type classification. Fronkon has 8,144 playtest-named rows, including 8,143 zeros and one count of one. March has no such names in this file. The subgroup dimensions overlap: developer coverage, co-development, and name screening must not be added together as disjoint populations.

| Export | Subgroup | Rows | Zeros | Positive counts | Reported-count sum |
| --- | --- | --- | --- | --- | --- |
| Fronkon | Name contains playtest | 8,144 | 8,143 | 1 | 1 |
| Fronkon | Other names | 135,251 | 114,760 | 20,491 | 71,563 |
| Fronkon | No usable developer | 8,454 | 8,443 | 11 | 31 |
| Fronkon | At least one usable developer | 134,941 | 114,460 | 20,481 | 71,533 |
| Fronkon | Multiple usable developers | 8,689 | 7,040 | 1,649 | 8,332 |
| Fronkon | Zero or one usable developer | 134,706 | 115,863 | 18,843 | 63,232 |
| March | Other names | 89,618 | 75,388 | 14,230 | 53,375 |
| March | No usable developer | 221 | 213 | 8 | 28 |
| March | At least one usable developer | 89,397 | 75,175 | 14,222 | 53,347 |
| March | Multiple usable developers | 6,007 | 4,847 | 1,160 | 7,140 |
| March | Zero or one usable developer | 83,611 | 70,541 | 13,070 | 46,235 |

Including unverified playtests may change the base-game denominator. Missingness/type/key checks do not establish the correct population of distinct base games.

**Extreme records.** The following tables list each export's ten highest source rows, ordered by descending count and then AppID. They are source rows, not a validated list of ten distinct canonical games.

Fronkon:

| AppID | Application | Reported count | Listed developers | Release date |
| --- | --- | --- | --- | --- |
| 1,196,310 | Fantasy Grounds VTT | 3,703 | SmiteWorks USA, LLC | Nov 5, 2020 |
| 252,690 | Fantasy Grounds Classic | 2,006 | SmiteWorks USA, LLC | May 9, 2014 |
| 363,890 | RPG Maker MV | 1,066 | Gotcha Gotcha Games; KADOKAWA; Yoji Ojima | Oct 23, 2015 |
| 221,680 | Rocksmith® 2014 Edition REMASTERED LEARN & PLAY | 967 | Ubisoft - Osaka; Ubisoft - San Francisco | Dec 19, 2024 |
| 1,096,900 | RPG Maker MZ | 875 | Gotcha Gotcha Games; KADOKAWA; Yoji Ojima | Aug 27, 2020 |
| 24,010 | Train Simulator Classic | 782 | Dovetail Games | Sep 17, 2015 |
| 24,043 | Train Simulator Classic | 782 | Dovetail Games | Sep 17, 2015 |
| 24,049 | Train Simulator Classic | 782 | Dovetail Games | Sep 17, 2015 |
| 24,058 | Train Simulator Classic | 782 | Dovetail Games | Sep 17, 2015 |
| 24,085 | Train Simulator Classic | 782 | Dovetail Games | Sep 17, 2015 |

March cleaned:

| AppID | Application | Reported count | Listed developers | Release date |
| --- | --- | --- | --- | --- |
| 1,196,310 | Fantasy Grounds VTT | 3,427 | SmiteWorks USA, LLC | 2020-11-05 |
| 252,690 | Fantasy Grounds Classic | 2,004 | SmiteWorks USA, LLC | 2014-05-09 |
| 221,680 | Rocksmith® 2014 Edition REMASTERED LEARN & PLAY | 1,191 | Ubisoft - Osaka; Ubisoft - San Francisco | 2024-12-19 |
| 363,890 | RPG Maker MV | 954 | Gotcha Gotcha Games; KADOKAWA; Yoji Ojima | 2015-10-23 |
| 1,096,900 | RPG Maker MZ | 767 | Gotcha Gotcha Games; KADOKAWA; Yoji Ojima | 2020-08-27 |
| 24,010 | Train Simulator Classic 2024 | 765 | Dovetail Games | 2015-09-17 |
| 838,380 | DEAD OR ALIVE 6 | 461 | KOEI TECMO GAMES CO., LTD. | 2019-02-28 |
| 220,700 | RPG Maker VX Ace | 448 | Gotcha Gotcha Games; KADOKAWA; Yoji Ojima | 2012-12-10 |
| 1,784,570 | Trainz Railroad Simulator 2022 | 316 | N3V Games | 2022-05-30 |
| 1,904,160 | Trainz Plus | 311 | N3V Games | 2022-05-30 |

**Upper-tail sensitivity.** A diagnostic copy excluded counts strictly above each export's full-data 99th percentile:

| Diagnostic | Fronkon v52 | March cleaned v2 |
| --- | ---: | ---: |
| Threshold | 6 | 7 |
| Rows excluded | 1,294 | 891 |
| Remaining-row mean | 0.2099 | 0.2491 |
| Remaining-row median | 0 | 0 |

This demonstrates skew; it is not a recommended cleaning or trimming rule. All primary measurements retain the entire datasets.

**Cross-file agreement.** Of 88,828 shared source AppIDs, 87,527 have equal counts, 1,202 are higher in Fronkon, and 99 are lower in Fronkon. Different snapshots and unverified record freshness prevent interpreting a difference as a DLC release, removal, or data error. Rocksmith falls from 1,191 to 967, so the field is not safely interpreted as a cumulative lifetime total.

The selected base-game examples were:

| AppID | Application | March count | Fronkon count |
| --- | --- | --- | --- |
| 24,010 | Train Simulator Classic | 765 | 782 |
| 221,680 | Rocksmith® 2014 Edition REMASTERED LEARN & PLAY | 1,191 | 967 |
| 255,710 | Cities: Skylines | 65 | 72 |
| 268,910 | Cuphead | 3 | 3 |
| 286,160 | Tabletop Simulator | 42 | 43 |
| 367,520 | Hollow Knight | 2 | 2 |
| 413,150 | Stardew Valley | 1 | 1 |
| 1,145,360 | Hades | 1 | 1 |
| 1,286,830 | STAR WARS™: The Old Republic™ | 2 | 4 |

The fifteen largest absolute count differences were:

| AppID | Application | March count | Fronkon count | Fronkon minus March |
| --- | --- | --- | --- | --- |
| 1,196,310 | Fantasy Grounds VTT | 3,427 | 3,703 | 276 |
| 221,680 | Rocksmith® 2014 Edition REMASTERED LEARN & PLAY | 1,191 | 967 | -224 |
| 2,246,340 | Monster Hunter Wilds | 23 | 190 | 167 |
| 363,890 | RPG Maker MV | 954 | 1,066 | 112 |
| 1,096,900 | RPG Maker MZ | 767 | 875 | 108 |
| 1,896,840 | Sexy Furry | 0 | 83 | 83 |
| 1,333,350 | Angel Legion | 234 | 314 | 80 |
| 204,300 | Awesomenauts | 1 | 79 | 78 |
| 3,504,320 | How to Count to 100 | 0 | 60 | 60 |
| 1,046,650 | Hentai Pair | 0 | 49 | 49 |
| 3,241,030 | Hack and Slash Fury | 42 | 0 | -42 |
| 2,073,250 | Rift of the NecroDancer | 2 | 44 | 42 |
| 443,110 | Armored Warfare | 45 | 4 | -41 |
| 2,776,670 | Atchmo | 16 | 53 | 37 |
| 3,071,670 | Pixel Cross Stitch Color by Number | 31 | 64 | 33 |

### Current Steam response checks

Nineteen public application responses were checked on October 8, 2026 at approximately 8:17 p.m. America/Phoenix (October 9, 03:17:13.804057–03:17:14.908769 UTC). Requests used `cc=us` and `l=english`; all nineteen returned `success=true`. They test contemporary behavior only and do not reconstruct historical responses or validate every dataset record.

Each linked requested AppID below opens the corresponding public endpoint. Its future contents may differ from the dated observations recorded here. “Absent list” means the response omitted `dlc`; it is not a measured zero.

| Requested AppID / source | Returned AppID | Name | Type | Listed content count | Parent AppID |
| --- | --- | --- | --- | --- | --- |
| [413150](https://store.steampowered.com/api/appdetails?appids=413150&cc=us&l=english) | 413,150 | Stardew Valley | `game` | 1 | — |
| [367520](https://store.steampowered.com/api/appdetails?appids=367520&cc=us&l=english) | 367,520 | Hollow Knight | `game` | 2 | — |
| [268910](https://store.steampowered.com/api/appdetails?appids=268910&cc=us&l=english) | 268,910 | Cuphead | `game` | 3 | — |
| [255710](https://store.steampowered.com/api/appdetails?appids=255710&cc=us&l=english) | 255,710 | Cities: Skylines | `game` | 79 | — |
| [24010](https://store.steampowered.com/api/appdetails?appids=24010&cc=us&l=english) | 24,010 | Train Simulator Classic | `game` | 792 | — |
| [221680](https://store.steampowered.com/api/appdetails?appids=221680&cc=us&l=english) | 221,680 | Rocksmith® 2014 Edition REMASTERED LEARN & PLAY | `game` | 778 | — |
| [286160](https://store.steampowered.com/api/appdetails?appids=286160&cc=us&l=english) | 286,160 | Tabletop Simulator | `game` | 43 | — |
| [24043](https://store.steampowered.com/api/appdetails?appids=24043&cc=us&l=english) | 24,010 | Train Simulator Classic | `game` | 792 | — |
| [24049](https://store.steampowered.com/api/appdetails?appids=24049&cc=us&l=english) | 24,010 | Train Simulator Classic | `game` | 792 | — |
| [24058](https://store.steampowered.com/api/appdetails?appids=24058&cc=us&l=english) | 24,010 | Train Simulator Classic | `game` | 792 | — |
| [24085](https://store.steampowered.com/api/appdetails?appids=24085&cc=us&l=english) | 24,010 | Train Simulator Classic | `game` | 792 | — |
| [440820](https://store.steampowered.com/api/appdetails?appids=440820&cc=us&l=english) | 440,820 | Stardew Valley Soundtrack | `music` | Absent list | 413150 |
| [598190](https://store.steampowered.com/api/appdetails?appids=598190&cc=us&l=english) | 598,190 | Hollow Knight - Official Soundtrack | `music` | Absent list | 367520 |
| [916000](https://store.steampowered.com/api/appdetails?appids=916000&cc=us&l=english) | 916,000 | Hollow Knight - Gods & Nightmares | `music` | Absent list | 367520 |
| [1117850](https://store.steampowered.com/api/appdetails?appids=1117850&cc=us&l=english) | 1,117,850 | Cuphead - The Delicious Last Course | `dlc` | Absent list | 268910 |
| [704710](https://store.steampowered.com/api/appdetails?appids=704710&cc=us&l=english) | 704,710 | Cuphead - Official Soundtrack | `music` | Absent list | 268910 |
| [2072990](https://store.steampowered.com/api/appdetails?appids=2072990&cc=us&l=english) | 2,072,990 | Cuphead DLC - Official Soundtrack | `music` | Absent list | 268910 |
| [352320](https://store.steampowered.com/api/appdetails?appids=352320&cc=us&l=english) | 352,320 | Cakewalk Expansion Pack - Bass | `dlc` | Absent list | 352280 |
| [220200](https://store.steampowered.com/api/appdetails?appids=220200&cc=us&l=english) | 220,200 | Kerbal Space Program | `game` | 2 | — |

**Soundtrack evidence.** The following parent lists demonstrate why the count cannot be interpreted as gameplay DLC alone:

| Parent | Count in both exports and the checked response | Checked child applications |
| --- | ---: | --- |
| Stardew Valley (`413150`) | 1 | `440820`: Stardew Valley Soundtrack, type `music` |
| Hollow Knight (`367520`) | 2 | `598190`: Official Soundtrack; `916000`: Gods & Nightmares; both type `music` |
| Cuphead (`268910`) | 3 | `1117850`: The Delicious Last Course, type `dlc`; `704710` and `2072990`: soundtracks, type `music` |

All six checked children include a `fullgame.appid` matching the listed parent. The frozen counts agree with the checked list lengths, but the exports do not preserve historical child types. These observations support an additional-content interpretation, not a historical gameplay-DLC total. [Steamworks soundtrack documentation](https://partner.steamgames.com/doc/store/application/soundtrackapp?language=english) distinguishes soundtrack applications and describes converting former DLC to soundtracks.

The checked developer fields were ConcernedApe for Stardew Valley and its soundtrack, Team Cherry for Hollow Knight and both soundtracks, and Studio MDHR Entertainment Inc. for Cuphead, its gameplay DLC, and soundtrack `2072990`. Soundtrack `704710` instead lists StudioMDHR Entertainment Inc., without the space. This observed spelling difference is not a company-identity reconciliation rule.

The other checked base-game responses list Colossal Order (Cities: Skylines), Dovetail Games (Train Simulator), Ubisoft - San Francisco and Ubisoft - Osaka (Rocksmith), Berserk Games (Tabletop Simulator), and Squad (Kerbal Space Program). Cakewalk Expansion Pack - Bass lists Digital Sound Factory and parent `352280`; its parent was not checked in this set. These fields do not establish catalog-wide authorship.

### Canonical identity and ranking impact

Fronkon contains Train Simulator under five source IDs: `24010`, `24043`, `24049`, `24058`, and `24085`. Each row has the same title, Dovetail Games developer, September 17, 2015 release date, and count of 782.

All five checked requests return `steam_appid=24010`, type `game`, and the same 792-entry list. That establishes their current resolution to one canonical game, not historical identity or mappings for the rest of the catalog.

| Aggregation | Source rows | Reported-count sum | Count per row |
| --- | ---: | ---: | ---: |
| Five stored Train Simulator records | 5 | 3,910 | 782 |
| Those records treated as one canonical game | 1 | 782 | 782 |
| Dovetail Games: preliminary full-file aggregation | 25 | 4,617 | 184.68 |
| Dovetail Games: collapse only the four extra records | 21 | 1,489 | 70.90 |

The collapsed rows are illustrative sensitivity calculations, not applied cleanup or validated rankings. Collapsing the four extra records subtracts `4 × 782` from the numerator and four records from the denominator.

For context, the preliminary developer aggregates below used full attribution to each normalized listed developer and still counted distinct source IDs as separate records. They illustrate the output of an unsafe ranking method; they are not factual rankings of DLC authors. Changing a minimum portfolio threshold changes these examples but does not resolve type, identity, or authorship.

Fronkon, ten highest unvalidated ratios:

| Base-game developer | Source rows | Reported-count sum | Count per source row |
| --- | --- | --- | --- |
| SmiteWorks USA, LLC | 3 | 5,709 | 1903.0000 |
| Ubisoft - Osaka | 1 | 967 | 967.0000 |
| Ubisoft - San Francisco | 2 | 967 | 483.5000 |
| Yoji Ojima | 7 | 2,389 | 341.2857 |
| Beat Games | 1 | 261 | 261.0000 |
| Dovetail Games | 25 | 4,617 | 184.6800 |
| KOMODO | 1 | 181 | 181.0000 |
| Eagle Dynamics SA | 1 | 167 | 167.0000 |
| Shanghai SilverMoon Network Technology Co.Ltd | 2 | 314 | 157.0000 |
| KADOKAWA | 20 | 2,433 | 121.6500 |

March, ten highest unvalidated ratios:

| Base-game developer | Source rows | Reported-count sum | Count per source row |
| --- | --- | --- | --- |
| SmiteWorks USA, LLC | 3 | 5,431 | 1810.3333 |
| Ubisoft - Osaka | 1 | 1,191 | 1191.0000 |
| Ubisoft - San Francisco | 2 | 1,191 | 595.5000 |
| Yoji Ojima | 7 | 2,169 | 309.8571 |
| Beat Games | 1 | 244 | 244.0000 |
| KOMODO | 1 | 181 | 181.0000 |
| Eagle Dynamics SA | 1 | 159 | 159.0000 |
| KADOKAWA | 17 | 2,204 | 129.6471 |
| N3V Games | 8 | 1,007 | 125.8750 |
| Microsoft Game Studios | 2 | 234 | 117.0000 |

Fronkon, restricting to developers with at least five source rows:

| Base-game developer | Source rows | Reported-count sum | Count per source row |
| --- | --- | --- | --- |
| Yoji Ojima | 7 | 2,389 | 341.2857 |
| Dovetail Games | 25 | 4,617 | 184.6800 |
| KADOKAWA | 20 | 2,433 | 121.6500 |
| N3V Games | 11 | 1,007 | 91.5455 |
| TigerQiuQiu | 31 | 2,203 | 71.0645 |
| Gotcha Gotcha Games | 37 | 2,454 | 66.3243 |
| YUKE'S | 5 | 149 | 29.8000 |
| Maxis | 5 | 129 | 25.8000 |
| Tamsoft | 11 | 255 | 23.1818 |
| 1C Game Studios | 5 | 101 | 20.2000 |

March, restricting to developers with at least five source rows:

| Base-game developer | Source rows | Reported-count sum | Count per source row |
| --- | --- | --- | --- |
| Yoji Ojima | 7 | 2,169 | 309.8571 |
| KADOKAWA | 17 | 2,204 | 129.6471 |
| N3V Games | 8 | 1,007 | 125.8750 |
| Dovetail Games | 11 | 1,150 | 104.5455 |
| Gotcha Gotcha Games | 32 | 2,222 | 69.4375 |
| TigerQiuQiu | 24 | 1,604 | 66.8333 |
| Tamsoft | 9 | 245 | 27.2222 |
| CAPCOM Co., Ltd. | 39 | 845 | 21.6667 |
| TAITO CORP. | 5 | 103 | 20.6000 |
| PH3 GmbH | 6 | 121 | 20.1667 |

Unique source keys do not guarantee distinct base games. Repeated titles alone are also insufficient evidence for merging. A future import should verify canonical IDs, retain the source IDs and evidence, and quarantine conflicts. These concerns remain relevant to ordinary catalog import under #35/#23 even though DLC is deferred.

### Limits of a developer aggregate

Grouping counts by the base game's listed developer measures content associated with that developer's games. It does not establish who made the child content. Summing per-game counts also does not establish distinct child totals across a portfolio; shared children cannot be deduplicated without their IDs.

A technically viable alternative question would be: “Which developers' verified catalog base games have the highest average source-reported additional-content count?” Under full attribution to each base-game developer, its candidate formula is:

```text
SUM(reported_dlc_count) / COUNT(DISTINCT canonical_base_game_id)
```

It requires one count per canonical game and source snapshot before aggregation. Applying `COUNT(DISTINCT ...)` only to the denominator would leave duplicate contributions in the numerator.

That alternative would require all of the following:

1. Explicitly accept soundtrack and other listed-content inclusion, or obtain child records to filter by type.
2. Verify canonical base-game identity and exclude aliases or uncertain application types in the queried population.
3. Include raw-zero rows when computing average reported count and disclose that zero combines absent and empty lists. Dropping zeros answers a different question: the average among games with positive counts.
4. Choose full or fractional credit for co-developed games and apply the attribution consistently to numerator and denominator. Base-game association is not proof of child authorship.
5. Preserve raw counts and provenance, disclose eligible/omitted/unverified records and any minimum portfolio threshold, and align ranking definitions with #40.
6. Avoid claiming distinct child totals or expanding aggregate counts into invented child IDs and `HasDLC` records.

These conditions describe the unselected alternative, not requirements to implement it under this ADR. A supplement could support real individual relationships within verified coverage; synthetic records could demonstrate database constraints; neither is necessary for the chosen deferral.

### Reproduction method

The audit used Python 3.12 and standard-library parsing and calculations. The following procedure records the checks without depending on repository audit scripts or separate result files:

1. Obtain the two version-specific inputs linked above and verify their byte sizes and SHA-256 fingerprints.
2. Read Fronkon as an AppID-keyed JSON object and March through `csv.DictReader` with UTF-8 BOM handling. The original JSON read was streamed to bound buffering; parsing the whole file is equivalent if memory permits.
3. Count rows and source AppIDs. Check `dlc_count` for absence/blanks, booleans, invalid integer syntax, fractional values, and negatives. The original valid-value condition was `not isinstance(value, bool)`, `str(value) == str(int(value))`, and `int(value) >= 0`; all records passed.
4. Normalize developer lists with safe literal parsing for March, whitespace stripping, omission of blank members, and per-row deduplication. Count developer-coverage and co-development groups. Screen names with `"playtest" in name.casefold()` without converting that signal into verified type.
5. Form a frequency distribution of valid counts; compute mean, median, mode, min/max, the stated bins, and 95th/99th percentiles. For sorted values `x`, quantile position is `(len(x) - 1) * p`, with linear interpolation between the floor and ceiling positions.
6. Sort source rows by `(-dlc_count, appid)` for the top ten. Divide their count sum by the full sum for the reported concentration. Exclude only values strictly above the full-data 99th percentile on a diagnostic copy, and recompute its mean and median.
7. Join the files by source AppID, compare counts, and order mismatches by descending absolute difference. For exploratory developer aggregates, credit each normalized developer with one source row and that row's entire count; divide its sum by its row count and sort by descending ratio, then developer name. The at-least-five-row variant is diagnostic, not a selected ranking policy.
8. Reproduce the illustrative alias calculation using the recorded Fronkon values. Validate a candidate canonical mapping before applying it to any import.
9. For current semantic checks, call `https://store.steampowered.com/api/appdetails` with the nineteen requested IDs in the response table, `cc=us`, and `l=english`. Examine `success`, `steam_appid`, `type`, `developers`, presence and length of `dlc`, and `fullgame`. For the three soundtrack examples, compare the parent lists with the six child IDs and parent links shown above.

Rerunning public requests can produce different contemporary answers. It cannot reproduce an earlier Steam state without historical responses. The dated observations are retained directly in this ADR; the dataset fingerprints establish which files underpin the full-file measurements.

### Validation boundaries

**Completed:** full-file count/structure/key checks, developer normalization and subgroup counts, distributions and diagnostic sensitivity, cross-file comparison, inspection of the stated scraper revisions, and nineteen current public-response checks.

**Not established:** exact generator versions and March cleaning history; per-record observation freshness; historical child types and canonical identity; exhaustive Store coverage for delisted, regional, hidden, or upcoming items; complete catalog application classification; verified canonical mappings for all rows; child authorship and unique portfolio-wide DLC totals.

No trimming, canonical merge, database population, or application implementation was performed to obtain this evidence. Deferral avoids building the DLC feature for the current scope; it does not repair or certify the underlying catalog.
