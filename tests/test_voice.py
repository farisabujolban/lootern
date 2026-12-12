import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from app import factory
from app.admission import AdmissionSettings
from app.agent import ChatService
from app.contracts import LIMITATION
from app.factory import create_app
from app.settings import Settings
from app.voice import Voice, VoiceDispatch, VoiceSettings
from fastapi import Response
from livekit import api
from pydantic import SecretStr, ValidationError

from tests.fakes import SchemaModel

SETTINGS = VoiceSettings.model_construct(
    enabled=True,
    api_key="test-key",
    api_secret=SecretStr("test-secret-for-voice-token-signing"),
)


@pytest.mark.parametrize(
    ("public_url", "origin"),
    [
        ("ws://127.0.0.1:7880/", "ws://127.0.0.1:7880"),
        ("ws://[::1]:7880", "ws://[::1]:7880"),
        ("wss://livekit.example", "wss://livekit.example"),
    ],
)
def test_voice_normalizes_browser_origins(public_url, origin):
    assert VoiceSettings(enabled=True, public_url=public_url).public_url == origin


@pytest.mark.parametrize(
    "public_url",
    [
        "http://livekit.example",
        "wss://livekit.example:invalid",
        "wss://livekit.example:65536",
        "wss://livekit.example:0",
        "wss://livekit.example:",
        "wss://[::1]livekit.example",
        "wss://livekit.example;other",
        "ws://livekit.example",
    ],
)
def test_voice_rejects_invalid_browser_origins(public_url):
    with pytest.raises(ValidationError, match="Set a LiveKit WebSocket origin"):
        VoiceSettings(enabled=True, public_url=public_url)


class Service:
    def __init__(self):
        self.messages = []

    async def answer(self, message):
        self.messages.append(message)
        return f"Answer for {message}"


@pytest.fixture
def dispatch(monkeypatch):
    create = AsyncMock()
    monkeypatch.setattr(
        api.agent_dispatch_service.AgentDispatchService, "create_dispatch", create
    )
    return create


def client(service, settings=SETTINGS):
    app = create_app(
        service=service,
        memory_enabled=True,
        voice_settings=settings,
        admission_settings=AdmissionSettings(requests=100),
    )
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    )


async def conversation(http):
    created = (await http.post("/api/conversations", json={})).json()
    return created["conversation_id"], {
        "Authorization": "Bearer " + created["capability"]
    }


def body(identifier, message, revision):
    return {
        "conversation_id": identifier,
        "message": message,
        "expected_revision": revision,
        "submission_id": str(uuid4()),
        "supports_clarification": True,
    }


async def start(http, identifier, bearer, dispatch):
    response = await http.post(f"/api/conversations/{identifier}/voice", headers=bearer)
    assert response.status_code == 200
    request = dispatch.call_args.args[0]
    metadata = VoiceDispatch.model_validate_json(request.metadata)
    return response.json(), {"Authorization": f"Voice {metadata.proof}"}


@pytest.mark.asyncio
async def test_four_turn_voice_smoke_flow_with_default_admission(dispatch):
    app = create_app(
        service=Service(),
        memory_enabled=True,
        voice_settings=SETTINGS,
        admission_settings=AdmissionSettings.model_construct(),
        clock=lambda: 100.0,
    )
    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as browser,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=("192.0.2.2", 123)),
            base_url="http://testserver",
        ) as worker,
    ):
        identifier, bearer = await conversation(browser)
        path = f"/api/conversations/{identifier}"
        messages = [
            "What does the game catalog contain?",
            "Which games have the best reviews?",
            "Which of those games run on Linux?",
            "Show the catalog again.",
        ]
        turns = [
            body(identifier, message, index) for index, message in enumerate(messages)
        ]

        first = await browser.post("/api/chat", json=turns[0], headers=bearer)
        assert first.status_code == 200
        assert (await browser.get(path, headers=bearer)).status_code == 200
        room, agent = await start(browser, identifier, bearer, dispatch)

        for turn in turns[1:3]:
            spoken = await worker.post("/api/chat", json=turn, headers=agent)
            assert spoken.status_code == 200
            assert (await browser.get(path, headers=bearer)).status_code == 200

        stopped = await browser.delete(f"{path}/voice/{room['room']}", headers=bearer)
        assert stopped.status_code == 204
        last = await browser.post("/api/chat", json=turns[3], headers=bearer)
        assert last.status_code == 200
        assert (await browser.get(path, headers=bearer)).status_code == 200

        final = await browser.get(path, headers=bearer)
        assert final.status_code == 200, final.json()
        assert final.json()["revision"] == 4
        assert [turn["submission_id"] for turn in final.json()["turns"]] == [
            turn["submission_id"] for turn in turns
        ]
        assert [turn["message"] for turn in final.json()["turns"]] == messages


