"""Circuit recovery, concurrency and public contracts without a live provider."""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Literal
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from app import model_execution
from app.agent import ChatService
from app.contracts import AppError
from app.factory import create_app
from app.model_execution import (
    CIRCUIT_COOLDOWN_JITTER_SECONDS,
    CIRCUIT_COOLDOWN_SECONDS,
    CIRCUIT_FAILURE_THRESHOLD,
    ModelCircuitBreaker,
    invoke_model,
)
from fastapi.testclient import TestClient

from tests.test_analytical_agent import config
from tests.test_model_execution import (
    PRIVATE_MARKER,
    AsyncModel,
    deadline_service,
    provider,
)
from tests.test_model_execution import (
    clock as clock,
)

MESSAGE = "AI chat is temporarily unavailable. Please try again shortly."


def open_circuit(circuit):
    for _ in range(CIRCUIT_FAILURE_THRESHOLD - circuit.failures):
        circuit.complete(circuit.acquire(), "failure")
    assert circuit.state == "open"


def unavailable(error):
    assert error.status == 503
    assert error.code == "model_temporarily_unavailable"
    assert error.message == MESSAGE and error.retryable
    assert error.provider_status is None


@pytest.mark.parametrize("fraction,expected", [(0, 24), (0.5, 30), (1, 36)])
def test_cooldown_bounds_stability_and_probe_admission(clock, fraction, expected):
    random_uniform = Mock(side_effect=lambda low, high: low + fraction * (high - low))
    circuit = ModelCircuitBreaker(clock=clock.monotonic, random_uniform=random_uniform)
    assert CIRCUIT_COOLDOWN_JITTER_SECONDS == 6
    assert not random_uniform.called
    open_circuit(circuit)
    opened_at = clock.now
    assert circuit.cooldown_seconds == expected
    random_uniform.assert_called_once_with(24, 36)

    for elapsed in (0, expected / 2, expected - 0.001):
        clock.now = opened_at + elapsed
        with pytest.raises(AppError) as caught:
            circuit.acquire()
        unavailable(caught.value)
        assert circuit.state == "open" and circuit.cooldown_seconds == expected
        random_uniform.assert_called_once_with(24, 36)

    clock.now = opened_at + expected
    permit = circuit.acquire()
    assert permit.probe and circuit.state == "half_open"
    for _ in range(20):
        with pytest.raises(AppError) as caught:
            circuit.acquire()
        unavailable(caught.value)
    random_uniform.assert_called_once_with(24, 36)
    circuit.complete(permit, "success")
    assert circuit.state == "closed" and circuit.failures == 0
    random_uniform.assert_called_once_with(24, 36)


def test_reopening_samples_fresh_cooldowns_without_escalation(clock):
    random_uniform = Mock(side_effect=[30, 36, 24, 30])
    circuit = ModelCircuitBreaker(clock=clock.monotonic, random_uniform=random_uniform)
    open_circuit(circuit)
    outcomes: list[tuple[Literal["failure", "excluded"], int]] = [
        ("failure", 36),
        ("failure", 24),
        ("excluded", 30),
    ]
    for count, (outcome, expected) in enumerate(outcomes, start=2):
        clock.now += circuit.cooldown_seconds
        probe = circuit.acquire()
        assert probe.probe
        circuit.complete(probe, outcome)
        assert circuit.state == "open" and circuit.opened_at == clock.now
        assert circuit.cooldown_seconds == expected
        assert circuit.failures == CIRCUIT_FAILURE_THRESHOLD
        with pytest.raises(AppError):
            circuit.acquire()
        assert random_uniform.call_count == count
        assert all(call.args == (24, 36) for call in random_uniform.call_args_list)


@pytest.mark.parametrize(
    "error",
    [
        *[provider(status, "bad") for status in (408, 500, 502, 503, 504)],
        httpx.ConnectError(PRIVATE_MARKER),
        httpx.ConnectTimeout(PRIVATE_MARKER),
        httpx.ReadTimeout(PRIVATE_MARKER),
        httpx.WriteTimeout(PRIVATE_MARKER),
    ],
)
async def test_qualifying_physical_attempts_open_at_threshold(
    clock, isolated_model_circuit, error
):
    circuit = isolated_model_circuit
    calls = 0

    async def fail(timeout):
        nonlocal calls
        calls += 1
        raise error

    assert CIRCUIT_FAILURE_THRESHOLD == 5 and CIRCUIT_COOLDOWN_SECONDS == 30
    for count in range(1, CIRCUIT_FAILURE_THRESHOLD + 1):
        # Seven seconds permits one physical call but cannot fit retry backoff.
        with pytest.raises(AppError) as caught:
            await invoke_model(clock.budget(7), fail)
        assert calls == count and circuit.failures == count
        assert circuit.state == ("open" if count == 5 else "closed")
    unavailable(caught.value)
    assert not clock.delays


