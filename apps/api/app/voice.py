"""Room admission and a bounded proxy to the separate CPU speech service."""

import asyncio
import re
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from anyio import CancelScope
from fastapi import FastAPI, Header, Request, Response
from fastapi.responses import StreamingResponse
from livekit import api
from pydantic import BaseModel, Field, SecretStr, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.background import BackgroundTask

from .admission import Admission, AdmissionSettings
from .contracts import AppError
from .conversations import Conversations, unavailable
from .settings import ROOT

DICTATION_BYTES = 1024 * 1024
SESSION_SECONDS = 1800
WEBSOCKET_AUTHORITY = re.compile(r"(?:[A-Za-z0-9.-]+|\[[A-Fa-f0-9:.]+\])(?::[0-9]+)?")


class VoiceSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LOOTERN_VOICE_",
        env_file=ROOT / ".env",
        extra="ignore",
        hide_input_in_errors=True,
    )
    enabled: bool = False
    livekit_url: str = "http://127.0.0.1:7880"
    public_url: str = "ws://127.0.0.1:7880"
    api_key: str = ""
    api_secret: SecretStr = SecretStr("")
    speech_url: str = "http://127.0.0.1:8091"
    max_sessions: int = Field(default=2, ge=1, le=2)

    @field_validator("public_url")
    @classmethod
    def browser_origin(cls, value: str, info: ValidationInfo) -> str:
        if not info.data.get("enabled"):
            return value
        error = "Set a LiveKit WebSocket origin, using wss outside loopback."
        try:
            url = urlsplit(value)
            port = url.port
        except ValueError:
            raise ValueError(error) from None
        if (
            url.scheme not in {"ws", "wss"}
            or not url.hostname
            or url.path not in {"", "/"}
            or url.query
            or url.fragment
            or WEBSOCKET_AUTHORITY.fullmatch(url.netloc) is None
            or port == 0
            or (
                url.scheme == "ws"
                and url.hostname not in {"localhost", "127.0.0.1", "::1"}
            )
        ):
            raise ValueError(error)
        return f"{url.scheme}://{url.netloc}"


class VoiceSession(BaseModel):
    room: str
    conversation_id: str
    authorization: str
    peer: str
    expires: float


class ReadReply(BaseModel):
    answer: str = Field(min_length=1, max_length=12000)


def voice_unavailable() -> AppError:
    return AppError(
        "voice_unavailable", "Voice is unavailable. You can continue typing.", 503
    )


def check_speech_status(status: int) -> None:
    if status == 422:
        raise AppError("speech_input", "No readable speech was found.", 422)
    if status == 429:
        raise AppError("speech_busy", "Speech is busy. Try again shortly.", 429)
    if status != 200:
        raise voice_unavailable()


