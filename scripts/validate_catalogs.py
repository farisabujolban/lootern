"""Validate the two leading catalogs, preserving every input record."""

import argparse
import ast
import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

import numpy as np

NUMERIC = (
    "price",
    "positive",
    "negative",
    "required_age",
    "peak_ccu",
    "average_playtime_forever",
    "median_playtime_forever",
)
COLLECTIONS = ("developers", "publishers", "genres", "tags")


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


def rows(path, is_json):
    if is_json:
        for appid, row in keyed_json(path):
            yield {"appid": appid, **row}, list(row)
    else:
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            for row in reader:
                yield row, reader.fieldnames


def statistics(values):
    if not values:
        return {"n": 0, "assessment": "not assessable", "mean": None, "median": None}
    a = np.asarray(values, dtype=float)
    frequencies = Counter(values)
    frequency = max(frequencies.values())
    modes = sorted(k for k, v in frequencies.items() if v == frequency)
    return {
        "n": len(values),
        "mean": float(a.mean()),
        "median": float(np.median(a)),
        "min": float(a.min()),
        "max": float(a.max()),
        "standard_deviation": float(a.std()),
        "quantiles": {
            str(q): float(np.quantile(a, q)) for q in (0.01, 0.25, 0.75, 0.95, 0.99)
        },
        "mode_values": modes[:20] if frequency > 1 else [],
        "mode_tie_count": len(modes) if frequency > 1 else 0,
        "mode_frequency": frequency,
        "mode_note": "All values unique; no informative mode"
        if frequency == 1
        else "First 20 tied modes shown if more than 20",
        "constant": bool(a.min() == a.max()),
        "zero_count": int((a == 0).sum()),
    }