@pytest.mark.asyncio
async def test_snapshot_quota_is_bounded_and_separate_from_chat_and_room_quota(
    dispatch,
):
    app = create_app(
        service=Service(),
        memory_enabled=True,
        voice_settings=SETTINGS,
        admission_settings=AdmissionSettings.model_construct(requests=4),
        clock=lambda: 100.0,
    )
    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as browser,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=("192.0.2.2", 123)),
            base_url="http://testserver",
        ) as worker,
    ):
        identifier, bearer = await conversation(browser)
        path = f"/api/conversations/{identifier}"
        _, agent = await start(browser, identifier, bearer, dispatch)

        assert (await browser.get(path)).status_code == 404
        for _ in range(2):
            assert (await browser.get(path, headers=bearer)).status_code == 200

        spoken = await worker.post(
            "/api/chat", json=body(identifier, "spoken", 0), headers=agent
        )
        assert spoken.status_code == 200

        for _ in range(2):
            assert (await browser.get(path, headers=bearer)).status_code == 200
        limited = await browser.get(path, headers=bearer)
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "rate_limited"
        assert limited.headers["retry-after"] == "60"
        assert limited.headers["cache-control"] == "no-store"
        assert (await worker.get(path, headers=bearer)).status_code == 200

        for submitter, headers in ((browser, bearer), (worker, agent)):
            blocked = await submitter.post(
                "/api/chat", json=body(identifier, "over quota", 1), headers=headers
            )
            assert blocked.status_code == 429
            assert blocked.json()["error"]["code"] == "rate_limited"


@pytest.mark.asyncio
async def test_text_voice_reconnect_and_text_share_the_same_turns(
    dispatch, monkeypatch
):
    service = ChatService(
        Settings.model_construct(analytical_tools=False), model=SchemaModel()
    )

    async def answer(message, **_kwargs):
        return f"Answer for {message}", [LIMITATION], []

    model_answer = AsyncMock(side_effect=answer)
    monkeypatch.setattr(service, "answer_with_activity", model_answer)
    async with client(service) as http:
        identifier, bearer = await conversation(http)
        first = body(identifier, "typed", 0)
        second = body(identifier, "voice follow-up", 1)
        third = body(identifier, "typed again", 2)
        assert (
            await http.post("/api/chat", json=first, headers=bearer)
        ).status_code == 200
        room, agent = await start(http, identifier, bearer, dispatch)
        accepted = await http.post("/api/chat", json=second, headers=agent)
        assert accepted.status_code == 200
        assert (
            await http.delete(
                f"/api/conversations/{identifier}/voice/{room['room']}", headers=bearer
            )
        ).status_code == 204
        _, new_agent = await start(http, identifier, bearer, dispatch)
        assert (
            await http.post("/api/chat", json=second, headers=agent)
        ).status_code == 404
        replay = await http.post("/api/chat", json=second, headers=new_agent)
        assert replay.json() == accepted.json()
        assert (
            await http.post("/api/chat", json=third, headers=bearer)
        ).status_code == 200
        snapshot = (
            await http.get(f"/api/conversations/{identifier}", headers=bearer)
        ).json()
        assert [turn["submission_id"] for turn in snapshot["turns"]] == [
            item["submission_id"] for item in (first, second, third)
        ]
        assert [call.args[0] for call in model_answer.await_args_list] == [
            "typed",
            "voice follow-up",
            "typed again",
        ]
        assert [call.kwargs["history"] for call in model_answer.await_args_list] == [
            [],
            [("typed", "Answer for typed")],
            [
                ("typed", "Answer for typed"),
                ("voice follow-up", "Answer for voice follow-up"),
            ],
        ]


@pytest.mark.asyncio
async def test_room_and_worker_access_are_scoped(dispatch):
    async with client(Service()) as http:
        identifier, bearer = await conversation(http)
        other, wrong = await conversation(http)
        headers_to_reject: tuple[dict[str, str], ...] = ({}, wrong)
        for headers in headers_to_reject:
            response = await http.post(
                f"/api/conversations/{identifier}/voice", headers=headers
            )
            assert response.status_code == 404
        dispatch.assert_not_called()
        room, agent = await start(http, identifier, bearer, dispatch)
        claims = api.TokenVerifier(
            SETTINGS.api_key, SETTINGS.api_secret.get_secret_value()
        ).verify(room["token"])
        assert claims.video and claims.video.room == room["room"]
        assert claims.video.can_publish_sources == ["microphone"]
        assert claims.identity.startswith("browser-")
        assert (
            await http.post(
                "/api/chat", json=body(other, "forbidden", 0), headers=agent
            )
        ).status_code == 404
        assert (
            await http.get(f"/api/conversations/{identifier}", headers=agent)
        ).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("voice_first", [False, True])