class Voice:
    def __init__(self, settings: VoiceSettings) -> None:
        self.settings = settings
        self.sessions: dict[str, VoiceSession] = {}
        self.proxy_slots = Admission(
            AdmissionSettings.model_construct(max_runs=2), time.monotonic
        )

    def session(self, authorization: str | None) -> VoiceSession | None:
        if (
            not self.settings.enabled
            or not authorization
            or not authorization.startswith("Voice ")
        ):
            return None
        key = authorization.removeprefix("Voice ")
        session = self.sessions.get(key)
        if session and session.expires <= time.monotonic():
            self.sessions.pop(key, None)
            return None
        return session

    def chat_authorization(
        self, identifier: str, authorization: str | None
    ) -> str | None:
        if authorization and authorization.startswith("Voice "):
            session = self.session(authorization)
            if not session or session.conversation_id != identifier:
                raise unavailable()
            return session.authorization
        return authorization

    def csp(self) -> str:
        if not self.settings.enabled:
            return ""
        url = self.settings.public_url
        http_url = url.replace("ws", "http", 1)
        return f"; connect-src 'self' {url} {http_url}; media-src 'self' blob:"

    async def proxy(self, operation: str, content: bytes, media_type: str) -> Response:
        if not self.settings.enabled:
            raise voice_unavailable()
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(55, connect=3)
            ) as client:
                response = await client.post(
                    f"{self.settings.speech_url}/{operation}",
                    content=content,
                    headers={"Content-Type": media_type},
                )
        except httpx.HTTPError as error:
            raise voice_unavailable() from error
        check_speech_status(response.status_code)
        return Response(
            response.content,
            media_type="audio/wav" if operation == "speak" else "application/json",
        )

    async def stream_reply(self, content: bytes) -> StreamingResponse:
        if not self.settings.enabled:
            raise voice_unavailable()
        stack = AsyncExitStack()

        async def close() -> None:
            with CancelScope(shield=True):
                await stack.aclose()

        try:
            client = await stack.enter_async_context(
                httpx.AsyncClient(timeout=httpx.Timeout(55, connect=3))
            )
            upstream = await stack.enter_async_context(
                client.stream(
                    "POST",
                    f"{self.settings.speech_url}/speak",
                    params={"stream": "true"},
                    content=content,
                    headers={"Content-Type": "text/plain; charset=utf-8"},
                )
            )
            check_speech_status(upstream.status_code)
        except httpx.HTTPError as error:
            await close()
            raise voice_unavailable() from error
        except BaseException:
            await close()
            raise

        async def chunks() -> AsyncIterator[bytes]:
            try:
                async for chunk in upstream.aiter_bytes():
                    yield chunk
            finally:
                await close()

        return StreamingResponse(
            chunks(),
            media_type="application/octet-stream",
            background=BackgroundTask(close),
        )

    async def start(
        self, identifier: str, authorization: str, peer: str
    ) -> dict[str, str]:
        now = time.monotonic()
        for key in list(self.sessions):
            if self.sessions[key].expires <= now:
                del self.sessions[key]
        if any(
            session.conversation_id == identifier for session in self.sessions.values()
        ):
            raise AppError(
                "voice_busy", "This conversation already has a voice session.", 409
            )
        if len(self.sessions) >= self.settings.max_sessions:
            raise AppError("voice_busy", "Voice is busy. Try again shortly.", 429)
        if not self.settings.api_key or not self.settings.api_secret.get_secret_value():
            raise voice_unavailable()

        room = f"lootern-{secrets.token_hex(16)}"
        identity = f"browser-{secrets.token_hex(16)}"
        worker = f"agent-{secrets.token_hex(16)}"
        proof = secrets.token_urlsafe(32)
        self.sessions[proof] = VoiceSession(
            room=room,
            conversation_id=identifier,
            authorization=authorization,
            peer=peer,
            expires=now + SESSION_SECONDS,
        )
        try:
            secret = self.settings.api_secret.get_secret_value()
            token = (
                api.AccessToken(self.settings.api_key, secret)
                .with_identity(identity)
                .with_ttl(timedelta(minutes=2))
                .with_grants(
                    api.VideoGrants(
                        room_join=True,
                        room=room,
                        can_publish=True,
                        can_subscribe=True,
                        can_publish_data=True,
                        can_publish_sources=["microphone"],
                    )
                )
                .to_jwt()
            )
            async with api.LiveKitAPI(
                self.settings.livekit_url,
                self.settings.api_key,
                secret,
            ) as livekit:
                await asyncio.wait_for(
                    livekit.agent_dispatch.create_dispatch(
                        api.CreateAgentDispatchRequest(
                            agent_name="lootern-voice",
                            room=room,
                            metadata=VoiceDispatch(
                                conversation_id=identifier,
                                browser=identity,
                                worker=worker,
                                proof=proof,
                            ).model_dump_json(),
                        )
                    ),
                    timeout=5,
                )
        except asyncio.CancelledError:
            self.sessions.pop(proof, None)
            raise
        except Exception as error:
            self.sessions.pop(proof, None)
            raise voice_unavailable() from error
        return {
            "url": self.settings.public_url,
            "token": token,
            "room": room,
            "worker": worker,
        }

    async def release(
        self,
        conversations: Conversations,
        identifier: str,
        room: str,
        authorization: str | None,
    ) -> None:
        worker = self.session(authorization)
        if worker:
            if worker.room != room or worker.conversation_id != identifier:
                raise unavailable()
        else:
            await conversations.authorize(identifier, authorization)
        for key, session in list(self.sessions.items()):
            if session.room == room and session.conversation_id == identifier:
                del self.sessions[key]
                break

    def register(self, app: FastAPI, conversations: Conversations) -> None:
        @app.get("/api/voice", include_in_schema=False)
        async def voice_status() -> dict[str, bool]:
            return {"enabled": self.settings.enabled}

        @app.post("/api/conversations/{identifier}/voice", include_in_schema=False)
        async def start_voice(
            identifier: str, request: Request, authorization: str | None = Header(None)
        ) -> dict[str, str]:
            if not self.settings.enabled or not app.state.memory_enabled:
                raise voice_unavailable()
            await conversations.authorize(identifier, authorization)
            if authorization is None:
                raise unavailable()
            return await self.start(
                identifier,
                authorization,
                request.client.host if request.client else "unknown",
            )

        @app.delete(
            "/api/conversations/{identifier}/voice/{room}", include_in_schema=False
        )
        async def stop_voice(
            identifier: str, room: str, authorization: str | None = Header(None)
        ) -> Response:
            await self.release(conversations, identifier, room, authorization)
            return Response(status_code=204)

        @app.post("/api/voice/dictate", include_in_schema=False)
        async def dictate(request: Request) -> Response:
            return await self.proxy(
                "transcribe", await request.body(), "application/octet-stream"
            )

        @app.post("/api/voice/read", include_in_schema=False)
        async def read_reply(body: ReadReply, stream: bool = False) -> Response:
            if stream:
                return await self.stream_reply(body.answer.encode())
            return await self.proxy(
                "speak", body.answer.encode(), "text/plain; charset=utf-8"
            )


class VoiceDispatch(BaseModel):
    conversation_id: str
    browser: str
    worker: str
    proof: str
