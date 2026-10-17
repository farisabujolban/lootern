"""Typed source parsing and explicit transactional ingestion; never used at startup."""

import ast
import csv
import hashlib
import re
from collections.abc import Iterator
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import psycopg
from app.settings import Settings
from psycopg import sql
from psycopg.types.json import Jsonb

from scripts.schema_snapshot import maintenance_lock

CATALOG_HASH = "04d8df2778aaa8f8b575934b7072d55224d37a2ded23e8261583f0fcf668dfab"
MONTHLY_HASH = "5b2e8381011d002411b361961fd1d43551ed4f0a4fa8fcf16e3f9318ce55c915"
PROCESSING_VERSION = "march-monthly-v1"
SOURCES = {
    "catalog": (
        "march_catalog",
        "2",
        "https://www.kaggle.com/datasets/artermiloff/steam-games-dataset",
    ),
    "monthly": (
        "monthly_players",
        "1",
        "https://www.kaggle.com/datasets/jackogozaly/steam-player-data",
    ),
}
CATALOG_FIELDS = (
    "appid",
    "name",
    "release_date",
    "required_age",
    "price",
    "windows",
    "mac",
    "linux",
    "developers",
    "publishers",
    "genres",
    "tags",
    "positive",
    "negative",
    "num_reviews_total",
    "pct_pos_total",
    "estimated_owners",
    "average_playtime_forever",
    "median_playtime_forever",
)


class ImportLoadError(ValueError):
    """A recorded import failure, safe to show without source/connection contents."""


def fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def integer(value: str | int | None, *, sentinel: bool = False) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    number = int(value)
    if sentinel and number == -1:
        return None
    if number < 0 or number > 9223372036854775807:
        raise ValueError("Invalid integer measurement.")
    return number


def decimal(value: str | None) -> Decimal | None:
    if value is None or value.strip() == "":
        return None
    number = Decimal(value)
    if not number.is_finite() or number < 0:
        raise ValueError("Invalid decimal measurement.")
    return number


def names(value: str) -> list[str]:
    parsed = ast.literal_eval(value) if value.strip() else []
    if not isinstance(parsed, list) or any(
        not isinstance(item, str) for item in parsed
    ):
        raise ValueError("Expected a list of source names.")
    return sorted({item.strip() for item in parsed if item.strip()})


def tags(value: str) -> dict[str, int | None]:
    parsed = ast.literal_eval(value) if value.strip() else {}
    if parsed == []:
        return {}
    if not isinstance(parsed, dict):
        raise ValueError("Expected source tag votes.")
    result: dict[str, int | None] = {}
    for name, votes in parsed.items():
        if not isinstance(name, str) or isinstance(votes, bool):
            raise ValueError("Invalid source tag entry.")
        clean = name.strip()
        if not clean:
            continue
        if votes is not None and (not isinstance(votes, int) or votes < 0):
            raise ValueError("Source tag votes must be optional nonnegative integers.")
        if clean in result and result[clean] != votes:
            raise ValueError("Conflicting trimmed tag names.")
        result[clean] = votes
    return result


def boolean(value: str) -> bool | None:
    if not value.strip():
        return None
    if value not in {"True", "False"}:
        raise ValueError("Expected an explicit platform boolean.")
    return value == "True"


def owner_bounds(value: str) -> tuple[int | None, int | None]:
    if not value.strip():
        return None, None
    match = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", value)
    if match is None:
        raise ValueError("Expected an ownership interval.")
    lower, upper = integer(match[1]), integer(match[2])
    if lower is None or upper is None or lower > upper:
        raise ValueError("Invalid ownership interval.")
    return (None, None) if lower == upper == 0 else (lower, upper)


def playtime_reason(value: str) -> str:
    parsed = decimal(value)
    if parsed is None:
        return "missing_source_value"
    return "ambiguous_source_zero" if parsed == 0 else "unverified_definition"


def read_rows(
    path: Path, required: tuple[str, ...]
) -> Iterator[tuple[int, dict[str, str]]]:
    # The source contains long descriptions; those deferred fields are never loaded.
    csv.field_size_limit(16 * 1024 * 1024)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)) or not set(required) <= set(headers):
            raise ImportLoadError("Invalid or incomplete CSV headers.")
        for row_number, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise ImportLoadError(f"Malformed CSV at source row {row_number}.")
            yield row_number, {key: row[key] for key in required}


