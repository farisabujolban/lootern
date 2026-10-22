-- Issue #27: Relationship and integrity verification (PostgreSQL)
-- Run on a fresh database AFTER issue27_schema.sql.
-- All fixture changes are rolled back; no permanent test rows are left.
-- Run: psql -X -v ON_ERROR_STOP=1 -d lootern_issue27_test -f sql/test_constraints.sql

BEGIN;

-- Valid parent rows and all six dependent relationship types.
INSERT INTO game (appid, name, price) VALUES (2147000001, 'Issue27 Fixture', 9.99);
INSERT INTO developer (developer_id, name) VALUES (2147000001, 'Issue27 Developer');
INSERT INTO publisher (publisher_id, name) VALUES (2147000001, 'Issue27 Publisher');
INSERT INTO genre (genre_id, name) VALUES (2147000001, 'Issue27 Genre');
INSERT INTO tag (tag_id, name) VALUES (2147000001, 'Issue27 Tag');
INSERT INTO game_developer VALUES (2147000001, 2147000001);
INSERT INTO game_publisher VALUES (2147000001, 2147000001);
INSERT INTO game_genre VALUES (2147000001, 2147000001);
INSERT INTO game_tag VALUES (2147000001, 2147000001);
-- Source metrics may differ; no equality constraint is imposed.
INSERT INTO review (appid, positive, negative, num_reviews_total, pct_pos_total)
VALUES (2147000001, 8, 2, 11, 80);
INSERT INTO player_stats (appid, month_year, avg_players, peak_players)
VALUES (2147000001, DATE '2025-03-01', 10.5, 30);

DO $$
DECLARE
  expected_count integer;
BEGIN
  SELECT count(*) INTO expected_count FROM game_developer WHERE appid=2147000001;
  IF expected_count <> 1 THEN RAISE EXCEPTION 'Valid association insert missing'; END IF;
  RAISE NOTICE 'PASS: valid game, lookup, junction, review and player_stats inserts';
END $$;

-- Catch each EXPECTED error and reject unexpected successes / wrong error types.
DO $$
DECLARE got_state text;
BEGIN
  BEGIN
    INSERT INTO game_developer VALUES (2147000001, 2147000001);
    RAISE EXCEPTION 'FAIL: duplicate junction pair accepted';
  EXCEPTION WHEN unique_violation THEN
    RAISE NOTICE 'PASS: duplicate junction pair rejected (23505)';
  END;

  BEGIN
    INSERT INTO game_tag VALUES (2147000002, 2147000001);
    RAISE EXCEPTION 'FAIL: missing game FK accepted';
  EXCEPTION WHEN foreign_key_violation THEN
    RAISE NOTICE 'PASS: missing game FK rejected (23503)';
  END;

  BEGIN
    INSERT INTO game_publisher VALUES (2147000001, 2147000002);
    RAISE EXCEPTION 'FAIL: missing publisher FK accepted';
  EXCEPTION WHEN foreign_key_violation THEN
    RAISE NOTICE 'PASS: missing publisher FK rejected (23503)';
  END;

  BEGIN
    INSERT INTO review (appid, positive) VALUES (2147000002, 1);
    RAISE EXCEPTION 'FAIL: orphan review accepted';
  EXCEPTION WHEN foreign_key_violation THEN
    RAISE NOTICE 'PASS: orphan review rejected (23503)';
  END;

  BEGIN
    INSERT INTO player_stats (appid, month_year) VALUES (2147000002, DATE '2025-04-01');
    RAISE EXCEPTION 'FAIL: orphan player_stats accepted';
  EXCEPTION WHEN foreign_key_violation THEN
    RAISE NOTICE 'PASS: orphan player_stats rejected (23503)';
  END;

  BEGIN
    INSERT INTO review (appid, positive) VALUES (2147000001, 1);
    RAISE EXCEPTION 'FAIL: duplicate review accepted';
  EXCEPTION WHEN unique_violation THEN
    RAISE NOTICE 'PASS: second review for same game rejected (23505)';
  END;

  BEGIN
    INSERT INTO player_stats (appid, month_year) VALUES (2147000001, DATE '2025-03-01');
    RAISE EXCEPTION 'FAIL: duplicate game/month accepted';
  EXCEPTION WHEN unique_violation THEN
    RAISE NOTICE 'PASS: duplicate game/month rejected (23505)';
  END;

  BEGIN
    INSERT INTO player_stats (appid, month_year) VALUES (2147000001, DATE '2025-03-15');
    RAISE EXCEPTION 'FAIL: non-first-of-month date accepted';
  EXCEPTION WHEN check_violation THEN
    RAISE NOTICE 'PASS: non-first-of-month date rejected (23514)';
  END;

  BEGIN
    INSERT INTO game (appid, name, price) VALUES (2147000003, 'Bad price', -1);
    RAISE EXCEPTION 'FAIL: negative price accepted';
  EXCEPTION WHEN check_violation THEN
    RAISE NOTICE 'PASS: negative price rejected (23514)';
  END;

  BEGIN
    UPDATE review SET positive=-1, pct_pos_total=120 WHERE appid=2147000001;
    RAISE EXCEPTION 'FAIL: invalid review values accepted';
  EXCEPTION WHEN check_violation THEN
    RAISE NOTICE 'PASS: invalid review values rejected (23514)';
  END;

  BEGIN
    DELETE FROM game WHERE appid=2147000001;
    RAISE EXCEPTION 'FAIL: deletion of referenced game accepted';
  EXCEPTION WHEN foreign_key_violation THEN
    RAISE NOTICE 'PASS: referenced game deletion rejected (23503)';
  END;
END $$;

ROLLBACK;
-- Expected result: PASS notices and no unhandled errors.
