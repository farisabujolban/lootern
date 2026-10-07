"""Profile the proposal's two primary CSV datasets without third-party packages."""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames
        rows = list(reader)
    if not rows:
        raise ValueError(f"No data rows in {path}")
    return columns, rows


def describe(path, columns, rows):
    return {
        "file": path.name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "row_count": len(rows),
        "columns": columns,
        "empty_values": {
            col: sum(not row[col].strip() for row in rows) for col in columns
        },
    }


def profile(games_path, players_path):
    game_columns, games = read_csv(games_path)
    player_columns, players = read_csv(players_path)
    game_ids = {int(row["appid"]) for row in games}
    app_ids = []
    for row in players:
        match = re.search(r"/app/(\d+)(?:/|$|[?#])", row["URL"])
        app_ids.append(int(match.group(1)) if match else None)
    dates = [datetime.strptime(row["Date"], "%Y-%m-%d").date() for row in players]
    months = [datetime.strptime(row["Month_Year"], "%B %Y").date() for row in players]
    game_summary = describe(games_path, game_columns, games)
    game_summary.update(
        {
            "distinct_appids": len(game_ids),
            "duplicate_appid_rows": len(games) - len(game_ids),
            "duplicate_title_rows": len(games) - len({row["name"] for row in games}),
            "release_date_min": min(row["release_date"] for row in games),
            "release_date_max": max(row["release_date"] for row in games),
            "releases_after_2020": sum(
                row["release_date"] > "2020-12-31" for row in games
            ),
            "example_appids": {
                name: [
                    int(row["appid"])
                    for row in games
                    if row["name"].casefold() == name.casefold()
                ]
                for name in ("Hades", "Hollow Knight", "Stardew Valley")
            },
            "semicolon_rows": {
                col: sum(";" in row[col] for row in games)
                for col in (
                    "developer",
                    "publisher",
                    "platforms",
                    "genres",
                    "steamspy_tags",
                )
            },
            "genres": sorted(
                {genre for row in games for genre in row["genres"].split(";")}
            ),
            "owner_ranges": dict(
                sorted(Counter(row["owners"] for row in games).items())
            ),
            "zero_playtime_rows": {
                col: sum(int(row[col]) == 0 for row in games)
                for col in ("average_playtime", "median_playtime")
            },
            "zero_review_total_rows": sum(
                int(row["positive_ratings"]) + int(row["negative_ratings"]) == 0
                for row in games
            ),
            "zero_price_rows": sum(float(row["price"]) == 0 for row in games),
            "price_min": min(float(row["price"]) for row in games),
            "price_max": max(float(row["price"]) for row in games),
        }
    )
    player_summary = describe(players_path, player_columns, players)
    known_ids = set(app_ids) - {None}
    player_summary.update(
        {
            "distinct_appids": len(known_ids),
            "unparsed_appid_rows": app_ids.count(None),
            "month_min": min(dates).isoformat(),
            "month_max": max(dates).isoformat(),
            "month_label_date_mismatches": sum(
                a != b for a, b in zip(dates, months, strict=True)
            ),
            "duplicate_appid_month_rows": len(players)
            - len(set(zip(app_ids, dates, strict=True))),
            "matched_catalog_appids": len(known_ids & game_ids),
            "unmatched_catalog_appids": sorted(known_ids - game_ids),
            "matched_catalog_rows": sum(appid in game_ids for appid in app_ids),
            "unmatched_catalog_rows": sum(appid not in game_ids for appid in app_ids),
        }
    )
    return {"steam_store_games": game_summary, "steam_player_data": player_summary}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("games_csv", type=Path)
    parser.add_argument("players_csv", type=Path)
    args = parser.parse_args()
    print(json.dumps(profile(args.games_csv, args.players_csv), indent=2))