def parse_catalog(row: dict[str, str]) -> tuple[Any, ...]:
    appid = integer(row["appid"])
    title = row["name"].strip()
    if not appid or not title:
        raise ValueError("AppID and title are required.")
    age = integer(row["required_age"], sentinel=True)
    if age is not None and age > 32767:
        raise ValueError("Age exceeds its storage range.")
    exported_total = integer(row["num_reviews_total"], sentinel=True)
    percentage = (
        None if row["pct_pos_total"].strip() == "-1" else decimal(row["pct_pos_total"])
    )
    if percentage is not None and percentage > 100:
        raise ValueError("Invalid exported review percentage.")
    lower, upper = owner_bounds(row["estimated_owners"])
    price = decimal(row["price"])
    if price is not None and (
        price >= Decimal("10000000000") or price != price.quantize(Decimal("0.01"))
    ):
        raise ValueError("Price exceeds its exact decimal representation.")
    return (
        appid,
        title,
        date.fromisoformat(row["release_date"]) if row["release_date"] else None,
        age,
        price,
        boolean(row["windows"]),
        boolean(row["mac"]),
        boolean(row["linux"]),
        Jsonb(names(row["developers"])),
        Jsonb(names(row["publishers"])),
        Jsonb(names(row["genres"])),
        Jsonb(tags(row["tags"])),
        integer(row["positive"]),
        integer(row["negative"]),
        exported_total,
        percentage,
        lower,
        upper,
        playtime_reason(row["average_playtime_forever"]),
        playtime_reason(row["median_playtime_forever"]),
    )


def stage(
    connection: psycopg.Connection,
    attempt: int,
    row_number: int,
    appid: int | None,
    reason: str,
    raw: dict[str, Any],
) -> None:
    connection.execute(
        "INSERT INTO public.import_staging "
        "(import_attempt_id, source_row, appid, reason, raw_fields) VALUES (%s,%s,%s,%s,%s)",
        (attempt, row_number, appid, reason, Jsonb(raw)),
    )


def copy_catalog(
    connection: psycopg.Connection,
    path: Path,
    attempt: int,
    audit: psycopg.Connection,
    counts: dict[str, Any],
) -> None:
    connection.execute("""
        CREATE TEMP TABLE incoming_catalog (
            appid BIGINT PRIMARY KEY, title TEXT, release_date DATE, age SMALLINT,
            price NUMERIC, windows BOOLEAN, mac BOOLEAN, linux BOOLEAN,
            developers JSONB, publishers JSONB, genres JSONB, tags JSONB,
            positive BIGINT, negative BIGINT, exported_total BIGINT, percentage NUMERIC,
            lower_bound BIGINT, upper_bound BIGINT, average_reason TEXT, median_reason TEXT,
            source_row BIGINT
        ) ON COMMIT DROP
    """)
    seen: set[int] = set()
    with connection.cursor().copy("COPY incoming_catalog FROM STDIN") as copy:
        for row_number, raw in read_rows(path, CATALOG_FIELDS):
            counts["input"] += 1
            try:
                parsed = parse_catalog(raw)
                if parsed[0] in seen:
                    raise ValueError("Duplicate AppID.")
                seen.add(parsed[0])
            except (ValueError, SyntaxError, TypeError, InvalidOperation):
                stage(audit, attempt, row_number, None, "invalid_catalog_record", raw)
                raise ImportLoadError(
                    f"Invalid catalog record at source row {row_number}."
                ) from None
            if parsed[12] is None or parsed[13] is None:
                stage(
                    audit, attempt, row_number, parsed[0], "incomplete_review_pair", raw
                )
                counts["staged"] += 1
            copy.write_row((*parsed, row_number))


def catalog_conflicts(
    connection: psycopg.Connection, source: int, audit: psycopg.Connection, attempt: int
) -> int:
    conflicts = connection.execute(
        """
        SELECT i.source_row,i.appid FROM incoming_catalog i
        LEFT JOIN public.review r ON r.appid=i.appid AND r.source_snapshot_id=%s
        LEFT JOIN public.game_snapshot_metrics m ON m.appid=i.appid AND m.source_snapshot_id=%s
        WHERE (r.appid IS NOT NULL AND
            ROW(r.positive_review_count,r.negative_review_count,r.num_reviews_total,r.pct_pos_total)
            IS DISTINCT FROM ROW(i.positive,i.negative,i.exported_total,i.percentage))
        OR (m.appid IS NOT NULL AND
            (ROW(m.owners_lower,m.owners_upper,m.average_playtime_quality,m.median_playtime_quality)
            IS DISTINCT FROM ROW(i.lower_bound,i.upper_bound,i.average_reason,i.median_reason)
            OR m.average_playtime_minutes IS NOT NULL OR m.median_playtime_minutes IS NOT NULL
            OR COALESCE((SELECT jsonb_object_agg(t.name,j.source_tag_votes)
                FROM public.game_tag j JOIN public.tag t USING(tag_id)
                WHERE j.appid=i.appid AND j.source_snapshot_id=%s), '{}'::jsonb) <> i.tags))
        ORDER BY i.appid
    """,
        (source, source, source),
    ).fetchall()
    for row_number, appid in conflicts:
        row = connection.execute(
            "SELECT row_to_json(i) FROM incoming_catalog i WHERE appid=%s", (appid,)
        ).fetchone()
        stage(
            audit,
            attempt,
            row_number,
            appid,
            "conflicting_catalog_measurement",
            row[0] if row else {},
        )
    return len(conflicts)


