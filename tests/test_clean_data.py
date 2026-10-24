"""Tests for scripts/clean_data.py: parsing rules, validation, and run gates."""

import csv
import importlib.util
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "clean_data.py"
spec = importlib.util.spec_from_file_location("clean_data", SCRIPT)
if spec is None or spec.loader is None:
    raise RuntimeError(f"cannot load {SCRIPT}")
clean_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clean_data)

CATALOG_HEADER = [
    "appid", "name", "release_date", "required_age", "price", "windows", "mac",
    "linux", "short_description", "developers", "publishers", "genres", "tags",
    "categories", "positive", "negative", "num_reviews_total", "pct_pos_total",
]  # fmt: skip
PLAYER_HEADER = [
    "Month_Year", "Avg_players", "Gain", "Percent_Gain", "Peak_Players", "URL",
    "Date", "Game_Name",
]  # fmt: skip


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def catalog_row(appid, name, **overrides):
    row = {
        "appid": str(appid), "name": name, "release_date": "2020-01-02",
        "required_age": "0", "price": "9.99", "windows": "True", "mac": "False",
        "linux": "False", "short_description": "d", "developers": "['Dev']",
        "publishers": "['Pub']", "genres": "['Strategy']",
        "tags": "{'Shooter': 5}", "categories": "['Single-player']",
        "positive": "90", "negative": "10", "num_reviews_total": "95",
        "pct_pos_total": "90",
    }  # fmt: skip
    row.update(overrides)
    return [row[column] for column in CATALOG_HEADER]


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(clean_data, "OUT", out)
    monkeypatch.setattr(clean_data, "CATALOG", tmp_path / "catalog.csv")
    monkeypatch.setattr(clean_data, "PLAYERS", tmp_path / "players.csv")
    return tmp_path


def test_parse_int_separates_missing_from_malformed():
    assert clean_data.parse_int("") == (None, False)
    assert clean_data.parse_int("  ") == (None, False)
    assert clean_data.parse_int("42") == (42, False)
    assert clean_data.parse_int("7.0") == (7, False)
    assert clean_data.parse_int("abc") == (None, True)
    assert clean_data.parse_int("1.5") == (None, True)
    assert clean_data.parse_int("nan") == (None, True)


def test_parse_decimal_separates_missing_from_malformed():
    assert clean_data.parse_decimal("") == (None, False)
    assert clean_data.parse_decimal("14.99") == (Decimal("14.99"), False)
    assert clean_data.parse_decimal("abc") == (None, True)
    assert clean_data.parse_decimal("NaN") == (None, True)


def test_read_number_turns_blank_and_sentinel_into_null_without_a_problem():
    report = clean_data.Report()
    parse = clean_data.parse_int
    assert clean_data.read_number({"x": ""}, "x", 1, report, parse, low=0) is None
    assert (
        clean_data.read_number(
            {"x": "-1"}, "x", 1, report, parse, low=0, sentinels=(-1,)
        )
        is None
    )
    assert report.stats["problems"] == 0
    assert report.stats["x_sentinel_to_null"] == 1


def test_read_number_reports_malformed_and_out_of_range_values():
    report = clean_data.Report()
    parse = clean_data.parse_decimal
    assert (
        clean_data.read_number({"price": "abc"}, "price", 730, report, parse, low=0)
        is None
    )
    assert (
        clean_data.read_number({"price": "-5"}, "price", 730, report, parse, low=0)
        is None
    )
    assert report.stats["problems"] == 2
    assert "appid 730: price = 'abc'" in report.problems[0]


def test_parse_names_handles_lists_dicts_and_empty_values():
    assert clean_data.parse_names("['A', ' B ', 'A']") == (["A", "B"], True)
    assert clean_data.parse_names("{'Farming Sim': 7706, 'RPG': 1}") == (
        ["Farming Sim", "RPG"],
        True,
    )
    assert clean_data.parse_names("[]") == ([], True)
    assert clean_data.parse_names("") == ([], True)
    assert clean_data.parse_names("not a list(") == ([], False)


def test_parse_names_never_executes_code():
    assert clean_data.parse_names("__import__('os').system('echo hi')") == ([], False)


def test_line_escapes_copy_text():
    assert clean_data.line("a\tb", None, "x\\y\n") == "a\\tb\t\\N\tx\\\\y\\n\n"


