-- Read-only demonstrations after the explicit catalog/monthly imports.
-- Snapshot prices have unverified currency; do not infer monetary comparisons.

-- Snapshot reviews for the two comparison examples. NULL means no usable ratio.
SELECT g.appid, g.title, g.price, g.price_currency,
       r.positive_review_count, r.negative_review_count, r.count_pair_total,
       r.num_reviews_total, r.pct_pos_total, r.positive_percentage
FROM public.active_game g
LEFT JOIN public.active_review r USING (appid)
WHERE g.appid IN (1145360, 367520)
ORDER BY g.appid;

-- Exact source-validation query. Expected 2,856 candidates for the pinned catalog.
SELECT count(*) AS qualifying_strategy_games
FROM public.active_game g
JOIN public.game_genre j USING (appid)
JOIN public.genre genre USING (genre_id)
JOIN public.active_review r USING (appid)
WHERE genre.name = 'Strategy'
  AND g.release_date > DATE '2020-12-31'
  AND r.positive_percentage > 90;

-- Tag votes come from the selected artifact, not recommendation weights.
SELECT g.appid, g.title, t.name, j.source_tag_votes
FROM public.active_game g
JOIN public.active_game_tag j USING (appid)
JOIN public.tag t USING (tag_id)
WHERE g.appid IN (1145360, 367520)
ORDER BY g.appid, j.source_tag_votes DESC NULLS LAST, t.name;

-- Monthly measurements are concurrency, not catalog playtime or ownership.
SELECT m.appid, g.title, m.month, m.avg_concurrent_players,
       m.peak_concurrent_players, s.source_name, s.file_sha256
FROM public.monthly_player_stats m
JOIN public.active_game g USING (appid)
JOIN public.source_snapshot s ON s.source_snapshot_id = m.source_snapshot_id
WHERE m.appid = 730
ORDER BY m.month DESC;

-- Actual retained monthly coverage. Source exclusions are reported by the loader.
SELECT count(*) AS retained_observations, count(DISTINCT appid) AS retained_appids
FROM public.monthly_player_stats;
