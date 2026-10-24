# Demo guide

Reproduce the midterm demonstration from a fresh clone: start PostgreSQL, generate the seed from the pinned inputs, load it, and run the single demo script `sql/queries.sql`.

## Pinned inputs

| File | Source | Version | SHA-256 |
| --- | --- | --- | --- |
| `games_march2025_cleaned.csv` | Kaggle `artermiloff/steam-games-dataset` | 2 | `04d8df2778aaa8f8b575934b7072d55224d37a2ded23e8261583f0fcf668dfab` |
| `Valve_Player_Data.csv` | Kaggle `jackogozaly/steam-player-data` | 1 | `5b2e8381011d002411b361961fd1d43551ed4f0a4fa8fcf16e3f9318ce55c915` |

Put both files in `data/raw/` (download steps are in `docs/catalog-validation/README.md`). The generator records both hashes in the `source_snapshot` table. `data/` and the generated `sql/seed.sql` are ignored by Git.

## 1. Start PostgreSQL

```bash
test -e .env || cp .env.example .env    # then set a local password in .env
docker compose up -d --wait
uv sync --locked
```

## 2. Generate the seed

```bash
uv run --no-sync python scripts/clean_data.py
cp data/cleaned/seed.sql sql/seed.sql
```

The script prints its counts and compares them with the documented baseline. The script ends with `All checks passed` (and exits non-zero if any check fails): 89,618 games, 5,271 player rows read, 4,738 loaded, 533 excluded, and the 11 unmatched AppIDs from ADR 011. The seed is about 50 MB.

## 3. Load a fresh database

```bash
docker compose exec db sh -c 'createdb -U "$POSTGRES_USER" lootern_demo'
docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d lootern_demo' < sql/schema.sql > /dev/null
docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d lootern_demo' < sql/seed.sql
```

The seed loads in one transaction and refuses a non-empty database. Expected row counts:

| Table | Rows |
| --- | ---: |
| game | 89,618 |
| review | 89,618 |
| developer | 60,096 |
| publisher | 49,839 |
| genre | 33 |
| tag | 452 |
| category | 40 |
| game_tag | 1,008,987 |
| monthly_player_stats | 4,738 |

To start over, run `dropdb` on `lootern_demo`, then repeat this step.

## 4. Run the demo

```bash
docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d lootern_demo' < sql/queries.sql
```

Interactive version:

```bash
docker compose cp sql/queries.sql db:/tmp/queries.sql
docker compose exec db sh -c 'exec psql -U "$POSTGRES_USER" -d lootern_demo'
# then at the prompt: \i /tmp/queries.sql
```

`sql/queries.sql` has labeled SELECT, INSERT, UPDATE and DELETE sections. The write sections touch only rows it creates (AppID 99999999) and run in one transaction that ends in `ROLLBACK`.

## 5. Check that repeated runs match

```bash
run() { docker compose exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d lootern_demo' < sql/queries.sql; }
run > /tmp/run1.txt
run > /tmp/run2.txt
diff /tmp/run1.txt /tmp/run2.txt && echo IDENTICAL
```

## Notes on the results

- The Strategy query returns games in the Strategy genre; the Strategy genre in this catalog includes some puzzle and casual titles.
- The player data ends in September 2021, so the publisher ranking covers 2020-10 to 2021-09.
- Prices are catalog values whose currency has not been verified.

## Expected output of `sql/queries.sql`

