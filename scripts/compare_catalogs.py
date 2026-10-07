"""Measure alternative catalogs for the proposal; never modify raw inputs."""

import argparse
import ast
import csv
import gzip
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path


def keyed_json(path):
    """Stream a JSON object of AppID -> record with bounded buffering."""
    decoder = json.JSONDecoder()
    with path.open(encoding="utf-8") as source:
        buffer = source.read(1024 * 1024)
        position = buffer.index("{") + 1
        exhausted = False
        while True:
            try:
                while buffer[position].isspace() or buffer[position] == ",":
                    position += 1
                if buffer[position] == "}":
                    if buffer[position + 1 :].strip() or source.read().strip():
                        raise ValueError("Trailing JSON content")
                    return
                key, after_key = decoder.raw_decode(buffer, position)
                while buffer[after_key].isspace():
                    after_key += 1
                if buffer[after_key] != ":":
                    raise ValueError("Missing JSON separator")
                start_value = after_key + 1
                while buffer[start_value].isspace():
                    start_value += 1
                value, after_value = decoder.raw_decode(buffer, start_value)
            except (IndexError, json.JSONDecodeError):
                if exhausted:
                    raise ValueError("Incomplete JSON") from None
                extra = source.read(1024 * 1024)
                exhausted = not extra
                buffer = buffer[position:] + extra
                position = 0
                continue
            yield key, value
            position = after_value
            if position > 1024 * 1024:
                buffer = buffer[position:] + source.read(1024 * 1024)
                position = 0


def fingerprint(path):
    sha = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            sha.update(chunk)
    return {"file": path.name, "bytes": path.stat().st_size, "sha256": sha.hexdigest()}


def summary(records, player_ids):
    ids = Counter()
    present = Counter()
    problems = Counter()
    dates = []
    examples = []
    strategy = []
    eligible_ids = set()
    eligible_strategy = 0
    columns = set()
    types = Counter()
    rows = 0
    for record in records:
        rows += 1
        types[record.get("type", "not_exported")] += 1
        columns.update(record.get("columns", []))
        appid = record["appid"]
        if appid is None:
            problems["no_steam_appid"] += 1
            continue
        ids[appid] += 1
        for field in (
            "developers",
            "publishers",
            "genres",
            "tags",
            "price",
            "release_date",
            "positive",
            "negative",
        ):
            if (
                record.get(field) is not None
                and record[field] != []
                and record[field] != {}
                and record[field] != ""
            ):
                present[field] += 1
        raw_date = record.get("release_date")
        released = None
        if raw_date:
            for pattern in ("%Y-%m-%d", "%b %d, %Y", "%d %b, %Y"):
                try:
                    released = datetime.strptime(raw_date, pattern).date()
                    dates.append(released)
                    break
                except ValueError:
                    pass
            if released is None:
                problems["unparsed_release_date"] += 1
        positive, negative = record.get("positive"), record.get("negative")
        total = (
            positive + negative
            if positive is not None and negative is not None
            else None
        )
        if total == 0:
            problems["zero_positive_negative_total"] += 1
        if record.get("tags") in ([], {}, "", None):
            problems["no_tags"] += 1
        if "playtest" in record.get("name", "").casefold():
            problems["playtest_named_records"] += 1
        if released and released > datetime(2026, 10, 7).date():
            problems["release_after_inspection_date"] += 1
        eligible = (
            released is not None
            and released <= datetime(2026, 10, 7).date()
            and "playtest" not in record.get("name", "").casefold()
            and all(
                record.get(field)
                for field in ("name", "developers", "publishers", "genres", "tags")
            )
            and total is not None
            and total > 0
        )
        if eligible:
            eligible_ids.add(appid)
        if record.get("name") in ("Hades", "Hollow Knight", "Stardew Valley"):
            examples.append(
                {
                    k: record[k]
                    for k in (
                        "appid",
                        "name",
                        "release_date",
                        "price",
                        "currency",
                        "type",
                        "developers",
                        "publishers",
                        "genres",
                        "tags",
                        "positive",
                        "negative",
                        "review_percent",
                        "review_total",
                    )
                    if k in record
                }
            )
        if (
            released
            and released.year > 2020
            and "Strategy" in record.get("genres", [])
            and total
            and positive * 10 > total * 9
        ):
            if eligible:
                eligible_strategy += 1
            strategy.append(
                {
                    "appid": appid,
                    "name": record["name"],
                    "release_date": raw_date,
                    "positive": positive,
                    "negative": negative,
                }
            )
    return {
        "rows": rows,
        "application_types": dict(types),
        "distinct_steam_appids": len(ids),
        "duplicate_steam_appid_rows": sum(ids.values()) - len(ids),
        "columns": sorted(columns),
        "nonempty_fields": dict(present),
        "problems": dict(problems),
        "release_date_min": min(dates).isoformat() if dates else None,
        "release_date_max": max(dates).isoformat() if dates else None,
        "releases_after_2020": sum(day.year > 2020 for day in dates),
        "example_titles": examples,
        "post_2020_strategy_over_90_percent_count": len(strategy)
        if present["positive"]
        else None,
        "complete_metadata_tags_nonzero_reviews_released_nonplaytest_appids": len(
            eligible_ids
        ),
        "complete_subset_strategy_matches": eligible_strategy
        if present["positive"]
        else None,
        "complete_subset_monthly_join_appids": len(set(player_ids) & eligible_ids),
        "strategy_examples": sorted(
            strategy, key=lambda r: r["positive"] + r["negative"], reverse=True
        )[:5],
        "monthly_player_join": {
            "matched_appids": len(set(player_ids) & set(ids)),
            "unmatched_appids": sorted(set(player_ids) - set(ids)),
            "matched_rows": sum(appid in ids for appid in player_ids),
        },
    }


