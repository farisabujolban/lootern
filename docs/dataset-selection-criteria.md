# Dataset selection against the Lootern proposal

Research date: October 7, 2026. Recommendation for group review; not yet an
agreed source choice. This comparison supersedes the earlier recommendation
to use the March 2025 cleaned catalog as the primary source.

## Criteria and decision rule

The [submitted proposal](proposal.md) defines a Steam discovery application
with search, comparisons, shared-tag/genre recommendations, and player
statistics. The October 23 midterm requires relational DDL, seed INSERTs,
queries, and a reproducible console demonstration. Accordingly, use these
criteria in priority order:

| Priority | Criterion | What passes / how to measure |
| --- | --- | --- |
| Required | Relational identifiers and metadata | Stable Steam AppIDs, titles, release dates, age/platform data, and recoverable developer/publisher relationships. Check uniqueness and representation; a larger advertised row count is not sufficient. |
| Required | Search, ratings, and recommendations | Actual genres and community tags; aggregate positive/negative counts usable without inventing values. Check missing collections, nonzero count pairs, and the proposed examples. |
| Required | Example coverage | Hades, Hollow Knight, Stardew Valley, and nonempty post-2020 Strategy results above 90% positive. Evaluate dates, exact genre membership, and consistent review numerators/denominators. |
| Required | Reproducible access | Downloadable records, an identifiable release, source documentation, and an explicit license. Keep file hashes and unchanged inputs. |
| High | Effective coverage and quality | Count records with usable metadata, tags, and reviews after distinguishing incomplete data, playtests, and future releases. Preserve missing values rather than calling them measured zeros. |
| High | Player-data compatibility | Join the existing monthly dataset by AppID. Measure matched IDs and rows; also disclose the effect of narrower analysis subsets. |
| High | Price and temporal meaning | Prefer explicit currency, price semantics, observation dates, and genuine dated observations. Release year, recent-review summaries, and record-update timestamps are not historical price/review series. |
| High | DLC relationships | Prefer actual DLC AppIDs linked to base-game AppIDs. A DLC count or the presence of DLC application rows does not establish the relationship. |
| Practical | Midterm effort and future use | Prefer manageable offline ingestion into our own schema, preserved lists, and broad discovery coverage. Additional databases, embeddings, service accounts, and live collection should earn their complexity through required functionality. |

First exclude sources that cannot independently support the required catalog
functions. Among the remaining candidates, prioritize usable coverage and
player joins, then provenance and processing effort. Treat historical and DLC
coverage as explicit gaps if no suitable single catalog supplies them. These
priorities are project-specific judgments, not universal dataset quality scores.

## Recommendation

**Primary: FronkonGames' `games.json`, distributed in Kaggle dataset version 52.**
[Dataset](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset).
The version metadata records an October 2, 2026 update; downloaded October 7.
This identifies the distributed release, not a verified observation date for
every record. The source describes Steam/SteamSpy collection and lists MIT.

Full inspection found 143,395 unique AppIDs. JSON preserves developer and
publisher lists, genres, and tag structures without the current CSV's malformed
`DiscountDLC count` header or its flattened comma-separated company names.
All three example titles are present, and the count-pair Strategy query has
3,574 matches. Its raw AppID join covers 91 of 98 monthly-player games and
5,094 of 5,271 monthly rows. This is the best verified primary-catalog fit
among the candidates reviewed, not a claim that it supports every proposal task.

**Fallback: Artemiloff's March 2025 cleaned catalog.** It is smaller, has higher
field completeness as a fraction of rows, and remains a reasonable option if
the group prioritizes minimal cleaning effort over additional usable coverage.
Its initial recommendation was based on a narrower source comparison.

## Measured comparison

Exact records, columns, hashes, examples, and measurements are in
[catalog-comparison-profile.json](catalog-comparison-profile.json).