```text
Pager usage is off.

=============== TABLES AND COLUMN TYPES ===============
                 List of relations
 Schema |         Name          | Type  |  Owner
--------+-----------------------+-------+----------
 public | category              | table | steamdev
 public | developer             | table | steamdev
 public | game                  | table | steamdev
 public | game_category         | table | steamdev
 public | game_developer        | table | steamdev
 public | game_genre            | table | steamdev
 public | game_publisher        | table | steamdev
 public | game_snapshot_metrics | table | steamdev
 public | game_tag              | table | steamdev
 public | genre                 | table | steamdev
 public | monthly_player_stats  | table | steamdev
 public | publisher             | table | steamdev
 public | review                | table | steamdev
 public | source_snapshot       | table | steamdev
 public | tag                   | table | steamdev
(15 rows)

                        Table "public.game"
      Column       |     Type      | Collation | Nullable | Default
-------------------+---------------+-----------+----------+---------
 appid             | bigint        |           | not null |
 title             | text          |           | not null |
 release_date      | date          |           |          |
 windows           | boolean       |           |          |
 mac               | boolean       |           |          |
 linux             | boolean       |           |          |
 price             | numeric(12,2) |           |          |
 required_age      | smallint      |           |          |
 short_description | text          |           |          |
Indexes:
    "game_pkey" PRIMARY KEY, btree (appid)
Check constraints:
    "game_appid_check" CHECK (appid > 0)
    "game_price_check" CHECK (price >= 0::numeric)
    "game_required_age_check" CHECK (required_age >= 0)
    "game_title_check" CHECK (length(TRIM(BOTH FROM title)) > 0)
Referenced by:
    TABLE "game_category" CONSTRAINT "game_category_appid_fkey" FOREIGN KEY (appid) REFERENCES game(appid)
    TABLE "game_developer" CONSTRAINT "game_developer_appid_fkey" FOREIGN KEY (appid) REFERENCES game(appid)
    TABLE "game_genre" CONSTRAINT "game_genre_appid_fkey" FOREIGN KEY (appid) REFERENCES game(appid)
    TABLE "game_publisher" CONSTRAINT "game_publisher_appid_fkey" FOREIGN KEY (appid) REFERENCES game(appid)
    TABLE "game_snapshot_metrics" CONSTRAINT "game_snapshot_metrics_appid_fkey" FOREIGN KEY (appid) REFERENCES game(appid)
    TABLE "game_tag" CONSTRAINT "game_tag_appid_fkey" FOREIGN KEY (appid) REFERENCES game(appid)
    TABLE "monthly_player_stats" CONSTRAINT "monthly_player_stats_appid_fkey" FOREIGN KEY (appid) REFERENCES game(appid)
    TABLE "review" CONSTRAINT "review_appid_fkey" FOREIGN KEY (appid) REFERENCES game(appid)


--- SELECT * FROM the main tables (first rows) ---
--- game ---
 appid |         title          | release_date | price | required_age
-------+------------------------+--------------+-------+--------------
    20 | Team Fortress Classic  | 1999-04-01   |  4.99 |            0
   240 | Counter-Strike: Source | 2004-11-01   |  9.99 |            0
   300 | Day of Defeat: Source  | 2010-07-12   |  9.99 |            0
(3 rows)

--- review ---
 appid | positive_review_count | negative_review_count | total_review_count | num_reviews_total | pct_pos_total
-------+-----------------------+-----------------------+--------------------+-------------------+---------------
    20 |                  7500 |                  1121 |               8621 |              6482 |            86
   240 |                172801 |                  6697 |             179498 |            124438 |            96
   300 |                 20604 |                  1878 |              22482 |             15155 |            90
(3 rows)

--- genre ---
     name     | genre_id
--------------+----------
 Action       |        1
 Free To Play |        2
 Adventure    |        3
(3 rows)

--- publisher ---
      name      | publisher_id
----------------+--------------
 Valve          |            1
 KRAFTON, Inc.  |            2
 Rockstar Games |            3
(3 rows)

--- monthly_player_stats ---
 appid |   month    | avg_concurrent_players | peak_concurrent_players | source_snapshot_id
-------+------------+------------------------+-------------------------+--------------------
   440 | 2012-07-01 |               45566.90 |                   62321 |                  2
   440 | 2012-08-01 |               61561.37 |                  117917 |                  2
   440 | 2012-09-01 |               50699.07 |                   90232 |                  2
(3 rows)

--- row counts ---
      table_name      |  count
----------------------+---------
 game                 |   89618
 review               |   89618
 developer            |   60096
 publisher            |   49839
 genre                |      33
 tag                  |     452
 category             |      40
 game_tag             | 1008987
 monthly_player_stats |    4738
(9 rows)


=============== SELECT ===============

--- SELECT 1: well-reviewed games in the Strategy genre, released after 2020 ---
  appid  |          title          | release_date | total_review_count | positive_pct
---------+-------------------------+--------------+--------------------+--------------
  973250 | Altered                 | 2021-03-12   |                118 |        100.0
 1955110 | Star Stuff              | 2024-06-07   |                159 |         99.4
 2184010 | Star Leaping Story      | 2024-05-06   |                143 |         99.3
 2291760 | Papa's Freezeria Deluxe | 2023-03-31   |              10760 |         99.3
 1260520 | Patrick's Parabox       | 2022-03-29   |               4033 |         99.2
 2166050 | Moonleap                | 2023-04-11   |                982 |         99.2
 2088670 | Puzzline                | 2022-11-04   |                116 |         99.1
 3259470 | Papa's Pizzeria Deluxe  | 2024-11-19   |               2360 |         98.9
 1507970 | Word Game: Episode 0    | 2021-01-14   |               4533 |         98.8
 1192440 | The Monster Breeder     | 2022-01-19   |                167 |         98.8
(10 rows)


--- SELECT 2: publishers ranked by average monthly concurrent players ---
         publisher          | games_with_data | listed_games | avg_players |       period
----------------------------+-----------------+--------------+-------------+--------------------
 Valve                      |               4 |           15 |      291443 | 2020-10 to 2021-09
 KRAFTON, Inc.              |               1 |            6 |      184416 | 2020-10 to 2021-09
 Facepunch Studios          |               1 |            4 |       82568 | 2020-10 to 2021-09
 Bungie                     |               1 |            1 |       62278 | 2020-10 to 2021-09
 Rockstar Games             |               2 |           12 |       53922 | 2020-10 to 2021-09
 Studio Wildcard            |               1 |            3 |       53209 | 2020-10 to 2021-09
 Snail Games USA            |               1 |           14 |       53209 | 2020-10 to 2021-09
 Psyonix LLC                |               1 |            1 |       51156 | 2020-10 to 2021-09
 Digital Extremes           |               1 |            2 |       43129 | 2020-10 to 2021-09
 Behaviour Interactive Inc. |               1 |            7 |       41957 | 2020-10 to 2021-09
(10 rows)


--- SELECT 3: best-rated free-to-play shooters ---
  appid  |                 title                  | total_review_count | positive_pct
---------+----------------------------------------+--------------------+--------------
  312990 | The Expendabros                        |              18163 |         97.2
 1351170 | 東方催狐譚 ～ Servants of Harvest Wish |                379 |         96.8
 1435310 | Shotgun Witch                          |               1038 |         96.8
 1058640 | RED HOT VENGEANCE                      |               3375 |         96.2
 1210250 | Island Saver                           |               3498 |         95.3
 1555710 | OMFG: One Million Fatal Guns           |               2312 |         95.2
  450390 | The Lab                                |               6288 |         95.0
  563560 | Alien Swarm: Reactive Drop             |              22414 |         94.9
  638490 | Soldat                                 |               1720 |         94.6
  365300 | Transmissions: Element 120             |               9754 |         94.5
(10 rows)


--- SELECT 4: Hades vs Hollow Knight (snapshot comparison) ---
  appid  |     title     | release_date | price | positive_review_count | negative_review_count | total_review_count | positive_pct | num_reviews_total | pct_pos_total
---------+---------------+--------------+-------+-----------------------+-----------------------+--------------------+--------------+-------------------+---------------
 1145360 | Hades         | 2020-09-17   | 24.99 |                271755 |                  4795 |             276550 |         98.3 |            255511 |            98
  367520 | Hollow Knight | 2017-02-24   | 14.99 |                388369 |                 11795 |             400164 |         97.1 |            357036 |            97
(2 rows)


=============== INSERT / UPDATE / DELETE (one transaction, rolled back) ===============
BEGIN

--- INSERT: a demo game, a genre link and a review row ---
INSERT 0 1
INSERT 0 1
INSERT 0 1
  appid   |       title       | price |  genre   | total_review_count
----------+-------------------+-------+----------+--------------------
 99999999 | Lootern Demo Game |  9.99 | Strategy |                100
(1 row)


--- UPDATE: correct the price of the demo game only ---
UPDATE 1
  appid   |       title       | price
----------+-------------------+-------
 99999999 | Lootern Demo Game |  4.99
(1 row)


--- DELETE: remove the rows created above (children first, no cascade) ---
DELETE 1
DELETE 1
DELETE 1
 demo_rows_remaining
---------------------
                   0
(1 row)

ROLLBACK

--- After ROLLBACK: the catalog is unchanged ---
 games | demo_games
-------+------------
 89618 |          0
(1 row)

```
