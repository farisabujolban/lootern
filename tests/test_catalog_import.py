"""Source retention, transactional failures, active selection, and explicit recovery."""

import csv
from pathlib import Path

import psycopg
import pytest
from app.settings import Settings
from psycopg import sql

from scripts.catalog_loader import CATALOG_FIELDS, ImportLoadError, import_file
from scripts.database import migrate

pytestmark = pytest.mark.integration


def catalog_file(path: Path, **changes: str) -> Path:
    row = dict.fromkeys(CATALOG_FIELDS, "")
    row.update(
        appid="100",
        name="Source Game",
        required_age="-1",
        price="0.00",
        developers="[' Studio ', 'Studio']",
        publishers="[]",
        genres="['Strategy']",
        tags="{'Strategy': 12}",
        positive="9",
        negative="1",
        num_reviews_total="55",
        pct_pos_total="-1",
        estimated_owners="0 - 20000",
        average_playtime_forever="10",
        median_playtime_forever="0",
        windows="True",
        mac="False",
        linux="",
    )
    row.update(changes)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CATALOG_FIELDS)
        writer.writeheader()
        writer.writerow(row)
    return path


def monthly_file(
    path: Path, *, peak: str = "20", appid: int = 100, average: str = "10.5"
) -> Path:
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=("URL", "Date", "Month_Year", "Avg_players", "Peak_Players"),
        )
        writer.writeheader()
        writer.writerow(
            dict(
                URL=f"https://steamcharts.com/app/{appid}",
                Date="2021-09-01",
                Month_Year="September 2021",
                Avg_players=average,
                Peak_Players=peak,
            )
        )
    return path


def test_import_retains_independent_measurements_and_selects_active_catalog(
    database: Settings,
    tmp_path: Path,
) -> None:
    first = catalog_file(tmp_path / "first.csv")
    result = import_file(database, "catalog", first)
    assert result["accepted"] == 1
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT count_pair_total,num_reviews_total,pct_pos_total,positive_percentage FROM public.active_review"
        ).fetchone() == (10, 55, None, 90)
        assert owner.execute(
            "SELECT required_age,release_date,price_currency,linux FROM public.active_game"
        ).fetchone() == (None, None, None, None)
        assert owner.execute(
            "SELECT average_playtime_minutes,average_playtime_quality,median_playtime_quality FROM public.active_game_snapshot_metrics"
        ).fetchone() == (None, "unverified_definition", "ambiguous_source_zero")
        assert owner.execute("SELECT name FROM public.developer").fetchall() == [
            ("Studio",)
        ]
    second = catalog_file(
        tmp_path / "second.csv", tags="{'Strategy': 20}", positive="8", negative="2"
    )
    import_file(database, "catalog", second)
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT source_tag_votes FROM public.game_tag ORDER BY source_tag_votes"
        ).fetchall() == [(12,), (20,)]
        assert owner.execute(
            "SELECT source_tag_votes FROM public.active_game_tag"
        ).fetchall() == [(20,)]
        assert owner.execute(
            "SELECT positive_percentage FROM public.active_review"
        ).fetchone() == (80,)
        assert owner.execute("SELECT count(*) FROM public.review").fetchone() == (2,)
    with psycopg.connect(**database.connection_options()) as reader:
        assert reader.execute(
            "SELECT count(*) FROM public.active_game_tag"
        ).fetchone() == (1,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege), reader.transaction():
            reader.execute("SELECT * FROM public.import_staging")


def test_incomplete_review_is_staged_without_losing_game_or_exported_fields(
    database: Settings,
    tmp_path: Path,
) -> None:
    path = catalog_file(tmp_path / "incomplete.csv", negative="")
    assert import_file(database, "catalog", path)["staged"] == 1
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute("SELECT count(*) FROM public.active_game").fetchone() == (
            1,
        )
        assert owner.execute("SELECT count(*) FROM public.review").fetchone() == (0,)
        staged = owner.execute(
            "SELECT reason,raw_fields FROM public.import_staging"
        ).fetchone()
        assert staged is not None
        reason, fields = staged
        assert reason == "incomplete_review_pair"
        assert fields["num_reviews_total"] == "55"
        assert fields["negative"] == ""


def test_noop_and_explicit_reprocessing_track_separate_executions(
    database: Settings,
    tmp_path: Path,
) -> None:
    path = catalog_file(tmp_path / "catalog.csv")
    import_file(database, "catalog", path)
    assert import_file(database, "catalog", path)["noop"] == 1
    with pytest.raises(ImportLoadError, match="explicit reprocessing"):
        import_file(database, "catalog", path, processing_version="fixed-v2")
    import_file(
        database, "catalog", path, processing_version="fixed-v2", reprocess=True
    )
    assert (
        import_file(database, "catalog", path, processing_version="fixed-v2")["noop"]
        == 1
    )
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT count(*) FROM public.source_snapshot"
        ).fetchone() == (1,)
        assert owner.execute(
            "SELECT state FROM public.import_attempt ORDER BY import_attempt_id"
        ).fetchall() == [
            ("succeeded",),
            ("noop",),
            ("failed",),
            ("succeeded",),
            ("noop",),
        ]


def test_failed_reprocessing_preserves_existing_measurements_and_stages_conflict(
    database: Settings,
    tmp_path: Path,
) -> None:
    path = catalog_file(tmp_path / "catalog.csv")
    import_file(database, "catalog", path)
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        owner.execute("UPDATE public.game_tag SET source_tag_votes=99")
    with pytest.raises(ImportLoadError, match="Conflicting"):
        import_file(database, "catalog", path, reprocess=True)
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT source_tag_votes FROM public.game_tag"
        ).fetchone() == (99,)
        assert owner.execute(
            "SELECT source_row,reason FROM public.import_staging"
        ).fetchone() == (2, "conflicting_catalog_measurement")
        assert owner.execute(
            "SELECT state FROM public.import_attempt ORDER BY import_attempt_id DESC LIMIT 1"
        ).fetchone() == ("failed",)


