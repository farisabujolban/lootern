import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from app.admission import Admission, AdmissionError, AdmissionSettings
from app.contracts import AppError
from app.factory import create_app
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.types import ASGIApp
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

ADMISSION_ENVIRONMENT = {
    "requests": "CHAT_RATE_LIMIT_REQUESTS",
    "window_seconds": "CHAT_RATE_LIMIT_WINDOW_SECONDS",
    "max_runs": "CHAT_MAX_CONCURRENT_RUNS",
    "max_clients": "CHAT_RATE_LIMIT_MAX_CLIENTS",
}


@pytest.fixture
def admission_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[Path, Path]:
    for field, setting in ADMISSION_ENVIRONMENT.items():
        monkeypatch.delenv(setting, raising=False)
        monkeypatch.delenv(field, raising=False)
    root = tmp_path / ".env"
    override = tmp_path / ".env.override"
    monkeypatch.setitem(AdmissionSettings.model_config, "env_file", root)
    return root, override


class Clock:
    now = 100.0

    def __call__(self) -> float:
        return self.now


class Service:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def answer(self, message: str) -> str:
        self.calls.append(message)
        return "Schema answer."


def limits(**changes: int) -> AdmissionSettings:
    return AdmissionSettings(_env_file=None, **changes)  # type: ignore[call-arg]


def assert_rejection(response: httpx.Response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["retryable"] is True
    assert "provider_status" not in response.json()["error"]
    assert response.json()["request_id"] == response.headers["x-request-id"]
    assert response.headers["cache-control"] == "no-store"


def test_rate_before_parsing_and_rejections_do_not_refresh_window() -> None:
    clock = Clock()
    service = Service()
    app = create_app(
        service=service, admission_settings=limits(requests=2), clock=clock
    )
    with TestClient(app) as client:
        assert client.post("/api/chat", content="{").status_code == 422
        clock.now += 0.2
        assert client.post("/api/chat", json={"message": "ok"}).status_code == 200
        clock.now += 48
        rejected = client.post("/api/chat", content="not JSON")
        assert_rejection(rejected, 429, "rate_limited")
        assert rejected.headers["retry-after"] == "12"
        clock.now = 159.9
        assert client.post("/api/chat", json={}).headers["retry-after"] == "1"
        clock.now = 160  # The oldest attempt expires at the exact boundary.
        assert client.post("/api/chat", json={"message": "again"}).status_code == 200
        assert service.calls == ["ok", "again"]


async def test_client_keys_missing_addresses_forwarding_and_table_capacity() -> None:
    clock = Clock()
    service = Service()
    app = create_app(
        service=service,
        admission_settings=limits(requests=1, max_clients=2),
        clock=clock,
    )
    # Match the explicit untrusted-proxy configuration in the launch commands.
    # Uvicorn and Starlette annotate ASGI message dictionaries differently.
    server = cast(ASGIApp, ProxyHeadersMiddleware(cast(Any, app), trusted_hosts=[]))
    for address, expected in (
        ("127.0.0.1", 200),
        ("192.0.2.2", 200),
        ("192.0.2.3", 503),
    ):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server, client=(address, 123)),
            base_url="http://test",
        ) as client:
            response = await client.post("/api/chat", json={"message": "ok"})
            assert response.status_code == expected
            if expected == 503:
                assert_rejection(response, 503, "admission_capacity")
                assert "retry-after" not in response.headers
            else:
                response = await client.post(
                    "/api/chat",
                    json={"message": "ok"},
                    headers={"X-Forwarded-For": "198.51.100.1"},
                )
                assert_rejection(response, 429, "rate_limited")
    assert len(app.state.admission.clients) == 2
    clock.now += 60
    async with httpx.AsyncClient(
        # HTTPX supports a missing client at runtime despite its annotation.
        transport=httpx.ASGITransport(app=server, client=None),  # type: ignore[arg-type]
        base_url="http://test",
    ) as client:
        assert (
            await client.post("/api/chat", json={"message": "ok"})
        ).status_code == 200
        assert_rejection(
            await client.post("/api/chat", json={"message": "ok"}), 429, "rate_limited"
        )
    assert len(app.state.admission.clients) == 1


def test_atomic_rate_budget_and_bounded_expiration() -> None:
    clock = Clock()
    admission = Admission(limits(requests=10, max_clients=100), clock)

    def attempt(_index: int) -> bool:
        try:
            admission.check_rate("shared")
            return True
        except AdmissionError:
            return False

    with ThreadPoolExecutor(max_workers=16) as pool:
        assert sum(pool.map(attempt, range(100))) == 10
    assert len(admission.clients["shared"]) == 10
    for index in range(99):
        admission.check_rate(str(index))
    with pytest.raises(AdmissionError, match="Temporary request capacity"):
        admission.check_rate("new")
    assert len(admission.clients) == 100
    with pytest.raises(AdmissionError, match="Too many"):
        admission.check_rate("shared")  # Active entries have not been evicted.
    clock.now += 60
    admission.check_rate("new")
    assert len(admission.clients) == 37  # At most 64 expired keys per attempt.
    admission.check_rate("next")
    assert len(admission.clients) == 2


