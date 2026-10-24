-- Lootern midterm demo: the single entry point, run against a loaded database.
-- Order: SELECT, INSERT, UPDATE, DELETE.
-- The write sections touch only rows this script creates (AppID 99999999), run
-- inside one transaction and end in ROLLBACK, so every run starts and ends with
-- the same data and prints the same output.
\set ON_ERROR_STOP on
\pset pager off

\echo
\echo '=============== TABLES AND COLUMN TYPES ==============='
\dt
\d game

\echo
\echo '--- SELECT * FROM the main tables (first rows) ---'
\echo '--- game ---'
SELECT appid, title, release_date, price, required_age FROM game ORDER BY appid LIMIT 3;
\echo '--- review ---'
SELECT * FROM review ORDER BY appid LIMIT 3;
\echo '--- genre ---'
SELECT * FROM genre ORDER BY genre_id LIMIT 3;
\echo '--- publisher ---'
SELECT * FROM publisher ORDER BY publisher_id LIMIT 3;
\echo '--- monthly_player_stats ---'
SELECT * FROM monthly_player_stats ORDER BY appid, month LIMIT 3;

\echo '--- row counts ---'
SELECT 'game' AS table_name, count(*) FROM game
UNION ALL SELECT 'review', count(*) FROM review
UNION ALL SELECT 'developer', count(*) FROM developer
UNION ALL SELECT 'publisher', count(*) FROM publisher
UNION ALL SELECT 'genre', count(*) FROM genre
UNION ALL SELECT 'tag', count(*) FROM tag
UNION ALL SELECT 'category', count(*) FROM category
UNION ALL SELECT 'game_tag', count(*) FROM game_tag
UNION ALL SELECT 'monthly_player_stats', count(*) FROM monthly_player_stats;

\echo
\echo '=============== SELECT ==============='

\echo
\echo '--- SELECT 1: well-reviewed games in the Strategy genre, released after 2020 ---'
-- At least 100 reviews and over 90% positive. Positive share =
-- positive_review_count / total_review_count (generated column).
-- Ties: more reviews first, then lower AppID.
SELECT g.appid,
       g.title,
       g.release_date,
       r.total_review_count,
       ROUND(100.0 * r.positive_review_count / NULLIF(r.total_review_count, 0), 1) AS positive_pct
FROM game g
JOIN game_genre gg ON gg.appid = g.appid
JOIN genre ge ON ge.genre_id = gg.genre_id
JOIN review r ON r.appid = g.appid
WHERE ge.name = 'Strategy'
  AND g.release_date >= DATE '2021-01-01'
  AND r.total_review_count >= 100
  AND r.positive_review_count::numeric / NULLIF(r.total_review_count, 0) > 0.90
ORDER BY r.positive_review_count::numeric / NULLIF(r.total_review_count, 0) DESC NULLS LAST,
         r.total_review_count DESC,
         g.appid ASC
LIMIT 10;

\echo
\echo '--- SELECT 2: publishers ranked by average monthly concurrent players ---'
-- Window: the 12 calendar months ending at the latest recorded month.
-- Stage 1: each game's average over the window (all 12 months required).
-- Stage 2: the average of those game averages per publisher.
-- A game with several publishers counts toward each. Ties: lower publisher ID.
WITH bounds AS (
  SELECT (MAX(month) - INTERVAL '11 months')::date AS start_month,
         MAX(month) AS end_month
  FROM monthly_player_stats
),
game_avg AS (
  SELECT m.appid, AVG(m.avg_concurrent_players) AS game_avg_players
  FROM monthly_player_stats m
  CROSS JOIN bounds b
  WHERE m.month BETWEEN b.start_month AND b.end_month
  GROUP BY m.appid
  HAVING COUNT(m.avg_concurrent_players) = 12
)
SELECT p.name AS publisher,
       COUNT(*) AS games_with_data,
       (SELECT COUNT(*) FROM game_publisher gp2
        WHERE gp2.publisher_id = p.publisher_id) AS listed_games,
       ROUND(AVG(ga.game_avg_players), 0) AS avg_players,
       (SELECT to_char(start_month, 'YYYY-MM') || ' to ' || to_char(end_month, 'YYYY-MM')
        FROM bounds) AS period
