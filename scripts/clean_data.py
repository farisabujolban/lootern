#!/usr/bin/env python3
"""Clean the March 2025 catalog and monthly player data into one PostgreSQL seed file.

Reads data/raw/, writes per-table files and data/cleaned/seed.sql (COPY blocks).
Standard library only. Raw inputs are never modified.
"""

import ast
import csv
import hashlib
import re
import shutil
import sys
from collections import Counter
from contextlib import ExitStack
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "cleaned"
CATALOG = RAW / "games_march2025_cleaned.csv"
PLAYERS = RAW / "Valve_Player_Data.csv"

URL_APPID = re.compile(r"/app/(\d+)")
MAX_PRICE = Decimal(10) ** 10
EXPECTED_GAMES = 89_618
EXPECTED_PLAYER_ROWS = 5_271
EXPECTED_PLAYER_LOADED = 4_738
EXPECTED_PLAYER_EXCLUDED = 533
EXPECTED_UNMATCHED = {
    10, 480, 550, 8930, 1100600, 1225330,
    1259970, 1281930, 1293830, 1329410, 1644960,
}  # fmt: skip

# CSV column -> part file for the game/<lookup> association rows.
LINKS = (
    ("developers", "game_developer.tsv"),
    ("publishers", "game_publisher.tsv"),
    ("genres", "game_genre.tsv"),
    ("tags", "game_tag.tsv"),
)

# (table, COPY column list, part file), in foreign-key-safe load order.
SECTIONS = (
    ("category", "name", "category.tsv"),
    ("developer", "developer_id, name", "developer.tsv"),
    ("publisher", "publisher_id, name", "publisher.tsv"),
    ("genre", "genre_id, name", "genre.tsv"),
    ("tag", "tag_id, name", "tag.tsv"),
    (
        "game",
        "appid, title, release_date, windows, mac, linux, price, "
        "required_age, short_description",
        "game.tsv",
    ),
    ("game_category", "appid, category_name", "game_category.tsv"),
    ("game_developer", "appid, developer_id", "game_developer.tsv"),
    ("game_publisher", "appid, publisher_id", "game_publisher.tsv"),
    ("game_genre", "appid, genre_id", "game_genre.tsv"),
    ("game_tag", "appid, tag_id", "game_tag.tsv"),
    (
        "review",
        "appid, positive_review_count, negative_review_count, "
        "num_reviews_total, pct_pos_total",
        "review.tsv",
    ),
)