async def test_two_runs_reject_third_and_capacity_rejections_consume_rate() -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    class HeldService(Service):
        async def answer(self, message: str) -> str:
            self.calls.append(message)
            if len(self.calls) == 2:
                started.set()
            await release.wait()
            return "Done"

    service = HeldService()
    app = create_app(service=service, admission_settings=limits(requests=4))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = asyncio.create_task(client.post("/api/chat", json={"message": "one"}))
        second = asyncio.create_task(client.post("/api/chat", json={"message": "two"}))
        try:
            await asyncio.wait_for(started.wait(), 5)
            rejected = await client.post("/api/chat", json={"message": "three"})
            assert_rejection(rejected, 429, "concurrency_limit")
            assert "retry-after" not in rejected.headers
            assert len(service.calls) == 2
        finally:
            release.set()
            await asyncio.gather(first, second)
        assert app.state.admission.active_runs == 0
        assert (
            await client.post("/api/chat", json={"message": "four"})
        ).status_code == 200
        assert_rejection(
            await client.post("/api/chat", json={"message": "five"}),
            429,
            "rate_limited",
        )
        assert len(service.calls) == 3


@pytest.mark.parametrize("failure", ["service", "unexpected", "timeout", "cancel"])
async def test_slot_released_only_after_service_finishes(failure: str) -> None:
    started = asyncio.Event()
    cleanup = asyncio.Event()
    cancelled = asyncio.Event()

    class FailingService:
        async def answer(self, _message: str) -> str:
            started.set()
            if failure == "service":
                raise AppError("agent_unavailable", "Failed", 502)
            if failure == "unexpected":
                raise RuntimeError("Failed")
            if failure == "timeout":
                try:
                    await asyncio.wait_for(asyncio.Event().wait(), timeout=0)
                except TimeoutError as exc:
                    raise AppError("request_timeout", "Timed out", 504) from exc
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                await cleanup.wait()
                raise
            return "Unreachable"

    app = create_app(service=FailingService(), admission_settings=limits(max_runs=1))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        task = asyncio.create_task(client.post("/api/chat", json={"message": "one"}))
        if failure == "cancel":
            await asyncio.wait_for(started.wait(), 5)
            task.cancel()
            await asyncio.wait_for(cancelled.wait(), 5)
            try:
                assert app.state.admission.active_runs == 1
                assert_rejection(
                    await client.post("/api/chat", json={"message": "two"}),
                    429,
                    "concurrency_limit",
                )
            finally:
                cleanup.set()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            response = await task
            assert (
                response.status_code
                == {"service": 502, "unexpected": 500, "timeout": 504}[failure]
            )
        assert app.state.admission.active_runs == 0
        app.state.service = Service()
        assert (
            await client.post("/api/chat", json={"message": "next"})
        ).status_code == 200


@pytest.mark.parametrize("enable_docs", [False, True])
def test_nonchat_routes_do_not_consume_budget_and_logs_hide_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, enable_docs: bool
) -> None:
    (tmp_path / "index.html").write_text("<html>Chat</html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/test.js").write_text("export {}")
    app = create_app(
        service=Service(),
        web_dist=tmp_path,
        admission_settings=limits(requests=1),
        enable_docs=enable_docs,
    )
    with TestClient(app) as client:
        for _ in range(2):
            for url in ("/", "/health", "/assets/test.js"):
                assert client.get(url).status_code == 200
            for url in ("/docs", "/redoc", "/docs/oauth2-redirect", "/openapi.json"):
                assert client.get(url).status_code == (200 if enable_docs else 404)
        assert (
            client.post("/api/chat", json={"message": "private-question"}).status_code
            == 200
        )
        rejected = client.post("/api/chat", json={"message": "private-question"})
        assert_rejection(rejected, 429, "rate_limited")
        assert "private-question" not in caplog.text
        assert rejected.json()["request_id"] in caplog.text
        assert "rate_limited" in caplog.text


@pytest.mark.parametrize(
    "setting",
    ADMISSION_ENVIRONMENT.values(),
)
@pytest.mark.parametrize("value", ["0", "-1", "1.5", "invalid", ""])
def test_invalid_admission_settings_fail_without_credentials(
    monkeypatch: pytest.MonkeyPatch, setting: str, value: str
) -> None:
    monkeypatch.setenv(setting, value)
    with pytest.raises(ValidationError, match=setting):
        create_app(service=Service())


@pytest.mark.parametrize("setting", ADMISSION_ENVIRONMENT.values())
@pytest.mark.parametrize("file_index", [0, 1], ids=["root", "override"])
@pytest.mark.parametrize("assignment", ["", "="], ids=["bare", "empty"])
def test_valueless_admission_settings_fail_startup(
    monkeypatch: pytest.MonkeyPatch,
    admission_files: tuple[Path, Path],
    setting: str,
    file_index: int,
    assignment: str,
) -> None:
    if file_index == 1:
        monkeypatch.setitem(AdmissionSettings.model_config, "env_file", admission_files)
        admission_files[0].write_text(f"{setting}=1\n")
    admission_files[file_index].write_text(f"{setting}{assignment}\n")
    with pytest.raises(ValidationError, match=setting):
        create_app(service=Service())