async def test_retries_count_physical_attempts_and_stop_when_circuit_opens(
    clock, isolated_model_circuit
):
    calls = 0

    async def fail(timeout):
        nonlocal calls
        calls += 1
        raise provider(503)

    first, second = clock.budget(), clock.budget()
    with pytest.raises(AppError) as caught:
        await invoke_model(first, fail)
    assert caught.value.code == "provider_busy" and calls == 3
    with pytest.raises(AppError) as caught:
        await invoke_model(second, fail)
    unavailable(caught.value)
    assert calls == 5 and clock.delays == [2, 4, 2]
    assert first.retries == 2 and second.retries == 1
    assert isolated_model_circuit.state == "open"


@pytest.mark.parametrize(
    "error",
    [
        *[provider(status, "bad") for status in (400, 401, 402, 403, 404, 429)],
        httpx.PoolTimeout(PRIVATE_MARKER),
        httpx.ReadError(PRIVATE_MARKER),
        TimeoutError(PRIVATE_MARKER),
        ValueError(PRIVATE_MARKER),
        AppError("tool_failed", "Tool failed", 503),
        AppError("concurrency_limit", "Busy", 429),
        AppError("request_timeout", "Local deadline", 504),
        asyncio.CancelledError(),
    ],
)
async def test_excluded_outcomes_neither_increment_nor_reset_history(
    clock, isolated_model_circuit, error
):
    circuit = isolated_model_circuit
    circuit.complete(circuit.acquire(), "failure")

    async def fail(timeout):
        raise error

    for _ in range(7):
        with pytest.raises((AppError, asyncio.CancelledError)):
            await invoke_model(clock.budget(), fail)
    assert circuit.state == "closed" and circuit.failures == 1
    assert not clock.delays


async def test_success_resets_history_even_after_retried_failure(
    clock, isolated_model_circuit
):
    circuit = isolated_model_circuit
    for _ in range(3):
        circuit.complete(circuit.acquire(), "failure")
    calls = 0

    async def recover(timeout):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise provider(503)
        return "answer"

    assert await invoke_model(clock.budget(), recover) == "answer"
    assert calls == 2 and circuit.state == "closed" and circuit.failures == 0


async def test_open_requests_have_zero_provider_calls_and_retries(
    clock, isolated_model_circuit
):
    circuit = isolated_model_circuit
    open_circuit(circuit)
    clock.now += CIRCUIT_COOLDOWN_SECONDS - 0.001

    async def forbidden(timeout):
        raise AssertionError("Open circuits must not contact Gemini")

    budgets = [clock.budget() for _ in range(20)]
    results = await asyncio.gather(
        *(invoke_model(budget, forbidden) for budget in budgets),
        return_exceptions=True,
    )
    for error in results:
        unavailable(error)
    assert not clock.delays and all(budget.retries == 0 for budget in budgets)


async def test_one_concurrent_half_open_probe_and_successful_recovery(
    clock, isolated_model_circuit
):
    circuit = isolated_model_circuit
    open_circuit(circuit)
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    entered, release = asyncio.Event(), asyncio.Event()
    calls = 0

    async def probe(timeout):
        nonlocal calls
        calls += 1
        entered.set()
        await release.wait()
        return "recovered"

    pending = asyncio.create_task(invoke_model(clock.budget(), probe))
    await entered.wait()
    try:
        assert circuit.state == "half_open"
        results = await asyncio.gather(
            *(invoke_model(clock.budget(), probe) for _ in range(20)),
            return_exceptions=True,
        )
        for error in results:
            unavailable(error)
        assert calls == 1 and not clock.delays
    finally:
        release.set()
        await pending
    assert pending.result() == "recovered"
    assert circuit.state == "closed" and circuit.failures == 0
    assert await invoke_model(clock.budget(), probe) == "recovered" and calls == 2