def fronkon_records(path):
    for key, row in keyed_json(path):
        yield {"appid": int(key), **row, "columns": list(row)}


def march_records(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            record = dict(row)
            for field in ("developers", "publishers", "genres", "tags"):
                record[field] = ast.literal_eval(row[field])
            for field in ("appid", "positive", "negative"):
                record[field] = int(row[field])
            record["price"] = float(row["price"])
            record["columns"] = list(row)
            yield record


def leinstay_records(path):
    with gzip.open(path, "rt", encoding="utf-8") as source:
        rows = json.load(source)
    for row in rows:
        yield {
            "appid": row.get("steam_appid"),
            "name": row["name"],
            "release_date": row.get("release_date"),
            "price": row.get("price_usd"),
            "developers": row.get("developers"),
            "publishers": row.get("publishers"),
            "genres": row.get("genres") or [],
            "tags": row.get("tags"),
            "positive": None,
            "negative": None,
            "review_percent": row.get("steam_reviews_percent"),
            "review_total": row.get("steam_reviews_count"),
            "columns": list(row),
        }


def vintage_records(path):
    with zipfile.ZipFile(path) as archive:
        with archive.open("steam_dataset_2025_csv/applications.csv") as source:
            for row in csv.DictReader(io.TextIOWrapper(source, encoding="utf-8")):
                yield {
                    "appid": int(row["appid"]),
                    "name": row["name"],
                    "type": row["type"],
                    "release_date": row["release_date"],
                    "price": row["mat_final_price"],
                    "currency": row["mat_currency"],
                    "genres": [],
                    "tags": None,
                    "positive": None,
                    "negative": None,
                    "columns": list(row),
                }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_directory", type=Path)
    parser.add_argument("player_csv", type=Path)
    args = parser.parse_args()
    with args.player_csv.open(encoding="utf-8-sig", newline="") as source:
        player_ids = [
            int(re.search(r"/app/(\d+)", r["URL"]).group(1))
            for r in csv.DictReader(source)
        ]
    out = {"inspected_on": "2026-10-07", "player_input": fingerprint(args.player_csv)}
    for label, filename, reader in (
        ("march_2025_cleaned", "games_march2025_cleaned.csv", march_records),
        ("fronkon_october_2026_json", "fronkon_games_2026.json", fronkon_records),
        ("leinstay_october_2026", "leinstay_2026-10-06.json.gz", leinstay_records),
        (
            "vintage_2025_applications_export",
            "vintage_csv_package.zip",
            vintage_records,
        ),
    ):
        path = args.data_directory / filename
        out[label] = {**fingerprint(path), **summary(reader(path), player_ids)}
    print(json.dumps(out, indent=2))