def test_parse_month_reads_iso_dates_then_month_names():
    assert clean_data.parse_month({"Date": "2021-09-01"}) == date(2021, 9, 1)
    assert clean_data.parse_month({"Date": "", "Month_Year": "September 2021"}) == date(
        2021, 9, 1
    )
    assert clean_data.parse_month({"Date": "x", "Month_Year": "y"}) is None


def test_fingerprint_failures_flag_a_mismatch():
    pinned = (clean_data.EXPECTED_CATALOG_SHA, clean_data.EXPECTED_PLAYERS_SHA)
    assert clean_data.fingerprint_failures(*pinned) == []
    failures = clean_data.fingerprint_failures("0" * 64, pinned[1])
    assert len(failures) == 1
    assert "catalog" in failures[0]


def test_clean_catalog_loads_games_and_maps_the_age_sentinel(workdir):
    write_csv(
        clean_data.CATALOG,
        CATALOG_HEADER,
        [
            catalog_row(10, "One"),
            catalog_row(20, "Two", genres="[]", required_age="-1"),
        ],
    )
    report = clean_data.Report()
    loaded, lookups = clean_data.clean_catalog(report)
    assert loaded == {10, 20}
    assert report.stats["problems"] == 0
    assert report.stats["required_age_sentinel_to_null"] == 1
    assert list(lookups["genres"]) == ["Strategy"]
    games = (clean_data.OUT / "game.tsv").read_text(encoding="utf-8").splitlines()
    assert games[1].split("\t")[7] == "\\N"


def test_clean_catalog_reports_malformed_values_with_the_appid(workdir):
    write_csv(
        clean_data.CATALOG,
        CATALOG_HEADER,
        [catalog_row(30, "Bad", price="free", positive="x")],
    )
    report = clean_data.Report()
    clean_data.clean_catalog(report)
    assert report.stats["problems"] == 2
    assert any("appid 30: price = 'free'" in problem for problem in report.problems)


def test_clean_catalog_rejects_a_duplicate_appid(workdir):
    write_csv(
        clean_data.CATALOG,
        CATALOG_HEADER,
        [catalog_row(1, "A"), catalog_row(1, "A again")],
    )
    report = clean_data.Report()
    loaded, _ = clean_data.clean_catalog(report)
    assert loaded == {1}
    assert report.stats["problems"] == 1


def test_clean_players_splits_matched_and_unmatched_rows(workdir):
    write_csv(
        clean_data.PLAYERS,
        PLAYER_HEADER,
        [
            [
                "September 2021",
                "100.5",
                "1",
                "+1%",
                "200",
                "https://steamcharts.com/app/10",
                "2021-09-01",
                "One",
            ],
            [
                "September 2021",
                "5",
                "1",
                "+1%",
                "9",
                "https://steamcharts.com/app/999",
                "2021-09-01",
                "Gone",
            ],
        ],
    )
    report = clean_data.Report()
    unmatched = clean_data.clean_players({10}, report)
    assert unmatched == {999}
    assert report.stats["player_loaded"] == 1
    assert report.stats["player_unmatched_rows"] == 1
    assert report.stats["problems"] == 0


def test_clean_players_reports_an_average_above_the_peak(workdir):
    write_csv(
        clean_data.PLAYERS,
        PLAYER_HEADER,
        [
            [
                "September 2021",
                "300",
                "1",
                "+1%",
                "200",
                "https://steamcharts.com/app/10",
                "2021-09-01",
                "One",
            ]
        ],
    )
    report = clean_data.Report()
    clean_data.clean_players({10}, report)
    assert report.stats["player_loaded"] == 0
    assert "appid 10: Avg_players" in report.problems[0]


def test_result_failures_report_problems_and_count_mismatches():
    report = clean_data.Report()
    report.problem(7, "price", "abc", "not a valid number")
    failures = clean_data.result_failures(report, set())
    assert any("invalid value" in failure for failure in failures)
    assert any("games loaded" in failure for failure in failures)
    assert any("unmatched AppIDs" in failure for failure in failures)


def test_main_stops_on_a_fingerprint_mismatch_and_removes_a_stale_seed(workdir, capsys):
    write_csv(clean_data.CATALOG, CATALOG_HEADER, [catalog_row(1, "A")])
    write_csv(clean_data.PLAYERS, PLAYER_HEADER, [])
    (clean_data.OUT / "seed.sql").write_text("stale", encoding="utf-8")
    assert clean_data.main() == 1
    assert not (clean_data.OUT / "seed.sql").exists()
    assert "fingerprint" in capsys.readouterr().out