@pytest.mark.parametrize(
    "error,qualifying",
    [
        (provider(503), True),
        (provider(504), True),
        (httpx.ReadTimeout(PRIVATE_MARKER), True),
        (provider(429), False),
        (provider(401), False),
        (ValueError(PRIVATE_MARKER), False),
        (AppError("tool_failed", "Tool failed", 503), False),
    ],
)
async def test_probe_failure_or_exclusion_reopens_without_retries_and_can_recover(
    clock, isolated_model_circuit, error, qualifying
):
    circuit = isolated_model_circuit
    open_circuit(circuit)
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    calls = 0

    async def fail(timeout):
        nonlocal calls
        calls += 1
        raise error

    budget = clock.budget()
    with pytest.raises(AppError) as caught:
        await invoke_model(budget, fail)
    if qualifying:
        unavailable(caught.value)
    assert calls == 1 and budget.retries == 0 and not clock.delays
    assert circuit.state == "open" and circuit.failures == CIRCUIT_FAILURE_THRESHOLD
    with pytest.raises(AppError):
        circuit.acquire()
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    permit = circuit.acquire()
    assert permit.probe
    circuit.complete(permit, "success")
    assert circuit.state == "closed" and circuit.failures == 0


async def test_cancelled_probe_holds_reservation_until_join_then_releases(
    clock, isolated_model_circuit
):
    circuit = isolated_model_circuit
    open_circuit(circuit)
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    entered, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def late(timeout):
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cleaning.set()
            await release.wait()
            return "Must not publish"

    pending = asyncio.create_task(invoke_model(clock.budget(), late))
    await entered.wait()
    pending.cancel()
    await cleaning.wait()
    try:
        assert circuit.state == "half_open"
        with pytest.raises(AppError) as caught:
            await invoke_model(clock.budget(), late)
        unavailable(caught.value)
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await pending
    assert circuit.state == "open" and circuit.failures == CIRCUIT_FAILURE_THRESHOLD
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    assert circuit.acquire().probe


@pytest.mark.parametrize("late_outcome", ["success", "failure"])
@pytest.mark.parametrize("during_probe", [False, True])
async def test_late_completions_cannot_change_recovery_generation(
    clock, isolated_model_circuit, late_outcome, during_probe
):
    circuit = isolated_model_circuit
    entered, release = asyncio.Event(), asyncio.Event()

    async def late(timeout):
        entered.set()
        await release.wait()
        if late_outcome == "failure":
            raise provider(503)
        return "old result"

    pending = asyncio.create_task(invoke_model(clock.budget(), late))
    await entered.wait()
    open_circuit(circuit)
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    probe = circuit.acquire()
    if not during_probe:
        circuit.complete(probe, "success")
        # New-generation history must survive an old success and old failure alike.
        circuit.complete(circuit.acquire(), "failure")
    release.set()
    if late_outcome == "failure":
        with pytest.raises(AppError) as caught:
            await pending
        unavailable(caught.value)
    else:
        assert await pending == "old result"
    if during_probe:
        assert circuit.state == "half_open"
        with pytest.raises(AppError):
            circuit.acquire()
        circuit.complete(probe, "success")
        assert circuit.state == "closed" and circuit.failures == 0
    else:
        assert circuit.state == "closed" and circuit.failures == 1
    assert not clock.delays


async def test_retry_waiting_during_open_and_recovery_cannot_bypass_circuit(
    monkeypatch, clock, isolated_model_circuit
):
    circuit = isolated_model_circuit
    sleeping, release = asyncio.Event(), asyncio.Event()
    calls = 0

    async def sleep(seconds):
        sleeping.set()
        await release.wait()

    async def fail(timeout):
        nonlocal calls
        calls += 1
        raise provider(503)

    monkeypatch.setattr(model_execution, "sleep", sleep)
    budget = clock.budget()
    pending = asyncio.create_task(invoke_model(budget, fail))
    await sleeping.wait()
    for _ in range(CIRCUIT_FAILURE_THRESHOLD - 1):
        circuit.complete(circuit.acquire(), "failure")
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    circuit.complete(circuit.acquire(), "success")
    release.set()
    with pytest.raises(AppError) as caught:
        await pending
    unavailable(caught.value)
    assert circuit.state == "closed" and calls == 1 and budget.retries == 0


async def test_probe_deadlines_apply_and_release_reservation(
    clock, isolated_model_circuit
):
    circuit = isolated_model_circuit
    open_circuit(circuit)
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    calls = []

    async def late(timeout):
        calls.append(timeout)
        clock.now += 8
        return "late"

    with pytest.raises(AppError) as caught:
        await invoke_model(clock.budget(7), late)
    assert caught.value.code == "execution_limit"
    assert calls == [6] and not clock.delays and circuit.state == "open"
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    assert circuit.acquire().probe