def load_catalog(connection: psycopg.Connection, source: int) -> None:
    connection.execute(
        """
        INSERT INTO public.game (appid,title,release_date,required_age,price,windows,mac,linux,catalog_source_snapshot_id)
        SELECT appid,title,release_date,age,price,windows,mac,linux,%s FROM incoming_catalog
        ON CONFLICT (appid) DO UPDATE SET title=EXCLUDED.title, release_date=EXCLUDED.release_date,
            required_age=EXCLUDED.required_age, price=EXCLUDED.price, price_currency=NULL,
            windows=EXCLUDED.windows, mac=EXCLUDED.mac, linux=EXCLUDED.linux,
            catalog_source_snapshot_id=EXCLUDED.catalog_source_snapshot_id
    """,
        (source,),
    )
    for entity, field in (
        ("developer", "developers"),
        ("publisher", "publishers"),
        ("genre", "genres"),
    ):
        connection.execute(
            sql.SQL("""
            INSERT INTO public.{lookup} (name)
            SELECT DISTINCT jsonb_array_elements_text({field}) FROM incoming_catalog
            ON CONFLICT (name) DO NOTHING
        """).format(lookup=sql.Identifier(entity), field=sql.Identifier(field))
        )
        connection.execute(
            sql.SQL(
                "DELETE FROM public.{junction} WHERE appid IN (SELECT appid FROM incoming_catalog)"
            ).format(junction=sql.Identifier(f"game_{entity}"))
        )
        connection.execute(
            sql.SQL("""
            INSERT INTO public.{junction} (appid,{key})
            SELECT i.appid,l.{key} FROM incoming_catalog i
            CROSS JOIN LATERAL jsonb_array_elements_text(i.{field}) n(name)
            JOIN public.{lookup} l ON l.name=n.name
        """).format(
                junction=sql.Identifier(f"game_{entity}"),
                key=sql.Identifier(f"{entity}_id"),
                field=sql.Identifier(field),
                lookup=sql.Identifier(entity),
            )
        )
    connection.execute("""
        INSERT INTO public.tag (name) SELECT DISTINCT jsonb_object_keys(tags)
        FROM incoming_catalog ON CONFLICT (name) DO NOTHING
    """)
    connection.execute(
        """
        INSERT INTO public.game_tag (appid,tag_id,source_snapshot_id,source_tag_votes)
        SELECT i.appid,t.tag_id,%s,(v.value #>> '{}')::bigint FROM incoming_catalog i
        CROSS JOIN LATERAL jsonb_each(i.tags) v JOIN public.tag t ON t.name=v.key
        ON CONFLICT DO NOTHING
    """,
        (source,),
    )
    connection.execute(
        """
        INSERT INTO public.review (appid,source_snapshot_id,positive_review_count,negative_review_count,num_reviews_total,pct_pos_total)
        SELECT appid,%s,positive,negative,exported_total,percentage FROM incoming_catalog
        WHERE positive IS NOT NULL AND negative IS NOT NULL ON CONFLICT DO NOTHING
    """,
        (source,),
    )
    connection.execute(
        """
        INSERT INTO public.game_snapshot_metrics
            (appid,source_snapshot_id,owners_lower,owners_upper,average_playtime_quality,median_playtime_quality)
        SELECT appid,%s,lower_bound,upper_bound,average_reason,median_reason FROM incoming_catalog
        ON CONFLICT DO NOTHING
    """,
        (source,),
    )
    connection.execute(
        """
        INSERT INTO public.active_catalog (source_snapshot_id) VALUES (%s)
        ON CONFLICT (singleton) DO UPDATE SET source_snapshot_id=EXCLUDED.source_snapshot_id
    """,
        (source,),
    )