FROM game_avg ga
JOIN game_publisher gp ON gp.appid = ga.appid
JOIN publisher p ON p.publisher_id = gp.publisher_id
GROUP BY p.publisher_id, p.name
ORDER BY AVG(ga.game_avg_players) DESC, p.publisher_id ASC
LIMIT 10;

\echo
\echo '--- SELECT 3: best-rated free-to-play shooters ---'
-- Free-to-play = price 0 AND the "Free To Play" genre. Shooter = the exact tag.
-- At least 100 reviews. Ties: more reviews first, then lower AppID.
SELECT g.appid,
       g.title,
       r.total_review_count,
       ROUND(100.0 * r.positive_review_count / NULLIF(r.total_review_count, 0), 1) AS positive_pct
FROM game g
JOIN review r ON r.appid = g.appid
WHERE g.price = 0
  AND EXISTS (SELECT 1 FROM game_genre gg
              JOIN genre ge ON ge.genre_id = gg.genre_id
              WHERE gg.appid = g.appid AND ge.name = 'Free To Play')
  AND EXISTS (SELECT 1 FROM game_tag gt
              JOIN tag t ON t.tag_id = gt.tag_id
              WHERE gt.appid = g.appid AND t.name = 'Shooter')
  AND r.total_review_count >= 100
ORDER BY r.positive_review_count::numeric / NULLIF(r.total_review_count, 0) DESC NULLS LAST,
         r.total_review_count DESC,
         g.appid ASC
LIMIT 10;

\echo
\echo '--- SELECT 4: Hades vs Hollow Knight (snapshot comparison) ---'
-- Catalog price (currency unverified) and March 2025 review counts. No history.
SELECT g.appid,
       g.title,
       g.release_date,
       g.price,
       r.positive_review_count,
       r.negative_review_count,
       r.total_review_count,
       ROUND(100.0 * r.positive_review_count / NULLIF(r.total_review_count, 0), 1) AS positive_pct,
       r.num_reviews_total,
       r.pct_pos_total
FROM game g
JOIN review r ON r.appid = g.appid
WHERE g.appid IN (1145360, 367520)
ORDER BY g.title;

\echo
\echo '=============== INSERT / UPDATE / DELETE (one transaction, rolled back) ==============='
BEGIN;

\echo
\echo '--- INSERT: a demo game, a genre link and a review row ---'
INSERT INTO game (appid, title, release_date, windows, mac, linux, price, required_age, short_description)
VALUES (99999999, 'Lootern Demo Game', DATE '2026-10-23', TRUE, FALSE, FALSE, 9.99, 0, 'Demo row for the midterm.');

INSERT INTO game_genre (appid, genre_id)
SELECT 99999999, genre_id FROM genre WHERE name = 'Strategy';

INSERT INTO review (appid, positive_review_count, negative_review_count)
VALUES (99999999, 90, 10);

SELECT g.appid, g.title, g.price, ge.name AS genre, r.total_review_count
FROM game g
JOIN game_genre gg ON gg.appid = g.appid
JOIN genre ge ON ge.genre_id = gg.genre_id
JOIN review r ON r.appid = g.appid
WHERE g.appid = 99999999;

\echo
\echo '--- UPDATE: correct the price of the demo game only ---'
UPDATE game SET price = 4.99 WHERE appid = 99999999;

SELECT appid, title, price FROM game WHERE appid = 99999999;

\echo
\echo '--- DELETE: remove the rows created above (children first, no cascade) ---'
DELETE FROM review WHERE appid = 99999999;
DELETE FROM game_genre WHERE appid = 99999999;
DELETE FROM game WHERE appid = 99999999;

SELECT count(*) AS demo_rows_remaining FROM game WHERE appid = 99999999;

ROLLBACK;

\echo
\echo '--- After ROLLBACK: the catalog is unchanged ---'
SELECT count(*) AS games,
       count(*) FILTER (WHERE appid = 99999999) AS demo_games
FROM game;