def test_probe_admission_is_safe_across_threads(clock, isolated_model_circuit):
    circuit = isolated_model_circuit
    open_circuit(circuit)
    clock.now += CIRCUIT_COOLDOWN_SECONDS

    def acquire(_):
        try:
            return circuit.acquire()
        except AppError:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        permits = list(pool.map(acquire, range(32)))
    assert len([permit for permit in permits if permit is not None]) == 1
    assert circuit.state == "half_open"


def test_circuits_start_independently_closed():
    first, second = ModelCircuitBreaker(), ModelCircuitBreaker()
    open_circuit(first)
    assert second.state == "closed" and second.failures == 0
    assert not second.acquire().probe


def test_transition_and_rejection_logs_are_safe(clock, caplog, isolated_model_circuit):
    circuit = isolated_model_circuit
    caplog.set_level(logging.INFO)
    open_circuit(circuit)
    with pytest.raises(AppError):
        circuit.acquire()
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    circuit.complete(circuit.acquire(), "excluded")
    clock.now += CIRCUIT_COOLDOWN_SECONDS
    circuit.complete(circuit.acquire(), "success")
    events = [r for r in caplog.records if hasattr(r, "event")]
    assert [r.state for r in events] == [
        "open",
        "open",
        "half_open",
        "open",
        "half_open",
        "closed",
    ]
    assert events[1].event == "model_circuit_rejected"
    assert events[-1].reason == "probe_succeeded"
    assert PRIVATE_MARKER not in caplog.text
    assert all(not hasattr(r, "exc_info") or r.exc_info is None for r in events)


@pytest.mark.parametrize("path", ["schema", "analytical"])
def test_both_agents_short_circuit_and_preserve_conversation_and_replay(
    monkeypatch, clock, isolated_model_circuit, path, tmp_path
):
    service, model = deadline_service(monkeypatch, path)
    (tmp_path / "index.html").write_text("<html><body>Lootern</body></html>")
    app = create_app(
        service=service, memory_enabled=True, enable_docs=True, web_dist=tmp_path
    )
    with TestClient(app) as client:
        created = client.post("/api/conversations", json={}).json()
        identifier = created["conversation_id"]
        headers = {"Authorization": "Bearer " + created["capability"]}
        payload = {
            "message": "First question",
            "conversation_id": identifier,
            "submission_id": str(uuid4()),
            "expected_revision": 0,
        }
        first = client.post("/api/chat", json=payload, headers=headers)
        assert first.status_code == 200
        entry = app.state.conversations.entries[identifier]
        prior = list(entry.turns)
        thread = entry.thread
        model_calls = model.calls
        open_circuit(isolated_model_circuit)
        payload.update(
            message=PRIVATE_MARKER, submission_id=str(uuid4()), expected_revision=1
        )
        failed = client.post("/api/chat", json=payload, headers=headers)
        assert failed.status_code == 503
        assert failed.json()["error"] == {
            "code": "model_temporarily_unavailable",
            "message": MESSAGE,
            "retryable": True,
        }
        assert not {"answer", "tables"} & failed.json().keys()
        assert "Retry-After" not in failed.headers
        assert entry.turns == prior and entry.thread == thread and entry.revision == 1
        assert not entry.busy and app.state.admission.active_runs == 0
        assert set(app.state.conversations.saver.storage) == {thread}
        replay = client.post("/api/chat", json=payload, headers=headers)
        assert replay.json() == failed.json()
        assert model.calls == model_calls and not clock.delays
        # A second service, with the other agent path, shares the same breaker.
        other_model = AsyncModel()
        other = ChatService(
            config().model_copy(update={"analytical_tools": path != "analytical"}),
            model=other_model,
        )
        app.state.service = other
        assert (
            client.post("/api/chat", json={"message": "Other path"}).json()["error"][
                "code"
            ]
            == "model_temporarily_unavailable"
        )
        assert other_model.calls == 0
        assert (
            client.get(f"/api/conversations/{identifier}", headers=headers).status_code
            == 200
        )
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/health").status_code == 200
        assert client.get("/").status_code == 200
        assert (
            client.delete(
                f"/api/conversations/{identifier}", headers=headers
            ).status_code
            == 204
        )