@pytest.mark.parametrize(("field", "setting"), ADMISSION_ENVIRONMENT.items())
@pytest.mark.parametrize("override", ["dotenv", "process"])
def test_valid_higher_priority_values_override_bare_admission_settings(
    monkeypatch: pytest.MonkeyPatch,
    admission_files: tuple[Path, Path],
    field: str,
    setting: str,
    override: str,
) -> None:
    root, override_file = admission_files
    root.write_text(f"{setting}\n")
    if override == "dotenv":
        monkeypatch.setitem(AdmissionSettings.model_config, "env_file", admission_files)
        override_file.write_text(f"{setting}=1\n")
    else:
        monkeypatch.setenv(setting, "1")
    app = create_app(service=Service())
    assert getattr(app.state.admission.settings, field) == 1


def test_admission_defaults_and_source_precedence(
    monkeypatch: pytest.MonkeyPatch, admission_files: tuple[Path, Path]
) -> None:
    assert AdmissionSettings().model_dump() == {
        "requests": 10,
        "window_seconds": 60,
        "max_runs": 2,
        "max_clients": 10_000,
    }
    monkeypatch.setitem(AdmissionSettings.model_config, "env_file", admission_files)
    for value, file in enumerate(admission_files, start=1):
        file.write_text(
            "".join(
                f"{setting}={value}\n" for setting in ADMISSION_ENVIRONMENT.values()
            )
        )
        assert set(AdmissionSettings().model_dump().values()) == {value}
    for setting in ADMISSION_ENVIRONMENT.values():
        monkeypatch.setenv(setting, "3")
    assert set(AdmissionSettings().model_dump().values()) == {3}
    settings = AdmissionSettings(**dict.fromkeys(ADMISSION_ENVIRONMENT, 4))
    assert set(settings.model_dump().values()) == {4}


def test_message_boundaries_and_app_state_isolation() -> None:
    for _ in range(2):
        service = Service()
        with TestClient(
            create_app(service=service, admission_settings=limits(requests=4))
        ) as client:
            assert (
                client.post("/api/chat", json={"message": "x" * 4000}).status_code
                == 200
            )
            assert (
                client.post("/api/chat", json={"message": "x" * 4001}).status_code
                == 422
            )
            assert client.post("/api/chat", json={"message": "   "}).status_code == 422
            assert (
                client.post(
                    "/api/chat", json={"message": "ok", "history": [{}]}
                ).status_code
                == 422
            )
        assert service.calls == ["x" * 4000]


async def test_atomic_http_budget_and_rejected_body_not_read() -> None:
    service = Service()
    app = create_app(service=service, admission_settings=limits(requests=2))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        responses = await asyncio.gather(
            *(client.post("/api/chat", json={"message": "schema"}) for _ in range(20))
        )
        assert [response.status_code for response in responses].count(200) == 2
        assert [response.status_code for response in responses].count(429) == 18
        assert len(service.calls) == 2

        body_reads: list[bool] = []

        async def unread_body():
            body_reads.append(True)
            yield b"{}"

        assert_rejection(
            await client.post("/api/chat", content=unread_body()), 429, "rate_limited"
        )
        assert body_reads == []


async def test_memory_reservations_survive_cancellation_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from uuid import uuid4

    entered, cleaning, release_cleanup = (
        asyncio.Event(),
        asyncio.Event(),
        asyncio.Event(),
    )

    class Blocking:
        async def answer(self, message: str) -> str:
            entered.set()
            await asyncio.Event().wait()
            return "unreachable"

    app = create_app(
        service=Blocking(),
        memory_enabled=True,
        admission_settings=limits(requests=30, max_runs=1),
    )
    store = app.state.conversations
    real_delete = store.saver.adelete_thread

    async def delete(thread):
        cleaning.set()
        await release_cleanup.wait()
        await real_delete(thread)

    monkeypatch.setattr(store.saver, "adelete_thread", delete)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client,
    ):
        first = (await client.post("/api/conversations", json={})).json()
        second = (await client.post("/api/conversations", json={})).json()

        def payload(created):
            return {
                "conversation_id": created["conversation_id"],
                "submission_id": str(uuid4()),
                "expected_revision": 0,
                "message": "private",
            }

        first_headers = {"Authorization": "Bearer " + first["capability"]}
        task = asyncio.create_task(
            client.post("/api/chat", json=payload(first), headers=first_headers)
        )
        await entered.wait()
        same = await client.post(
            "/api/chat", json=payload(first), headers=first_headers
        )
        assert_rejection(same, 409, "conversation_busy")
        other = await client.post(
            "/api/chat",
            json=payload(second),
            headers={"Authorization": "Bearer " + second["capability"]},
        )
        assert_rejection(other, 429, "concurrency_limit")
        task.cancel()
        await cleaning.wait()
        assert app.state.admission.active_runs == 1
        assert store.entries[first["conversation_id"]].busy
        release_cleanup.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert app.state.admission.active_runs == 0
        assert not store.entries[first["conversation_id"]].busy
