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
MAX_PRICE = Decimal("9999999999.99")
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


EXPECTED_CATALOG_SHA = (
    "04d8df2778aaa8f8b575934b7072d55224d37a2ded23e8261583f0fcf668dfab"
)
EXPECTED_PLAYERS_SHA = (
    "5b2e8381011d002411b361961fd1d43551ed4f0a4fa8fcf16e3f9318ce55c915"
)
MAX_PROBLEMS_SHOWN = 20


class Report:
    """Counts and problems found while cleaning. Any problem fails the run."""

    def __init__(self) -> None:
        self.stats: Counter = Counter()
        self.problems: list[str] = []

    def problem(self, appid, field_name, value, reason) -> None:
        self.stats["problems"] += 1
        if len(self.problems) < MAX_PROBLEMS_SHOWN:
            self.problems.append(f"appid {appid}: {field_name} = {value!r}: {reason}")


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


def parse_int(text: str | None) -> tuple[int | None, bool]:
    """Return (value, malformed). Blank text is missing: (None, False)."""
    text = (text or "").strip()
    if not text:
        return None, False
    try:
        return int(text), False
    except ValueError:
        pass
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None, True
    if not number.is_finite() or number != number.to_integral_value():
        return None, True
    return int(number), False


def parse_decimal(text: str | None) -> tuple[Decimal | None, bool]:
    """Return (value, malformed). Blank text is missing: (None, False)."""
    text = (text or "").strip()
    if not text:
        return None, False
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None, True
    return (value, False) if value.is_finite() else (None, True)


def read_number(row, key, appid, report, parser, low=None, high=None, sentinels=()):
    """Read one numeric field. Blank and listed sentinels become NULL.

    Any other value that is malformed or outside [low, high] is a problem.
    """
    value, malformed = parser(row[key])
    if malformed:
        report.problem(appid, key, row[key], "not a valid number")
        return None
    if value is None:
        return None
    if value in sentinels:
        report.stats[f"{key}_sentinel_to_null"] += 1
        return None
    if (low is not None and value < low) or (high is not None and value > high):
        report.problem(appid, key, row[key], "out of range")
        return None
    return value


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


