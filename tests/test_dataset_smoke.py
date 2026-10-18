"""One real source row exercises the database reader and schema/chat pipeline."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from app.agent import ChatService
from app.contracts import LIMITATION
from app.database import read_session
from app.main import create_app
from app.settings import Settings
from fastapi.testclient import TestClient

from scripts.database import migrate
from tests.fakes import SchemaModel


@pytest.mark.integration
@pytest.mark.asyncio
async def test_real_catalog_row_reaches_reader_and_chat_schema(
    empty_database: Settings,
) -> None:
    fixture = json.loads(
        (Path(__file__).parent / "fixtures" / "march_stardew_valley.json").read_text()
    )
    source, row = fixture["source"], fixture["row"]
    assert (row["appid"], row["name"]) == ("413150", "Stardew Valley")
    migrate(empty_database)
    with psycopg.connect(
        **empty_database.connection_options(maintenance=True)
    ) as owner:
        assert owner.execute("SELECT count(*) FROM public.game").fetchone() == (0,)
        snapshot = owner.execute(
            "INSERT INTO public.source_snapshot "
            "(source_name, source_url, dataset_version, file_sha256) "
            "VALUES (%s, %s, %s, %s) RETURNING source_snapshot_id",
            (source["name"], source["url"], source["version"], source["file_sha256"]),
        ).fetchone()
        assert snapshot is not None
        snapshot_id = snapshot[0]
        # Explicit mapping for this known record only, not a general CSV loader.
        owner.execute(
            "INSERT INTO public.game (appid, title, release_date, windows, mac, "
            "linux, price, required_age, catalog_source_snapshot_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                int(row["appid"]),
                row["name"],
                date.fromisoformat(row["release_date"]),
                row["windows"] == "True",
                row["mac"] == "True",
                row["linux"] == "True",
                Decimal(row["price"]),
                int(row["required_age"]),
                snapshot_id,
            ),
        )
        owner.execute(
            "INSERT INTO public.review (appid, source_snapshot_id, "
            "positive_review_count, negative_review_count, num_reviews_total, "
            "pct_pos_total) VALUES (%s, %s, %s, %s, %s, %s)",
            (
                int(row["appid"]),
                snapshot_id,
                int(row["positive"]),
                int(row["negative"]),
                int(row["num_reviews_total"]),
                Decimal(row["pct_pos_total"]),
            ),
        )
        owner.execute(
            "INSERT INTO public.active_catalog (source_snapshot_id) VALUES (%s)",
            (snapshot_id,),
        )

    async with read_session(empty_database) as reader:
        identity = await reader.execute(
            "SELECT current_user AS role, current_setting('transaction_read_only') AS read_only"
        )
        assert await identity.fetchone() == {
            "role": empty_database.reader_user,
            "read_only": "on",
        }
        result = await reader.execute(
            "SELECT g.appid, g.title, g.release_date, g.windows, g.mac, g.linux, "
            "g.price, g.price_currency, g.required_age, r.positive_review_count, "
            "r.negative_review_count, r.count_pair_total, r.num_reviews_total, "
            "r.pct_pos_total, s.file_sha256 FROM public.active_game g "
            "JOIN public.active_review r USING (appid) "
            "JOIN public.source_snapshot s ON s.source_snapshot_id = r.source_snapshot_id"
        )
        assert await result.fetchall() == [
            {
                "appid": 413150,
                "title": "Stardew Valley",
                "release_date": date(2016, 2, 26),
                "windows": True,
                "mac": True,
                "linux": True,
                "price": Decimal("14.99"),
                "price_currency": None,
                "required_age": 0,
                "positive_review_count": 841413,
                "negative_review_count": 13440,
                "count_pair_total": 854853,
                "num_reviews_total": 733626,
                "pct_pos_total": Decimal("98"),
                "file_sha256": source["file_sha256"],
            }
        ]

    # The deterministic provider requests the real schema tool through LangChain.
    # No game-search tool exists yet, so this response must remain about metadata.
    model = SchemaModel()
    with TestClient(
        create_app(service=ChatService(empty_database, model=model))
    ) as client:
        response = client.post(
            "/api/chat", json={"message": "Show the database schema", "history": []}
        )
        assert response.status_code == 200
        payload = response.json()
        assert "game" in payload["answer"] and "review" in payload["answer"]
        assert payload["limitations"] == [LIMITATION]
        assert response.headers["x-request-id"] == payload["request_id"]
    assert model.calls == 2
