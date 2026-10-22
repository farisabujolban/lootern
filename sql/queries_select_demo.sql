-- Queries demo: two SELECT examples.

-- SELECT 1: well-reviewed Strategy games released after 2020.
-- Positive share = positive / total_review_count (NULL when the total is 0).
-- Games need at least 100 reviews, so a 1-of-1 game cannot top the list.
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
ORDER BY positive_pct DESC, r.total_review_count DESC
LIMIT 10;

-- SELECT 2: publishers ranked by average monthly concurrent players over the
-- latest 12 months of data. Multi-publisher games count toward every listed
-- publisher. Publishers need at least 2 games with data (monthly data covers
-- only a subset of games).
SELECT p.name AS publisher,
       COUNT(DISTINCT g.appid) AS games_with_data,
       ROUND(AVG(m.avg_concurrent_players), 0) AS avg_players
FROM monthly_player_stats m
JOIN game g ON g.appid = m.appid
JOIN game_publisher gp ON gp.appid = g.appid
JOIN publisher p ON p.publisher_id = gp.publisher_id
WHERE m.month >= (SELECT MAX(month) FROM monthly_player_stats) - INTERVAL '11 months'
GROUP BY p.publisher_id, p.name
HAVING COUNT(DISTINCT g.appid) >= 2
ORDER BY avg_players DESC
LIMIT 10;
