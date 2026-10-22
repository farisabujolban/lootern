-- Queries demo: three SELECT examples, following the agreed #40 rules.
-- Positive share = positive_review_count / total_review_count (generated column).
-- It is NULL when the total is 0; those games are left out of review-based rankings.

-- SELECT 1: well-reviewed games tagged Strategy, released after 2020.
-- At least 100 reviews and over 90% positive.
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

-- SELECT 2: publishers ranked by average monthly concurrent players.
-- Window: the 12 calendar months ending at the latest recorded month (same for everyone).
-- Stage 1: each game's average over the window, only games with all 12 months present.
-- Stage 2: the average of those game averages per publisher (every game weighs equally).
-- A game with several publishers counts toward each of them.
-- Ties: lower publisher ID first.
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

-- SELECT 3: best-rated free-to-play shooters (the proposal's example request).
-- Free-to-play (catalog-based definition) = price 0 AND the "Free To Play" genre.
-- Shooter = the exact tag "Shooter". At least 100 reviews.
-- Ties: more reviews first, then lower AppID.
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

-- SELECT 4: compare Hades and Hollow Knight (proposal example 5).
-- Snapshot comparison: price is in catalog units (currency unverified), and review
-- figures are the March 2025 counts. No price or review history is implied.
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
