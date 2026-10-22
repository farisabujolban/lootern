-- Queries 3/4: INSERT, UPDATE, DELETE demonstrations.
-- The demo game uses an AppID far outside the real catalog range.

-- INSERT: add a game and link it to a genre
INSERT INTO game (appid, title, release_date, windows, mac, linux, price, required_age, short_description)
VALUES (99999999, 'Lootern Demo Game', DATE '2026-10-23', TRUE, FALSE, FALSE, 9.99, 0, 'Demo row for the midterm.');

INSERT INTO genre (name)
SELECT 'Demo Genre'
WHERE NOT EXISTS (SELECT 1 FROM genre WHERE name = 'Demo Genre');

INSERT INTO game_genre (appid, genre_id)
SELECT 99999999, genre_id FROM genre WHERE name = 'Demo Genre';

SELECT g.appid, g.title, g.price, ge.name AS genre
FROM game g
JOIN game_genre gg ON gg.appid = g.appid
JOIN genre ge ON ge.genre_id = gg.genre_id
WHERE g.appid = 99999999;

-- UPDATE: correct the price
UPDATE game SET price = 4.99 WHERE appid = 99999999;

SELECT appid, title, price FROM game WHERE appid = 99999999;

-- DELETE: remove the demo game. The foreign keys have no ON DELETE CASCADE,
-- so the linking row goes first.
DELETE FROM game_genre WHERE appid = 99999999;
DELETE FROM game WHERE appid = 99999999;
DELETE FROM genre WHERE name = 'Demo Genre';

SELECT count(*) AS remaining FROM game WHERE appid = 99999999;