def test_fatal_record_rolls_back_entire_analytical_load_and_keeps_audit(
    database: Settings,
    tmp_path: Path,
) -> None:
    path = catalog_file(tmp_path / "bad.csv")
    with path.open("a") as stream:
        stream.write("broken,row\n")
    with pytest.raises(ImportLoadError):
        import_file(database, "catalog", path)
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT title FROM public.game WHERE appid=100"
        ).fetchone() == ("Test Game",)
        assert owner.execute("SELECT count(*) FROM public.review").fetchone() == (0,)
        assert owner.execute("SELECT state FROM public.import_attempt").fetchone() == (
            "failed",
        )


def test_unmatched_monthly_rows_are_reported_and_never_staged(
    database: Settings,
    tmp_path: Path,
) -> None:
    import_file(database, "catalog", catalog_file(tmp_path / "catalog.csv"))
    result = import_file(
        database, "monthly", monthly_file(tmp_path / "monthly.csv", appid=999)
    )
    assert result["excluded"] == 1
    assert result["unmatched_appids"] == [999]
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT count(*) FROM public.monthly_player_stats"
        ).fetchone() == (0,)
        assert owner.execute(
            "SELECT count(*) FROM public.import_staging"
        ).fetchone() == (0,)
        assert owner.execute(
            "SELECT count(*) FROM public.game WHERE appid=999"
        ).fetchone() == (0,)


def test_monthly_conflicts_require_a_source_conditional_correction(
    database: Settings,
    tmp_path: Path,
) -> None:
    import_file(database, "catalog", catalog_file(tmp_path / "catalog.csv"))
    import_file(database, "monthly", monthly_file(tmp_path / "first.csv"))
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        source = owner.execute(
            "SELECT source_snapshot_id FROM public.monthly_player_stats"
        ).fetchone()
        assert source is not None
        old_source = source[0]
    changed = monthly_file(tmp_path / "changed.csv", peak="30")
    with pytest.raises(ImportLoadError, match="Conflicting"):
        import_file(database, "monthly", changed)
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT peak_concurrent_players FROM public.monthly_player_stats"
        ).fetchone() == (20,)
        assert owner.execute("SELECT reason FROM public.import_staging").fetchone() == (
            "conflicting_monthly_measurement",
        )
    with pytest.raises(ImportLoadError):
        import_file(
            database,
            "monthly",
            changed,
            reprocess=True,
            correction_source=old_source + 100,
        )
    import_file(
        database, "monthly", changed, reprocess=True, correction_source=old_source
    )
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT peak_concurrent_players FROM public.monthly_player_stats"
        ).fetchone() == (30,)


def test_monthly_values_can_be_independently_missing(
    database: Settings, tmp_path: Path
) -> None:
    import_file(database, "catalog", catalog_file(tmp_path / "catalog.csv"))
    import_file(database, "monthly", monthly_file(tmp_path / "monthly.csv", average=""))
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT avg_concurrent_players,peak_concurrent_players FROM public.monthly_player_stats"
        ).fetchone() == (None, 20)


def test_hash_mismatch_never_registers_an_import(
    database: Settings, tmp_path: Path
) -> None:
    with pytest.raises(ImportLoadError, match="hash"):
        import_file(
            database,
            "catalog",
            catalog_file(tmp_path / "catalog.csv"),
            expected_hash="0" * 64,
        )
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        assert owner.execute(
            "SELECT count(*) FROM public.import_attempt"
        ).fetchone() == (0,)


def test_lookup_upgrade_preserves_associations_and_blocks_unprovenanced_tags(
    empty_database: Settings,
) -> None:
    migrate(empty_database, "0003_application_schema")
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        owner.execute("INSERT INTO public.game(appid,title) VALUES (100,'Keep')")
        owner.execute("INSERT INTO public.developer(name) VALUES ('Studio')")
        owner.execute("INSERT INTO public.game_developer VALUES (100,'Studio')")
        owner.execute("INSERT INTO public.tag(name) VALUES ('Strategy')")
        owner.execute("INSERT INTO public.game_tag VALUES (100,'Strategy',12)")
    with pytest.raises(Exception, match="Legacy tag associations"):
        migrate(empty_database)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert owner.execute("SELECT name FROM public.tag").fetchone() == ("Strategy",)
        # Explicitly archive/remove the unprovenanced test association before retry.
        owner.execute("DELETE FROM public.game_tag")
    migrate(empty_database)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert owner.execute(
            "SELECT name FROM public.game_developer JOIN public.developer USING(developer_id)"
        ).fetchone() == ("Studio",)
        owner.execute("DELETE FROM public.developer")
        assert owner.execute(
            "SELECT count(*) FROM public.game_developer"
        ).fetchone() == (0,)


def test_measurement_history_blocks_game_and_source_deletion(
    database: Settings, tmp_path: Path
) -> None:
    import_file(database, "catalog", catalog_file(tmp_path / "catalog.csv"))
    with psycopg.connect(**database.connection_options(maintenance=True)) as owner:
        for table in ("game", "source_snapshot"):
            with pytest.raises(psycopg.errors.ForeignKeyViolation), owner.transaction():
                owner.execute(
                    sql.SQL("DELETE FROM public.{}").format(sql.Identifier(table))
                )
