"""Inspect issue #35 catalogs without changing inputs or loading a database."""

import argparse
import ast
import csv
import hashlib
import json
import re
import time
from collections import Counter
from datetime import date
from pathlib import Path


def profile(catalog, players, newer):
    started = time.perf_counter()
    with players.open(encoding="utf-8-sig", newline="") as source:
        monthly_ids = [
            int(re.search(r"/app/(\d+)", row["URL"]).group(1))
            for row in csv.DictReader(source)
        ]
    ids = Counter()
    empty = Counter()
    invalid = Counter()
    parsed_empty = Counter()
    dates = []
    examples = {}
    strategy = []
    rows = 0
    zero_reviews = 0
    zero_price = 0
    review_disagreements = 0
    with catalog.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames
        for row in reader:
            rows += 1
            for column, value in row.items():
                if value is None or not value.strip():
                    empty[column] += 1
            try:
                appid = int(row["appid"])
                if appid <= 0:
                    raise ValueError("Nonpositive AppID")
                ids[appid] += 1
            except ValueError:
                invalid["appid"] += 1
                continue
            try:
                released = date.fromisoformat(row["release_date"])
                dates.append(released)
            except ValueError:
                released = None
                invalid["release_date"] += 1
            list_fields = ("developers", "publishers", "genres", "tags")
            lists = {}
            for field in list_fields:
                source_field = (
                    field
                    if newer
                    else {
                        "developers": "developer",
                        "publishers": "publisher",
                        "genres": "genres",
                        "tags": "steamspy_tags",
                    }[field]
                )
                try:
                    value = (
                        ast.literal_eval(row[source_field])
                        if newer
                        else [
                            item.strip()
                            for item in row[source_field].split(";")
                            if item.strip()
                        ]
                    )
                    expected = dict if newer and field == "tags" else list
                    if newer and field == "tags" and value == []:
                        value = {}
                    if not isinstance(value, expected) or not all(
                        isinstance(item, str) for item in value
                    ):
                        raise ValueError("Unexpected list/tag structure")
                    lists[field] = value
                    if not value:
                        parsed_empty[field] += 1
                except (ValueError, SyntaxError):
                    invalid[field] += 1
                    lists[field] = []
            pos_field = "positive" if newer else "positive_ratings"
            neg_field = "negative" if newer else "negative_ratings"
            positive, negative = int(row[pos_field]), int(row[neg_field])
            total = positive + negative
            zero_reviews += total == 0
            zero_price += float(row["price"]) == 0
            if newer:
                review_disagreements += int(row["num_reviews_total"]) != total
            record = {
                "appid": appid,
                "name": row["name"],
                "release_date": row["release_date"],
                "price": row["price"],
                "developers": lists["developers"],
                "publishers": lists["publishers"],
                "genres": lists["genres"],
                "tags": lists["tags"],
                "positive": positive,
                "negative": negative,
                "derived_positive_percent": 100 * positive / total if total else None,
            }
            if row["name"].casefold() in ("hades", "hollow knight", "stardew valley"):
                examples.setdefault(row["name"], []).append(record)
            if (
                released
                and released > date(2020, 12, 31)
                and "Strategy" in lists["genres"]
                and total
                and positive * 10 > total * 9
            ):
                strategy.append(record)
    digest = hashlib.sha256()
    with catalog.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "file": catalog.name,
        "bytes": catalog.stat().st_size,
        "sha256": digest.hexdigest(),
        "rows": rows,
        "columns": columns,
        "distinct_appids": len(ids),
        "duplicate_appid_rows": sum(ids.values()) - len(ids),
        "empty_cells": {column: empty[column] for column in columns},
        "invalid_fields": dict(invalid),
        "empty_parsed_collections": dict(parsed_empty),
        "release_date_min": min(dates).isoformat(),
        "release_date_max": max(dates).isoformat(),
        "releases_after_2020": sum(d > date(2020, 12, 31) for d in dates),
        "zero_review_total_rows": zero_reviews,
        "zero_price_rows": zero_price,
        "review_total_disagreement_rows": review_disagreements if newer else None,
        "monthly_player_join": {
            "matched_appids": len(set(monthly_ids) & set(ids)),
            "unmatched_appids": sorted(set(monthly_ids) - set(ids)),
            "matched_rows": sum(appid in ids for appid in monthly_ids),
            "unmatched_rows": sum(appid not in ids for appid in monthly_ids),
        },
        "example_titles": examples,
        "post_2020_strategy_over_90_percent_count": len(strategy),
        "strategy_examples_by_review_volume": sorted(
            strategy, key=lambda x: x["positive"] + x["negative"], reverse=True
        )[:10],
        "inspection_seconds": round(time.perf_counter() - started, 3),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old_catalog", type=Path)
    parser.add_argument("new_catalog", type=Path)
    parser.add_argument("players", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            {
                "inspected_on": "2026-10-07",
                "older_catalog": profile(args.old_catalog, args.players, newer=False),
                "march_2025_catalog": profile(
                    args.new_catalog, args.players, newer=True
                ),
            },
            indent=2,
        )
    )