def copy_monthly(
    connection: psycopg.Connection,
    path: Path,
    counts: dict[str, Any],
    audit: psycopg.Connection,
    attempt: int,
) -> None:
    games = {
        row[0] for row in connection.execute("SELECT appid FROM public.active_game")
    }
    if not games:
        raise ImportLoadError(
            "Import and activate the catalog before monthly observations."
        )
    connection.execute("""
        CREATE TEMP TABLE incoming_monthly (
            source_row BIGINT, appid BIGINT, month DATE,
            average NUMERIC, peak BIGINT, raw_fields JSONB, PRIMARY KEY(appid,month)
        ) ON COMMIT DROP
    """)
    seen = set()
    unmatched = set()
    fields = ("URL", "Date", "Month_Year", "Avg_players", "Peak_Players")
    with connection.cursor().copy("COPY incoming_monthly FROM STDIN") as copy:
        for row_number, raw in read_rows(path, fields):
            counts["input"] += 1
            try:
                match = re.fullmatch(
                    r"https?://steamcharts\.com/app/(\d+)/?", raw["URL"]
                )
                if match is None:
                    raise ValueError("Invalid AppID URL.")
                appid = integer(match[1])
                if not appid:
                    raise ValueError("AppID must be positive.")
                if appid not in games:
                    unmatched.add(appid)
                    counts["excluded"] += 1
                    continue
                month = date.fromisoformat(raw["Date"])
                if month.day != 1 or month.strftime("%B %Y") != raw["Month_Year"]:
                    raise ValueError("Invalid reporting month.")
                average, peak = (
                    decimal(raw["Avg_players"]),
                    integer(raw["Peak_Players"]),
                )
                if average is not None and peak is not None and average > peak:
                    raise ValueError("Average exceeds peak.")
                if (appid, month) in seen:
                    raise ValueError("Duplicate game/month.")
                seen.add((appid, month))
            except (ValueError, InvalidOperation):
                stage(audit, attempt, row_number, None, "invalid_monthly_record", raw)
                raise ImportLoadError(
                    f"Invalid monthly record at source row {row_number}."
                ) from None
            copy.write_row((row_number, appid, month, average, peak, Jsonb(raw)))
    counts["unmatched_appids"] = sorted(unmatched)


def load_monthly(
    connection: psycopg.Connection,
    source: int,
    audit: psycopg.Connection,
    attempt: int,
    correction_source: int | None,
) -> int:
    conflicting = connection.execute("""
        SELECT i.source_row,i.appid,i.raw_fields,m.source_snapshot_id FROM incoming_monthly i
        JOIN public.monthly_player_stats m USING(appid,month)
        WHERE ROW(i.average,i.peak) IS DISTINCT FROM ROW(m.avg_concurrent_players,m.peak_concurrent_players)
    """).fetchall()
    blocked = [
        row
        for row in conflicting
        if correction_source is None or row[3] != correction_source
    ]
    for row_number, appid, raw, _ in blocked:
        stage(audit, attempt, row_number, appid, "conflicting_monthly_measurement", raw)
    if blocked:
        return len(blocked)
    connection.execute(
        """
        INSERT INTO public.monthly_player_stats (appid,month,avg_concurrent_players,peak_concurrent_players,source_snapshot_id)
        SELECT appid,month,average,peak,%s FROM incoming_monthly
        ON CONFLICT (appid,month) DO NOTHING
    """,
        (source,),
    )
    if correction_source is not None:
        connection.execute(
            """
            UPDATE public.monthly_player_stats m SET avg_concurrent_players=i.average,
                peak_concurrent_players=i.peak,source_snapshot_id=%s
            FROM incoming_monthly i WHERE m.appid=i.appid AND m.month=i.month
            AND m.source_snapshot_id=%s
            AND ROW(i.average,i.peak) IS DISTINCT FROM ROW(m.avg_concurrent_players,m.peak_concurrent_players)
        """,
            (source, correction_source),
        )
    return 0