def validate(path, is_json, monthly_ids, as_of):
    n = 0
    columns = set()
    keys = Counter()
    row_hashes = set()
    duplicates = 0
    missing = Counter()
    types = defaultdict(Counter)
    schemas = Counter()
    conversions = Counter()
    violations = Counter()
    examples = defaultdict(list)
    numeric = defaultdict(list)
    extremes = defaultdict(list)
    genres = Counter()
    release_years = Counter()
    groups = defaultdict(Counter)
    patterns = Counter()
    titles = Counter()
    sentinels = defaultdict(Counter)
    header_duplicates = []
    strategy_matches = 0
    example_ids = {}
    for raw, header in rows(path, is_json):
        n += 1
        columns.update(raw)
        titles[str(raw.get("name", ""))] += 1
        if not is_json:
            header_duplicates = sorted(k for k, c in Counter(header).items() if c > 1)
            if None in raw or any(value is None for value in raw.values()):
                violations["inconsistent_csv_width"] += 1
        schemas[tuple(sorted(str(k) for k in raw))] += 1
        digest = hashlib.sha256(
            json.dumps(raw, sort_keys=True, ensure_ascii=False).encode()
        ).digest()
        if digest in row_hashes:
            duplicates += 1
        row_hashes.add(digest)
        for column, value in raw.items():
            types[str(column)][type(value).__name__] += 1
            if isinstance(value, str) and value.strip().casefold() in (
                "unknown",
                "n/a",
                "na",
                "null",
                "none",
            ):
                sentinels[str(column)][value.strip()] += 1
            if value is None or isinstance(value, str) and not value.strip():
                missing[str(column)] += 1
        try:
            appid = int(raw["appid"])
            if appid <= 0:
                raise ValueError("nonpositive AppID")
            keys[appid] += 1
        except (ValueError, TypeError):
            violations["invalid_appid"] += 1
            appid = None
        record = dict(raw)
        absent = []
        for field in COLLECTIONS:
            value = raw.get(field)
            if not is_json and value:
                try:
                    value = ast.literal_eval(value)
                except (ValueError, SyntaxError):
                    conversions[field] += 1
                    value = None
            if value in (None, [], {}, ""):
                absent.append(field)
                conversions[field + "_empty_collection"] += 1
            if value not in (None, [], {}, ""):
                expected = (dict, list) if field == "tags" else (list,)
                if not isinstance(value, expected) or not all(
                    isinstance(x, str) for x in value
                ):
                    violations[field + "_unexpected_structure"] += 1
                if isinstance(value, (dict, list)):
                    if any(not x.strip() for x in value):
                        violations[field + "_blank_member"] += 1
                if field == "tags" and isinstance(value, dict):
                    if any(
                        not isinstance(weight, (int, float))
                        or isinstance(weight, bool)
                        or weight < 0
                        for weight in value.values()
                    ):
                        violations["invalid_tag_weight"] += 1
            record[field] = value
        patterns["+".join(absent) or "none"] += 1
        if isinstance(record["genres"], list):
            genres.update(set(record["genres"]))
        released = None
        for pattern in ("%Y-%m-%d", "%b %d, %Y", "%d %b, %Y"):
            try:
                released = datetime.strptime(
                    raw.get("release_date", ""), pattern
                ).date()
                break
            except (ValueError, TypeError):
                pass
        if released is None:
            conversions["release_date"] += 1
        else:
            release_years[released.year] += 1
            if released > as_of:
                violations["future_release_observation_not_invalid_by_itself"] += 1
                if len(examples["future_release"]) < 5:
                    examples["future_release"].append(
                        {
                            "appid": appid,
                            "name": raw["name"],
                            "date": raw["release_date"],
                        }
                    )
        for field in NUMERIC:
            try:
                value = float(raw[field])
                if not math.isfinite(value):
                    raise ValueError("nonfinite")
                numeric[field].append(value)
                record[field] = value
                extremes[field].append((value, appid, raw.get("name")))
                if value < 0:
                    violations[field + "_negative"] += 1
                if field != "price" and value != int(value):
                    violations[field + "_fractional"] += 1
            except (ValueError, TypeError, KeyError):
                conversions[field] += 1
                record[field] = None
        for field in ("windows", "mac", "linux"):
            value = raw.get(field)
            if value not in (True, False, "True", "False"):
                violations[field + "_invalid_boolean"] += 1
        owner = raw.get("estimated_owners", "")
        try:
            lower, upper = (int(x.strip()) for x in owner.split("-"))
            if lower < 0 or upper < lower:
                violations["invalid_owner_interval"] += 1
            if lower == upper == 0:
                violations["zero_owner_interval_meaning_unresolved"] += 1
        except (ValueError, AttributeError):
            conversions["estimated_owners"] += 1
        positive, negative = record["positive"], record["negative"]
        total = (
            positive + negative
            if positive is not None and negative is not None
            else None
        )
        if (
            released
            and released.year > 2020
            and isinstance(record.get("genres"), list)
            and "Strategy" in record["genres"]
            and total
            and total > 0
            and positive * 10 > total * 9
        ):
            strategy_matches += 1
        if raw.get("name") in ("Hades", "Hollow Knight", "Stardew Valley"):
            example_ids[raw["name"]] = appid
        if total is not None:
            numeric["review_total"].append(total)
            if total > 0:
                numeric["positive_percent"].append(100 * positive / total)
        group = (
            "playtest_named"
            if "playtest" in str(raw.get("name", "")).casefold()
            else "other_names"
        )
        for grouping in (
            group,
            "post_2020" if released and released.year > 2020 else "older_or_unparsed",
        ):
            groups[grouping]["rows"] += 1
            groups[grouping]["no_tags"] += not record.get("tags")
            groups[grouping]["zero_review_total"] += total == 0
        if total == 0:
            violations["zero_review_total_meaning_unresolved"] += 1
        if not is_json and total is not None and int(raw["num_reviews_total"]) != total:
            violations["distinct_review_total_disagreement"] += 1
        if raw.get("name") in (
            "Hades",
            "Hollow Knight",
            "Stardew Valley",
            "Overwatch® 2",
        ):
            examples["known_titles"].append(
                {
                    k: record[k]
                    for k in (
                        "appid",
                        "name",
                        "release_date",
                        "price",
                        "positive",
                        "negative",
                        "developers",
                        "publishers",
                    )
                }
            )
    column_report = {
        column: {
            "observed_types": dict(types[column]),
            "absent_from_record": n - sum(types[column].values()),
            "null_or_blank": missing[column],
            "null_or_blank_percent": 100 * missing[column] / n,
            "potential_sentinel_strings_not_assumed_missing": dict(sentinels[column]),
            "empty_parsed_collection": conversions[column + "_empty_collection"]
            if column in COLLECTIONS
            else None,
            "empty_parsed_collection_percent": 100
            * conversions[column + "_empty_collection"]
            / n
            if column in COLLECTIONS
            else None,
        }
        for column in sorted(columns)
    }
    sensitivities = {}
    for field in ("price", "review_total"):
        a = np.asarray(numeric[field])
        cutoff = float(np.quantile(a, 0.99))
        kept = a[a <= cutoff]
        sensitivities[field] = {
            "rule": "Diagnostic only: exclude values strictly above full-data 99th percentile",
            "cutoff": cutoff,
            "excluded": int((a > cutoff).sum()),
            "full_mean": float(a.mean()),
            "sensitivity_mean": float(kept.mean()),
            "full_median": float(np.median(a)),
            "sensitivity_median": float(np.median(kept)),
        }
    result = {
        **fingerprint(path),
        "rows": n,
        "column_count_including_appid": len(columns),
        "column_report": column_report,
        "as_of": as_of.isoformat(),
        "example_appids": example_ids,
        "post_2020_strategy_over_90_percent_count": strategy_matches,
        "monthly_player_join": {
            "matched_appids": len(set(monthly_ids) & set(keys)),
            "matched_rows": sum(appid in keys for appid in monthly_ids),
            "unmatched_appids": sorted(set(monthly_ids) - set(keys)),
        },
        "record_schema_patterns": len(schemas),
        "duplicate_column_names": header_duplicates,
        "exact_duplicate_rows_beyond_first_including_appid": duplicates,
        "duplicate_appid_rows_beyond_first": sum(keys.values()) - len(keys),
        "repeated_title_rows_beyond_first_not_assumed_duplicates": sum(titles.values())
        - len(titles),
        "conversion_failures_and_empty_collections": dict(conversions),
        "domain_flags_and_unresolved_anomalies": dict(violations),
        "numeric_summaries": {
            field: statistics(values) for field, values in numeric.items()
        },
        "largest_records": {
            field: [
                {"value": v, "appid": i, "name": name}
                for v, i, name in sorted(values, reverse=True)[:5]
            ]
            for field, values in extremes.items()
        },
        "genre_game_frequencies": dict(genres.most_common()),
        "release_year_frequencies": dict(sorted(release_years.items())),
        "missing_collection_patterns": dict(patterns.most_common()),
        "subgroup_missingness": {k: dict(v) for k, v in groups.items()},
        "sensitivity_analysis": sensitivities,
        "examples": dict(examples),
    }
    return result, numeric


