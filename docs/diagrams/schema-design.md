# Relational schema mapping

Root Alembic revisions own schema history. Revision `0004_source_imports` evolves
the earlier application schema without rewriting applied revisions. The generated
[schema SQL](../../sql/schema.sql) supports independent creation; do not apply it
and initial migrations to the same database. [ADR 011](../decisions/011-source-aware-imports.md)
owns source retention; the [import design](../design/catalog-import.md) owns loading.

| Relation | Identity and behavior |
| --- | --- |
| `game` | Positive BIGINT AppID; required title; nullable release/platform/price/age; supplying catalog artifact. Price uses NUMERIC(12,2); currency remains unknown unless verified. |
| `developer`, `publisher`, `genre`, `tag` | Generated INTEGER primary key and unique trimmed nonblank name. Names remain source labels. |
| `game_developer`, `game_publisher`, `game_genre` | Composite game/lookup primary key; both foreign keys cascade junction deletion. |
| `game_tag` | `(appid, tag_id, source_snapshot_id)`; optional integer `source_tag_votes`; game/tag deletion cascades, source deletion is protected. |
| `source_snapshot` | Generated artifact identity; unique source-name/SHA-256; URL/version and nullable download/observation timestamps. Import time is not observation time. |
| `review` | Game/artifact key; required nonnegative BIGINT count pair; generated `count_pair_total`; independently nullable exported total/percentage. |
| `game_snapshot_metrics` | Game/artifact key; nullable NUMERIC playtime minutes with quality reasons; paired nullable owner bounds. Unverified March playtime remains NULL. |
| `monthly_player_stats` | Game/first-of-month DATE key; artifact provenance; independently nullable decimal average and BIGINT peak. |
| `active_catalog` | At most one selected artifact; changed only by a successful catalog transaction. |
| `import_attempt` | Artifact, processing version, options, execution state/times, counts, and failure reason. Maintenance only. |
| `import_staging` | Attempt/source-row identity, optional AppID, selected raw fields, and reason. No Game foreign key; maintenance only. |

Reviews, metrics, monthly measurements, import history, and source references
block unsafe parent deletion. Zero count-pair totals yield NULL percentages.
`active_game`, `active_review`, `active_game_tag`, and `active_game_snapshot_metrics`
select the active catalog. The reader cannot access staging, attempts, or migration
tracking. Monthly reporting periods remain separate from catalog snapshots.

```mermaid
erDiagram
    game ||--o{ game_developer : has
    developer ||--o{ game_developer : labels
    game ||--o{ game_publisher : has
    publisher ||--o{ game_publisher : labels
    game ||--o{ game_genre : has
    genre ||--o{ game_genre : labels
    game ||--o{ game_tag : has
    tag ||--o{ game_tag : labels
    source_snapshot ||--o{ game_tag : supplies
    source_snapshot o|--o{ game : supplies_metadata
    game ||--o{ review : has
    source_snapshot ||--o{ review : supplies
    game ||--o{ game_snapshot_metrics : has
    source_snapshot ||--o{ game_snapshot_metrics : supplies
    game ||--o{ monthly_player_stats : has
    source_snapshot ||--o{ monthly_player_stats : supplies
    source_snapshot ||--o| active_catalog : selects
    source_snapshot ||--o{ import_attempt : processed_by
    import_attempt ||--o{ import_staging : preserves
```

Unmatched monthly observations remain only in the original CSV with reported
exclusions. Incomplete review records and conflicting matched measurements use
staging. DLC analytics, catalog `peak_ccu`, historical metadata comparisons, and
the six optional fields are omitted. The [original diagram](README.md#original-diagram)
remains historical evidence.