| Candidate | Actual downloaded coverage | Monthly AppID matches | Primary-catalog assessment |
| --- | --- | ---: | --- |
| FronkonGames version 52 JSON | 143,395 unique AppIDs; 83,380 have tags | 91/98 | Best overall fit after filtering and missing-value handling; preserves structured relationships |
| Artemiloff March 2025 cleaned CSV | 89,618 unique AppIDs; 72,746 have tags | 87/98 | Best fallback; fewer usable records and older coverage |
| Nik Davis 2019 CSV | 27,075 unique AppIDs | 60/98 | Fails the original post-2020/Hades examples; usable only with scope changes |
| Leinstay October 6 JSON release | 190,125 records, including 187,815 Steam AppIDs; 68,023 Steam records have tags | 82/98 | Explicit USD fields, but no positive/negative count pair; cross-source merged company names and large gaps require reconciliation |
| VintageDon 2025 CSV package | 239,664 applications, including 150,279 game-typed rows and 53,792 DLC-typed rows | 92/98 across all application IDs | Strong supplemental metadata candidate; export lacks tags and catalog-wide positive/negative counts; not a drop-in primary catalog |
| Crawlora State of Steam 2026 export | Repository provides aggregates and 200 sample records, rather than the full advertised game-level universe | Not measured | Popularity-selected universe is poorly suited to hidden-gem discovery; public file export insufficient as primary catalog |

Leinstay source: [release and schema](https://github.com/leinstay/steamdb).
VintageDon source: [CSV package release](https://zenodo.org/records/17266923) and
[dataset card](https://github.com/vintagedon/steam-dataset-2025/blob/main/steam-dataset-2025-v1/DATASET_CARD.md).
Crawlora source: [published exports](https://github.com/Crawlora-org/steam-catalog-data).

The completeness benchmark uses the same rule for Fronkon and Artemiloff:
nonempty title/developer/publisher/genre/tag data, nonzero positive+negative
counts, a parsed release date on or before October 7, 2026, and no `playtest`
in the name. It finds **82,430 versus 72,109** records, **3,570 versus 2,852**
Strategy matches, and **88 versus 84** monthly AppID matches in those subsets.
Name-based playtest exclusion is a heuristic, not proof of application type.
This benchmark is not a final ingestion policy: preserve incomplete records
and missing-data flags for appropriate queries rather than silently deleting
every game without tags/reviews. Raw join coverage and analysis-subset coverage
must stay distinguishable.

## Remaining limitations and source plan

Fronkon has 60,015 records without tags, 60,412 zero positive+negative totals,
8,144 playtest-named records, and one future recorded release date. Zero review
counts may mean missing SteamSpy data, so exclude undefined ratios from rating
queries without claiming these games have no Steam reviews. The source page's
advertised count differs from the downloaded file; use the measured file count.

The JSON lacks explicit currency and per-record observation dates. The
[upstream scraper](https://github.com/FronkonGames/Steam-Games-Scraper)
documents configurable USD defaults, but this does not establish the export's
currency. Preserve price with currency status unverified until corroborated;
do not label it USD by inference or treat zero price as definitive free-to-play.

Use the existing monthly player CSV separately (#36/#37/#40). New catalog
publisher metadata does not establish historical publisher ownership. Preserve
unmatched rows and state the ranking population.

For #38, VintageDon's CSV lists DLC applications but does not export base-game
links. Its broader database documentation/raw format may support supplementary
relationship extraction; this was not verified from a full database restore.
Do not declare #38 resolved from its DLC row count.

For #39, no inspected bulk catalog supplies a verified price/review time series.
VintageDon's dated individual reviews are sampled (its card says ten per app),
so aggregating them would not reconstruct complete historical review totals.
[Steam Index documents price/review history endpoints](https://steamidx.com/api-docs),
but requires an API key; actual Hades/Hollow Knight coverage and permissible
reproducible exports remain unverified. It is a candidate supplement, not a
selected or tested historical source. Keep the history example pending its
own resolution rather than claiming that a new catalog solves it.

## Verification and reproduction

Inspected every Fronkon JSON record, every Leinstay release record, and every
VintageDon applications-export row; verified the VintageDon ZIP CRC. Checked
VintageDon export headers/manifest and the source's review-sampling limitation.
Did not restore its full database or measure its review corpus. Crawlora and
Steam Index were assessed from their own documentation, not tested bulk/API data.
May 2024 and March 2025 full variants were not reprofiled because they would
not establish the missing temporal/relationship fields and the structured
upstream release provides a more current direct alternative.

Run `scripts/compare_catalogs.py` with the raw-data directory and the monthly
player CSV to reproduce the four downloaded-candidate profiles. Filenames and
SHA-256 values are recorded in the profile. Its inspection cutoff is frozen to
October 7, 2026 for this comparison. Raw inputs remain outside Git.

The source recommendation should replace the narrower recommendation in the
draft documentation. Keep #35 open until the group agrees on source adoption;
DDL, data loading, and the remaining decision issues are separate work.