def begin_attempt(
    audit: psycopg.Connection,
    kind: str,
    digest: str,
    version: str,
    reprocess: bool,
    correction_source: int | None,
) -> tuple[int, int, bool]:
    name, dataset_version, url = SOURCES[kind]
    source_row = audit.execute(
        """
        INSERT INTO public.source_snapshot (source_name,source_url,dataset_version,file_sha256)
        VALUES (%s,%s,%s,%s) ON CONFLICT (source_name,file_sha256)
        DO UPDATE SET source_name=EXCLUDED.source_name RETURNING source_snapshot_id
    """,
        (name, url, dataset_version, digest),
    ).fetchone()
    if source_row is None:
        raise RuntimeError("Artifact registration returned no identity.")
    source = source_row[0]
    previous = audit.execute(
        "SELECT processing_version,state FROM public.import_attempt WHERE source_snapshot_id=%s",
        (source,),
    ).fetchall()
    noop = not reprocess and any(
        state == "succeeded" and old == version for old, state in previous
    )
    attempt_row = audit.execute(
        """
        INSERT INTO public.import_attempt (source_snapshot_id,processing_version,state,options)
        VALUES (%s,%s,%s,%s) RETURNING import_attempt_id
    """,
        (
            source,
            version,
            "noop" if noop else "running",
            Jsonb(dict(reprocess=reprocess, expected_monthly_source=correction_source)),
        ),
    ).fetchone()
    if attempt_row is None:
        raise RuntimeError("Attempt registration returned no identity.")
    if (
        not reprocess
        and not noop
        and any(state == "succeeded" and old != version for old, state in previous)
    ):
        audit.execute(
            "UPDATE public.import_attempt SET state='failed', finished_at=CURRENT_TIMESTAMP, "
            "failure_reason='explicit_reprocessing_required' WHERE import_attempt_id=%s",
            (attempt_row[0],),
        )
        raise ImportLoadError(
            "Previously imported artifact with changed processing; use explicit reprocessing."
        )
    return source, attempt_row[0], noop


def apply_records(
    connection: psycopg.Connection,
    audit: psycopg.Connection,
    attempt: int,
    source: int,
    kind: str,
    path: Path,
    counts: dict[str, Any],
    correction_source: int | None,
) -> None:
    if kind == "catalog":
        copy_catalog(connection, path, attempt, audit, counts)
        counts["conflicts"] = catalog_conflicts(connection, source, audit, attempt)
        if not counts["conflicts"]:
            load_catalog(connection, source)
    else:
        copy_monthly(connection, path, counts, audit, attempt)
        counts["conflicts"] = load_monthly(
            connection, source, audit, attempt, correction_source
        )


def import_file(
    settings: Settings,
    kind: str,
    path: Path,
    *,
    processing_version: str = PROCESSING_VERSION,
    reprocess: bool = False,
    correction_source: int | None = None,
    expected_hash: str | None = None,
) -> dict[str, Any]:
    if correction_source is not None and (kind != "monthly" or not reprocess):
        raise ValueError("Monthly corrections require explicit reprocessing.")
    if kind not in SOURCES or not processing_version.strip():
        raise ValueError("Unknown source or empty processing version.")
    digest = fingerprint(path)
    if expected_hash is not None and digest != expected_hash:
        raise ImportLoadError(
            "Source hash differs from the pinned artifact; nothing was loaded."
        )
    counts = dict(input=0, accepted=0, excluded=0, staged=0, conflicts=0)
    with (
        maintenance_lock(settings),
        psycopg.connect(
            **settings.connection_options(maintenance=True), autocommit=True
        ) as audit,
        psycopg.connect(**settings.connection_options(maintenance=True)) as connection,
    ):
        source, attempt, noop = begin_attempt(
            audit, kind, digest, processing_version, reprocess, correction_source
        )
        if noop:
            audit.execute(
                "UPDATE public.import_attempt SET finished_at=CURRENT_TIMESTAMP WHERE import_attempt_id=%s",
                (attempt,),
            )
            return {**counts, "noop": 1}
        try:
            with connection.transaction():
                apply_records(
                    connection,
                    audit,
                    attempt,
                    source,
                    kind,
                    path,
                    counts,
                    correction_source,
                )
                counts["staged"] += counts["conflicts"]
                if counts["conflicts"]:
                    raise ImportLoadError(
                        "Conflicting measurements staged; analytical changes rolled back."
                    )
                if expected_hash is not None:
                    expected_counts = (89618, 0) if kind == "catalog" else (5271, 533)
                    if (counts["input"], counts["excluded"]) != expected_counts:
                        raise ImportLoadError(
                            "Parsed coverage differs from the pinned source baseline."
                        )
                # Verify the same bytes were parsed before publishing any analytical changes.
                if fingerprint(path) != digest:
                    raise ImportLoadError("Source file changed while importing.")
                counts["accepted"] = counts["input"] - counts["excluded"]
                connection.execute(
                    """
                    UPDATE public.import_attempt SET state='succeeded',finished_at=CURRENT_TIMESTAMP,
                        counts=%s WHERE import_attempt_id=%s
                """,
                    (Jsonb(counts), attempt),
                )
        except Exception as exc:
            counts["accepted"] = 0
            audit.execute(
                """
                UPDATE public.import_attempt SET state='failed',finished_at=CURRENT_TIMESTAMP,
                    counts=%s,failure_reason=%s WHERE import_attempt_id=%s
            """,
                (Jsonb(counts), type(exc).__name__, attempt),
            )
            raise
    return counts