async def test_text_and_voice_compete_for_one_reservation(dispatch, voice_first):
    started, release = asyncio.Event(), asyncio.Event()

    class Blocking:
        async def answer(self, message):
            started.set()
            await release.wait()
            return f"Answer for {message}"

    async with client(Blocking()) as http:
        identifier, bearer = await conversation(http)
        _, agent = await start(http, identifier, bearer, dispatch)
        first, second = (agent, bearer) if voice_first else (bearer, agent)
        task = asyncio.create_task(
            http.post("/api/chat", json=body(identifier, "winner", 0), headers=first)
        )
        try:
            await asyncio.wait_for(started.wait(), 3)
            blocked = await http.post(
                "/api/chat", json=body(identifier, "loser", 0), headers=second
            )
            assert blocked.status_code == 409
            assert blocked.json()["error"]["code"] == "conversation_busy"
        finally:
            release.set()
        assert (await task).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["dictate", "read"])
async def test_speech_body_timeout_releases_proxy_slot(monkeypatch, endpoint):
    active, release = asyncio.Event(), asyncio.Event()

    async def proxy(_voice, _operation, content, _media_type):
        if content == b"Active reply":
            active.set()
            await release.wait()
        return Response(b"speech result")

    async def unfinished_body():
        yield b"partial"
        await asyncio.Event().wait()

    monkeypatch.setattr(Voice, "proxy", proxy)
    async with client(Service()) as http:
        held = asyncio.create_task(
            http.post("/api/voice/read", json={"answer": "Active reply"})
        )
        try:
            await asyncio.wait_for(active.wait(), 3)
            with monkeypatch.context() as mocks:
                mocks.setattr(factory, "SPEECH_BODY_RECEIVE_SECONDS", 0.05)
                timed_out = await asyncio.wait_for(
                    http.post(f"/api/voice/{endpoint}", content=unfinished_body()), 3
                )
            assert timed_out.status_code == 408
            assert timed_out.json()["error"]["code"] == "speech_upload_timeout"

            follow_up = await http.post("/api/voice/dictate", content=b"recording")
            assert follow_up.status_code == 200
            assert follow_up.content == b"speech result"
        finally:
            release.set()
            await held


@pytest.mark.asyncio
async def test_read_reply_stream_proxies_pcm_and_closes_speech_response(monkeypatch):
    closed = False

    @asynccontextmanager
    async def stream(_client, method, url, *, params, content, headers):
        nonlocal closed
        assert method == "POST"
        assert url.endswith("/speak")
        assert params == {"stream": "true"}
        assert content == b"Read this reply."
        assert headers["Content-Type"] == "text/plain; charset=utf-8"
        try:
            yield httpx.Response(200, content=b"\x00\x20\x00\xe0")
        finally:
            closed = True

    monkeypatch.setattr(httpx.AsyncClient, "stream", stream)
    async with client(Service()) as http:
        reply = await http.post(
            "/api/voice/read?stream=true", json={"answer": "Read this reply."}
        )
    assert reply.status_code == 200
    assert reply.headers["content-type"] == "application/octet-stream"
    assert reply.content == b"\x00\x20\x00\xe0"
    assert closed


@pytest.mark.asyncio
async def test_speech_failures_leave_committed_answer_and_next_turn_available(
    monkeypatch,
):
    async with client(Service()) as http:
        identifier, bearer = await conversation(http)
        accepted = await http.post(
            "/api/chat", json=body(identifier, "first", 0), headers=bearer
        )
        assert accepted.status_code == 200

        async def broken(*_args, **_kwargs):
            raise httpx.ReadTimeout("synthetic speech timeout")

        with monkeypatch.context() as mocks:
            mocks.setattr(httpx.AsyncClient, "post", broken)
            read = await http.request(
                "POST", "/api/voice/read", json={"answer": accepted.json()["answer"]}
            )
            dictate = await http.request(
                "POST", "/api/voice/dictate", content=b"recording"
            )
            assert read.status_code == dictate.status_code == 503
            assert read.json()["error"]["code"] == "voice_unavailable"

        snapshot = (
            await http.get(f"/api/conversations/{identifier}", headers=bearer)
        ).json()
        assert [turn["answer"] for turn in snapshot["turns"]] == ["Answer for first"]
        assert (
            await http.post(
                "/api/chat", json=body(identifier, "next", 1), headers=bearer
            )
        ).status_code == 200


@pytest.mark.asyncio
async def test_voice_defaults_off(dispatch):
    async with client(Service(), VoiceSettings.model_construct()) as http:
        identifier, bearer = await conversation(http)
        assert (await http.get("/api/voice")).json() == {"enabled": False}
        assert (
            await http.post(f"/api/conversations/{identifier}/voice", headers=bearer)
        ).status_code == 503
        dispatch.assert_not_called()