LOOKUP_PARTS = (
    ("developers", "developer.tsv"),
    ("publishers", "publisher.tsv"),
    ("genres", "genre.tsv"),
    ("tags", "tag.tsv"),
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def esc(value: object) -> str:
    """Escape one value for PostgreSQL COPY text format."""
    if value is None:
        return r"\N"
    text = str(value).replace("\x00", "")
    text = text.replace("\\", "\\\\").replace("\t", "\\t")
    return text.replace("\n", "\\n").replace("\r", "\\r")


def line(*values: object) -> str:
    return "\t".join(esc(value) for value in values) + "\n"


def parse_int(text: str | None) -> int | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        pass
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if not number.is_finite() or number != number.to_integral_value():
        return None
    return int(number)


def parse_decimal(text: str | None) -> Decimal | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def parse_bool(text: str | None) -> str | None:
    return {"True": "t", "False": "f"}.get((text or "").strip())


def parse_names(text: str | None) -> tuple[list[str], bool]:
    """Safely parse a serialized list (or tag dict) into trimmed unique names."""
    text = (text or "").strip()
    if not text:
        return [], True
    try:
        value = ast.literal_eval(text)
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return [], False
    if isinstance(value, dict):
        items = list(value.keys())
    elif isinstance(value, (list, tuple, set)):
        items = list(value)
    else:
        return [], False
    names: list[str] = []
    seen: set[str] = set()
    for item in items:
        if isinstance(item, str):
            name = item.strip()
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    return names, True


def parse_month(row: dict[str, str]) -> date | None:
    try:
        return date.fromisoformat((row.get("Date") or "").strip())
    except ValueError:
        pass
    try:
        return datetime.strptime((row.get("Month_Year") or "").strip(), "%B %Y").date()
    except ValueError:
        return None


def parse_release(text, stats):
    text = (text or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        stats["release_date_set_null"] += 1
        return None


def parse_price(text, stats):
    price = parse_decimal(text)
    if price is not None and not (0 <= price < MAX_PRICE):
        stats["price_set_null"] += 1
        return None
    return price


def parse_age(text, stats):
    age = parse_int(text)
    if age is None or not (0 <= age <= 32767):
        stats["age_set_null"] += 1
        return None
    return age


def game_line(row, appid, title, stats):
    price = parse_price(row["price"], stats)
    return line(
        appid,
        title,
        parse_release(row["release_date"], stats),
        parse_bool(row["windows"]),
        parse_bool(row["mac"]),
        parse_bool(row["linux"]),
        None if price is None else f"{price:.2f}",
        parse_age(row["required_age"], stats),
        " ".join((row["short_description"] or "").split()) or None,
    )


def review_line(row, appid):
    positive = parse_int(row["positive"])
    negative = parse_int(row["negative"])
    if positive is None or negative is None or positive < 0 or negative < 0:
        return None
    total = parse_int(row["num_reviews_total"])
    if total is not None and total < 0:
        total = None
    pct = parse_decimal(row["pct_pos_total"])
    if pct is not None and not (0 <= pct <= 100):
        pct = None
    pct_text = None if pct is None else format(pct, "f")
    return line(appid, positive, negative, total, pct_text)


def identify_game(row, loaded, stats):
    appid = parse_int(row["appid"])
    if appid is None or appid <= 0:
        stats["skipped_bad_appid"] += 1
        return None
    if appid in loaded:
        stats["skipped_duplicate_appid"] += 1
        return None
    title = (row["name"] or "").strip()
    if not title:
        stats["skipped_blank_title"] += 1
        return None
    return appid, title


def write_associations(row, appid, lookups, link_out, stats):
    for key, _ in LINKS:
        names, ok = parse_names(row[key])
        if not ok:
            stats[f"unparsed_{key}"] += 1
        for name in names:
            ident = lookups[key].setdefault(name, len(lookups[key]) + 1)
            link_out[key].write(line(appid, ident))


def write_categories(row, appid, categories, category_out, stats):
    names, ok = parse_names(row["categories"])
    if not ok:
        stats["unparsed_categories"] += 1
    for name in names:
        categories.add(name)
        category_out.write(line(appid, name))


def write_lookups(lookups, categories):
    for key, part in LOOKUP_PARTS:
        with (OUT / part).open("w", encoding="utf-8", newline="\n") as handle:
            for name, ident in lookups[key].items():
                handle.write(line(ident, name))
    with (OUT / "category.tsv").open("w", encoding="utf-8", newline="\n") as handle:
        for name in sorted(categories):
            handle.write(line(name))


def clean_catalog(stats: Counter) -> tuple[set[int], dict[str, dict[str, int]]]:
    lookups: dict[str, dict[str, int]] = {key: {} for key, _ in LINKS}
    categories: set[str] = set()
    loaded: set[int] = set()
    with ExitStack() as stack:

        def opener(name: str):
            return stack.enter_context(
                (OUT / name).open("w", encoding="utf-8", newline="\n")
            )

        game_out = opener("game.tsv")
        review_out = opener("review.tsv")
        category_out = opener("game_category.tsv")
        link_out = {key: opener(part) for key, part in LINKS}

        with CATALOG.open(newline="", encoding="utf-8") as source:
            for row in csv.DictReader(source):
                stats["catalog_rows"] += 1
                identity = identify_game(row, loaded, stats)
                if identity is None:
                    continue
                appid, title = identity
                loaded.add(appid)
                game_out.write(game_line(row, appid, title, stats))
                write_associations(row, appid, lookups, link_out, stats)
                write_categories(row, appid, categories, category_out, stats)
                review = review_line(row, appid)
                if review is None:
                    stats["review_pair_incomplete"] += 1
                    continue
                review_out.write(review)
                stats["reviews"] += 1
    write_lookups(lookups, categories)
    stats["games"] = len(loaded)
    return loaded, lookups


def clean_players(loaded: set[int], stats: Counter) -> set[int]:
    seen: set[tuple[int, date]] = set()
    unmatched: set[int] = set()
    with (
        PLAYERS.open(newline="", encoding="utf-8-sig") as source,
        (OUT / "monthly_stage.tsv").open("w", encoding="utf-8", newline="\n") as out,
    ):
        for row in csv.DictReader(source):
            stats["player_rows"] += 1
            match = URL_APPID.search(row.get("URL") or "")
            if match is None:
                stats["player_bad_url"] += 1
                continue
            appid = int(match.group(1))
            if appid not in loaded:
                unmatched.add(appid)
                stats["player_unmatched_rows"] += 1
                continue
            month = parse_month(row)
            average = parse_decimal(row.get("Avg_players"))
            peak = parse_int(row.get("Peak_Players"))
            if (
                month is None
                or month.day != 1
                or (average is not None and average < 0)
                or (peak is not None and peak < 0)
                or (average is not None and peak is not None and average > peak)
            ):
                stats["player_invalid_rows"] += 1
                continue
            if (appid, month) in seen:
                stats["player_duplicate_rows"] += 1
                continue
            seen.add((appid, month))
            out.write(
                line(
                    appid,
                    month,
                    None if average is None else format(average, "f"),
                    peak,
                )
            )
            stats["player_loaded"] += 1
    return unmatched


def copy_block(seed, header: str, part: str) -> None:
    seed.write(header)
    with (OUT / part).open(encoding="utf-8") as handle:
        shutil.copyfileobj(handle, seed)
    seed.write("\\.\n\n")


RESET_SEQUENCES = (
    "SELECT setval(pg_get_serial_sequence('public.developer', 'developer_id'),\n"
    "       COALESCE((SELECT MAX(developer_id) FROM public.developer), 1));\n"
    "SELECT setval(pg_get_serial_sequence('public.publisher', 'publisher_id'),\n"
    "       COALESCE((SELECT MAX(publisher_id) FROM public.publisher), 1));\n"
    "SELECT setval(pg_get_serial_sequence('public.genre', 'genre_id'),\n"
    "       COALESCE((SELECT MAX(genre_id) FROM public.genre), 1));\n"
    "SELECT setval(pg_get_serial_sequence('public.tag', 'tag_id'),\n"
    "       COALESCE((SELECT MAX(tag_id) FROM public.tag), 1));\n"
)

COUNT_REPORT = (
    "SELECT 'game' AS table_name, count(*) FROM game\n"
    "UNION ALL SELECT 'review', count(*) FROM review\n"
    "UNION ALL SELECT 'developer', count(*) FROM developer\n"
    "UNION ALL SELECT 'publisher', count(*) FROM publisher\n"
    "UNION ALL SELECT 'genre', count(*) FROM genre\n"
    "UNION ALL SELECT 'tag', count(*) FROM tag\n"
    "UNION ALL SELECT 'category', count(*) FROM category\n"
    "UNION ALL SELECT 'game_tag', count(*) FROM game_tag\n"
    "UNION ALL SELECT 'monthly_player_stats', count(*) FROM monthly_player_stats;\n"
)


def write_seed(catalog_sha: str, players_sha: str) -> None:
    with (OUT / "seed.sql").open("w", encoding="utf-8", newline="\n") as seed:
        seed.write("\\set ON_ERROR_STOP on\n")
        seed.write(f"\\set catalog_sha '{catalog_sha}'\n")
        seed.write(f"\\set players_sha '{players_sha}'\n")
        seed.write(
            "SET search_path TO public;\n"
            "BEGIN;\n"
            "DO $$ BEGIN IF EXISTS (SELECT 1 FROM game) THEN "
            "RAISE EXCEPTION 'game is not empty: load into a fresh database'; "
            "END IF; END $$;\n\n"
            "INSERT INTO source_snapshot "
            "(source_name, source_url, dataset_version, file_sha256) VALUES\n"
            "  ('Steam Games Dataset (Artemiloff): games_march2025_cleaned.csv', "
            "'https://www.kaggle.com/datasets/artermiloff/steam-games-dataset', "
            "'2', :'catalog_sha'),\n"
            "  ('Steam Player Data (jackogozaly): Valve_Player_Data.csv', "
            "'https://www.kaggle.com/datasets/jackogozaly/steam-player-data', "
            "'1', :'players_sha');\n\n"
        )
        for table, columns, part in SECTIONS:
            copy_block(seed, f"COPY {table} ({columns}) FROM stdin;\n", part)
        seed.write(
            "CREATE TEMP TABLE monthly_stage (appid bigint, month date, "
            "avg_concurrent_players numeric, peak_concurrent_players bigint) "
            "ON COMMIT DROP;\n"
        )
        copy_block(
            seed,
            "COPY monthly_stage (appid, month, avg_concurrent_players, "
            "peak_concurrent_players) FROM stdin;\n",
            "monthly_stage.tsv",
        )
        seed.write(
            "INSERT INTO monthly_player_stats (appid, month, avg_concurrent_players, "
            "peak_concurrent_players, source_snapshot_id)\n"
            "SELECT s.appid, s.month, s.avg_concurrent_players, "
            "s.peak_concurrent_players,\n"
            "       (SELECT source_snapshot_id FROM source_snapshot "
            "WHERE file_sha256 = :'players_sha')\n"
            "FROM monthly_stage s;\n\n"
        )
        seed.write(RESET_SEQUENCES)
        seed.write("\nCOMMIT;\n\n")
        seed.write(COUNT_REPORT)


def main() -> int:
    for path in (CATALOG, PLAYERS):
        if not path.exists():
            print(f"Missing input: {path}")
            return 1
    OUT.mkdir(parents=True, exist_ok=True)
    stats: Counter = Counter()
    print("Hashing inputs...")
    catalog_sha, players_sha = sha256(CATALOG), sha256(PLAYERS)
    print(f"  catalog sha256: {catalog_sha}\n  players sha256: {players_sha}")
    print("Cleaning catalog...")
    loaded, lookups = clean_catalog(stats)
    print("Cleaning player data...")
    unmatched = clean_players(loaded, stats)
    write_seed(catalog_sha, players_sha)

    print("\nCounts:")
    for key in sorted(stats):
        print(f"  {key}: {stats[key]:,}")
    for key, table in lookups.items():
        print(f"  distinct {key}: {len(table):,}")
    print("\nChecks against the documented baseline:")
    checks = (
        ("games loaded", stats["games"], EXPECTED_GAMES),
        ("player rows read", stats["player_rows"], EXPECTED_PLAYER_ROWS),
        ("player rows loaded", stats["player_loaded"], EXPECTED_PLAYER_LOADED),
        (
            "player rows excluded",
            stats["player_unmatched_rows"],
            EXPECTED_PLAYER_EXCLUDED,
        ),
    )
    for label, actual, expected in checks:
        flag = "OK" if actual == expected else "DIFFERS"
        print(f"  {label}: {actual:,} (expected {expected:,}) {flag}")
    flag = "OK" if unmatched == EXPECTED_UNMATCHED else "DIFFERS"
    print(f"  unmatched AppIDs: {sorted(unmatched)} {flag}")
    print(f"\nWrote {OUT / 'seed.sql'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