def parse_release(text, appid, report):
    text = (text or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        report.problem(appid, "release_date", text, "not an ISO date")
        return None


def game_line(row, appid, title, report):
    price = read_number(
        row, "price", appid, report, parse_decimal, low=0, high=MAX_PRICE
    )
    age = read_number(
        row,
        "required_age",
        appid,
        report,
        parse_int,
        low=0,
        high=32767,
        sentinels=(-1,),
    )
    return line(
        appid,
        title,
        parse_release(row["release_date"], appid, report),
        parse_bool(row["windows"]),
        parse_bool(row["mac"]),
        parse_bool(row["linux"]),
        None if price is None else f"{price:.2f}",
        age,
        " ".join((row["short_description"] or "").split()) or None,
    )


def review_line(row, appid, report):
    positive = read_number(row, "positive", appid, report, parse_int, low=0)
    negative = read_number(row, "negative", appid, report, parse_int, low=0)
    if positive is None or negative is None:
        return None
    total = read_number(
        row, "num_reviews_total", appid, report, parse_int, low=0, sentinels=(-1,)
    )
    pct = read_number(
        row,
        "pct_pos_total",
        appid,
        report,
        parse_decimal,
        low=0,
        high=100,
        sentinels=(-1,),
    )
    pct_text = None if pct is None else format(pct, "f")
    return line(appid, positive, negative, total, pct_text)


def identify_game(row, loaded, report):
    where = f"row {report.stats['catalog_rows']}"
    appid, malformed = parse_int(row["appid"])
    if malformed or appid is None or appid <= 0:
        report.problem(where, "appid", row["appid"], "missing or invalid AppID")
        return None
    if appid in loaded:
        report.problem(appid, "appid", row["appid"], "duplicate AppID")
        return None
    title = (row["name"] or "").strip()
    if not title:
        report.problem(appid, "name", row["name"], "blank title")
        return None
    return appid, title


def write_associations(row, appid, lookups, link_out, report):
    for key, _ in LINKS:
        names, ok = parse_names(row[key])
        if not ok:
            report.problem(appid, key, row[key][:60], "unparseable collection")
        for name in names:
            ident = lookups[key].setdefault(name, len(lookups[key]) + 1)
            link_out[key].write(line(appid, ident))


def write_categories(row, appid, categories, category_out, report):
    names, ok = parse_names(row["categories"])
    if not ok:
        report.problem(appid, "categories", row["categories"][:60], "unparseable")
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


def clean_catalog(report):
    stats = report.stats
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
                identity = identify_game(row, loaded, report)
                if identity is None:
                    continue
                appid, title = identity
                loaded.add(appid)
                game_out.write(game_line(row, appid, title, report))
                write_associations(row, appid, lookups, link_out, report)
                write_categories(row, appid, categories, category_out, report)
                review = review_line(row, appid, report)
                if review is None:
                    stats["review_pair_incomplete"] += 1
                    continue
                review_out.write(review)
                stats["reviews"] += 1
    write_lookups(lookups, categories)
    stats["games"] = len(loaded)
    return loaded, lookups


def player_appid(row, report):
    match = URL_APPID.search(row.get("URL") or "")
    if match is None:
        report.problem("?", "URL", row.get("URL"), "no AppID in the URL")
        return None
    return int(match.group(1))


def read_player_values(row, appid, report):
    month = parse_month(row)
    average = read_number(row, "Avg_players", appid, report, parse_decimal, low=0)
    peak = read_number(row, "Peak_Players", appid, report, parse_int, low=0)
    if month is None or month.day != 1:
        report.problem(appid, "Date", row.get("Date"), "not a first-of-month date")
        return None
    if average is not None and peak is not None and average > peak:
        report.problem(
            appid, "Avg_players", row.get("Avg_players"), "average above peak"
        )
        return None
    return month, average, peak


def clean_players(loaded, report):
    stats = report.stats
    seen: set[tuple[int, date]] = set()
    unmatched: set[int] = set()
    with (
        PLAYERS.open(newline="", encoding="utf-8-sig") as source,
        (OUT / "monthly_stage.tsv").open("w", encoding="utf-8", newline="\n") as out,
    ):
        for row in csv.DictReader(source):
            stats["player_rows"] += 1
            appid = player_appid(row, report)
            if appid is None:
                continue
            if appid not in loaded:
                unmatched.add(appid)
                stats["player_unmatched_rows"] += 1
                continue
            values = read_player_values(row, appid, report)
            if values is None:
                continue
            month, average, peak = values
            if (appid, month) in seen:
                report.problem(appid, "Date", str(month), "duplicate month")
                continue
            seen.add((appid, month))
            average_text = None if average is None else format(average, "f")
            out.write(line(appid, month, average_text, peak))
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


def fingerprint_failures(catalog_sha, players_sha):
    failures = []
    pinned = (
        ("catalog", catalog_sha, EXPECTED_CATALOG_SHA),
        ("player data", players_sha, EXPECTED_PLAYERS_SHA),
    )
    for name, actual, expected in pinned:
        if actual != expected:
            failures.append(
                f"{name} fingerprint {actual} differs from pinned {expected}"
            )
    return failures


def result_failures(report, unmatched):
    stats = report.stats
    failures = []
    if stats["problems"]:
        failures.append(
            f"{stats['problems']} invalid value(s) found (see PROBLEM lines)"
        )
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
        if actual != expected:
            failures.append(f"{label}: {actual:,} (expected {expected:,})")
    if unmatched != EXPECTED_UNMATCHED:
        failures.append(
            f"unmatched AppIDs differ: {sorted(unmatched ^ EXPECTED_UNMATCHED)}"
        )
    return failures


def print_summary(report, lookups, unmatched):
    print("\nCounts:")
    for key in sorted(report.stats):
        print(f"  {key}: {report.stats[key]:,}")
    for key, table in lookups.items():
        print(f"  distinct {key}: {len(table):,}")
    print(f"  unmatched AppIDs: {sorted(unmatched)}")
    for item in report.problems:
        print(f"  PROBLEM {item}")


def fail(failures):
    print("\nFAILED: the seed was not written.")
    for failure in failures:
        print(f"  - {failure}")
    return 1


def main() -> int:
    for path in (CATALOG, PLAYERS):
        if not path.exists():
            print(f"Missing input: {path}")
            return 1
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "seed.sql").unlink(missing_ok=True)
    print("Hashing inputs...")
    catalog_sha, players_sha = sha256(CATALOG), sha256(PLAYERS)
    print(f"  catalog sha256: {catalog_sha}\n  players sha256: {players_sha}")
    failures = fingerprint_failures(catalog_sha, players_sha)
    if failures:
        return fail(failures)
    report = Report()
    print("Cleaning catalog...")
    loaded, lookups = clean_catalog(report)
    print("Cleaning player data...")
    unmatched = clean_players(loaded, report)
    print_summary(report, lookups, unmatched)
    failures = result_failures(report, unmatched)
    if failures:
        return fail(failures)
    write_seed(catalog_sha, players_sha)
    print(f"\nAll checks passed. Wrote {OUT / 'seed.sql'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