def plots(data, destination, as_of):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(12, 8), constrained_layout=True)
    for label, numeric in data.items():
        price = np.asarray(numeric["price"])
        counts = np.asarray(numeric["review_total"])
        axes[0, 0].hist(
            np.log10(1 + price),
            bins=np.linspace(0, 4, 41),
            histtype="step",
            label=label,
            density=True,
        )
        axes[0, 1].hist(
            np.log10(1 + counts),
            bins=np.linspace(0, 8, 41),
            histtype="step",
            label=label,
            density=True,
        )
        axes[1, 0].hist(
            numeric["positive_percent"],
            bins=np.linspace(0, 100, 21),
            histtype="step",
            label=label,
            density=True,
        )
        axes[1, 1].bar([label], [100 * np.sum(counts == 0) / len(counts)])
    for ax, title, xlabel in (
        (
            axes[0, 0],
            "Snapshot price distribution",
            "log10(1 + raw price); currency unverified",
        ),
        (
            axes[0, 1],
            "Review-count distribution",
            "log10(1 + positive + negative count)",
        ),
        (
            axes[1, 0],
            "Positive share where count total > 0",
            "Positive percentage; 5-point bins",
        ),
    ):
        ax.set(title=title, xlabel=xlabel, ylabel="Density")
        ax.legend()
    axes[1, 1].set(
        title="Zero count pairs: meaning unresolved", ylabel="Percent of all records"
    )
    fig.suptitle(f"Lootern catalog validation — full data, {as_of.isoformat()}")
    fig.savefig(destination, dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_directory", type=Path)
    parser.add_argument("output_directory", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 10, 7))
    args = parser.parse_args()
    args.output_directory.mkdir(parents=True, exist_ok=True)
    player_path = args.data_directory / "Valve_Player_Data.csv"
    with player_path.open(encoding="utf-8-sig", newline="") as source:
        monthly_ids = []
        for row in csv.DictReader(source):
            match = re.search(r"/app/(\d+)(?:/|$|[?#])", row["URL"])
            if not match:
                raise ValueError("Monthly-player row has no parseable AppID")
            monthly_ids.append(int(match.group(1)))
    report, distributions = {}, {}
    report["monthly_input"] = fingerprint(player_path)
    for label, filename, is_json in (
        ("March 2025", "games_march2025_cleaned.csv", False),
        ("Fronkon JSON", "fronkon_games_2026.json", True),
    ):
        report[label], distributions[label] = validate(
            args.data_directory / filename, is_json, monthly_ids, args.as_of
        )
    (args.output_directory / "validation-profile.json").write_text(
        json.dumps(report, separators=(",", ":")) + "\n"
    )
    plots(
        distributions,
        args.output_directory / "validation-distributions.png",
        args.as_of,
    )
