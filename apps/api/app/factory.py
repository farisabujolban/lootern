import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Protocol, cast
from uuid import uuid4

from fastapi import FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .admission import Admission, AdmissionError, AdmissionSettings
from .agent import ChatService
from .analytical_agent import AnalyticalTurn
from .clarification import CancelClarification, SubmitClarification
from .contracts import (
    LIMITATION,
    ApiError,
    AppError,
    ChatRequest,
    ChatResponse,
    ClarificationResponse,
    ConversationChatRequest,
    ConversationCreated,
    ConversationSnapshot,
    CreateConversation,
    ErrorDetail,
    ToolActivity,
)
from .conversations import DEFAULT_LIMITS, Conversations, MemoryLimits
from .document_routes import register_document_routes
from .document_upload import UPLOAD_BODY_BYTES, UPLOAD_RECEIVE_SECONDS
from .model_execution import ExecutionDeadline, execution_event
from .security import (
    SECURITY_HEADERS,
    GrammarAssets,
    application_page,
    register_documentation,
)
from .settings import ROOT, Settings
from .table_attachments import TableAttachment
from .voice import DICTATION_BYTES, Voice, VoiceSettings

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
logging.getLogger("app").setLevel(logging.INFO)
logger = logging.getLogger(__name__)

BYTES_PER_KIB = 1024
DEFAULT_BODY_BYTES = 64 * BYTES_PER_KIB
SPEECH_BODY_RECEIVE_SECONDS = 10.0


CapabilityHeader = Annotated[
    str | None,
    Header(
        alias="Authorization",
        description="Bearer capability returned only when creating this conversation.",
    ),
]


class AnswerService(Protocol):
    async def answer(self, message: str) -> str: ...


@asynccontextmanager
async def lifespan(
    app: FastAPI, *, dist: Path, require_web_assets: bool
) -> AsyncIterator[None]:
    if require_web_assets and not (dist / "index.html").is_file():
        raise RuntimeError("Built frontend assets are missing.")
    if app.state.service is None:
        try:
            settings = Settings.load()
            if app.state.memory_enabled is None:
                app.state.memory_enabled = settings.conversation_memory
            app.state.service = ChatService(settings)
            logger.info("agent_configured model=%s", settings.model)
        except (ValueError, AppError):
            if require_web_assets:
                raise
            logger.warning("configuration_unavailable: run setup and configure .env")
    if (
        isinstance(app.state.service, ChatService)
        and app.state.conversations.limits is DEFAULT_LIMITS
    ):
        app.state.conversations.limits = app.state.service.settings.memory_limits()
        app.state.conversations.saver.max_bytes = (
            app.state.conversations.limits.checkpoint_bytes
        )
    if app.state.memory_enabled is None:
        app.state.memory_enabled = (
            isinstance(app.state.service, ChatService)
            and app.state.service.settings.conversation_memory
        )
    sweeper = asyncio.create_task(app.state.conversations.sweep())
    try:
        yield
    finally:
        sweeper.cancel()
        await asyncio.gather(sweeper, return_exceptions=True)
        await app.state.conversations.close()


def error_response(request: Request, error: AppError) -> JSONResponse:
    logger.info(
        "request_failed attempt_id=%s request_id=%s code=%s",
        request.state.request_id,
        error.request_id or request.state.request_id,
        error.code,
    )
    if error.request_id is not None:
        execution_event(
            "execution_replayed",
            attempt_id=request.state.request_id,
            request_id=error.request_id,
            outcome="failure",
        )
    body = ApiError(
        current_revision=error.current_revision,
        request_id=error.request_id or request.state.request_id,
        error=ErrorDetail(
            code=error.code,
            message=error.message,
            retryable=error.retryable,
            provider_status=error.provider_status,
        ),
    )
    # Unexpected errors are rendered outside user middleware by Starlette.
    headers = {
        **SECURITY_HEADERS,
        "X-Request-ID": body.request_id,
        "Cache-Control": "no-store",
    }
    if isinstance(error, AdmissionError):
        headers["Cache-Control"] = "no-store"
        if error.retry_after is not None:
            headers["Retry-After"] = str(error.retry_after)
        logger.info("admission_rejected id=%s code=%s", body.request_id, error.code)
    return JSONResponse(
        body.model_dump(exclude_none=True), status_code=error.status, headers=headers
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def invalid_request(
        request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        return error_response(
            request,
            AppError(
                "invalid_request",
                "Send a nonblank message and empty history.",
                422,
                False,
            ),
        )

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(request, exc)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, _exc: Exception) -> JSONResponse:
        return error_response(
            request,
            AppError("internal_error", "The request could not be completed.", 500),
        )


def client_peer(request: Request) -> str:
    return request.client.host if request.client else "unknown"


class RequestContext:
    def __init__(self, app: ASGIApp, admission: Admission, voice: Voice) -> None:
        self.app = app
        self.admission = admission
        self.uploads = Admission(admission.settings.model_copy(update={"max_runs": 1}))
        self.voice = voice

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        request.state.request_id = str(uuid4())
        started = time.monotonic()

        async def send_response(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                headers.setdefault("X-Request-ID", request.state.request_id)
                if request.url.path.startswith(
                    ("/api/chat", "/api/conversations", "/api/documents", "/api/voice")
                ):
                    headers["Cache-Control"] = "no-store"
                logger.info(
                    "request id=%s status=%d duration_ms=%d",
                    request.state.request_id,
                    message["status"],
                    (time.monotonic() - started) * 1000,
                )
            await send(message)

        path = request.url.path
        try:
            self.check_rate(request, path)
            if path == "/api/documents/upload" and request.method == "POST":
                with self.uploads.run_slot():
                    await self.dispatch_upload(request, scope, receive, send_response)
                return
            if (
                self.voice.settings.enabled
                and request.method == "POST"
                and path in {"/api/voice/dictate", "/api/voice/read"}
            ):
                # Hold admission before buffering audio or opening a speech connection.
                with self.voice.proxy_slots.run_slot():
                    await self.dispatch_body(
                        request, scope, receive, send_response, speech_proxy=True
                    )
                return
        except AdmissionError as exc:
            await error_response(request, exc)(scope, receive, send_response)
        else:
            await self.dispatch_body(request, scope, receive, send_response)

    def check_rate(self, request: Request, path: str) -> None:
        if request.method == "GET" and path.startswith("/api/conversations/"):
            identifier = path.removeprefix("/api/conversations/")
            if identifier and "/" not in identifier:
                # The snapshot route selects the quota after checking authorization.
                return
        release = (
            request.method == "DELETE"
            and path.startswith("/api/conversations/")
            and "/voice/" in path
        )
        peer = client_peer(request)
        if path == "/api/documents/upload":
            self.admission.check_rate(peer)
        elif not release and path.startswith(
            ("/api/chat", "/api/conversations", "/api/voice/")
        ):
            session = self.voice.session(request.headers.get("Authorization"))
            self.admission.check_rate(session.peer if session else peer)

    async def dispatch_upload(
        self, request: Request, scope: Scope, receive: Receive, send: Send
    ) -> None:
        size = 0
        expires = time.monotonic() + UPLOAD_RECEIVE_SECONDS
        body_received = asyncio.Event()

        async def limited_receive() -> Message:
            nonlocal size
            try:
                part = await asyncio.wait_for(
                    receive(), max(0, expires - time.monotonic())
                )
            except asyncio.TimeoutError as error:
                raise AppError(
                    "document_upload_timeout",
                    "Upload exceeded 60 seconds. Retry on a faster connection or use a smaller file.",
                    408,
                ) from error
            size += len(part.get("body", b""))
            if size > UPLOAD_BODY_BYTES:
                raise AppError(
                    "document_too_large",
                    "Upload exceeds 25 MiB plus multipart overhead. Choose a smaller file.",
                    413,
                    False,
                )
            if part["type"] == "http.request" and not part.get("more_body", False):
                body_received.set()
            return part

        async def watch_disconnect() -> None:
            await body_received.wait()
            while (await receive())["type"] != "http.disconnect":
                pass

        async def send_if_connected(message: Message) -> None:
            if not watcher.done():
                await send(message)

        watcher = asyncio.create_task(watch_disconnect())
        upload = asyncio.ensure_future(
            self.app(scope, limited_receive, send_if_connected)
        )
        try:
            done, _ = await asyncio.wait(
                {upload, watcher}, return_when=asyncio.FIRST_COMPLETED
            )
            if upload in done:
                await upload
            else:
                await watcher
        finally:
            watcher.cancel()
            upload.cancel()
            # The caller holds admission until the cancelled route has torn down.
            await asyncio.gather(upload, watcher, return_exceptions=True)

    async def dispatch_body(
        self,
        request: Request,
        scope: Scope,
        receive: Receive,
        send_response: Send,
        *,
        speech_proxy: bool = False,
    ) -> None:
        if request.method in {
            "POST",
            "PUT",
            "PATCH",
        } and request.url.path.startswith("/api/"):
            chunks: list[bytes] = []
            size = 0
            dictation = speech_proxy and request.url.path == "/api/voice/dictate"
            limit = DICTATION_BYTES if dictation else DEFAULT_BODY_BYTES
            expires = time.monotonic() + SPEECH_BODY_RECEIVE_SECONDS
            while True:
                if speech_proxy:
                    try:
                        part = await asyncio.wait_for(
                            receive(), max(0, expires - time.monotonic())
                        )
                    except asyncio.TimeoutError:
                        await error_response(
                            request,
                            AppError(
                                "speech_upload_timeout",
                                "Recording upload timed out."
                                if dictation
                                else "Read-aloud request upload timed out.",
                                408,
                            ),
                        )(scope, receive, send_response)
                        return
                else:
                    part = await receive()
                if part["type"] == "http.disconnect":
                    return
                chunk = part.get("body", b"")
                size += len(chunk)
                if size > limit:
                    await error_response(
                        request,
                        AppError(
                            "invalid_request",
                            f"Request body exceeds {limit // BYTES_PER_KIB} KiB.",
                            422,
                            False,
                        ),
                    )(scope, receive, send_response)
                    return
                chunks.append(chunk)
                if not part.get("more_body", False):
                    break
            delivered = False

            async def buffered_receive() -> Message:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {
                        "type": "http.request",
                        "body": b"".join(chunks),
                        "more_body": False,
                    }
                return await receive()

            await self.app(scope, buffered_receive, send_response)
        else:
            await self.app(scope, receive, send_response)


def create_app(
    *,
    service: AnswerService | None = None,
    web_dist: Path | None = None,
    require_web_assets: bool = False,
    enable_docs: bool = False,
    admission_settings: AdmissionSettings | None = None,
    clock: Callable[[], float] = time.monotonic,
    memory_enabled: bool | None = None,
    memory_limits: MemoryLimits = DEFAULT_LIMITS,
    voice_settings: VoiceSettings | None = None,
) -> FastAPI:
    dist = web_dist or ROOT / "apps" / "web" / "dist"

    app = FastAPI(
        title="Lootern",
        openapi_url="/openapi.json" if enable_docs else None,
        docs_url=None,
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
        lifespan=partial(lifespan, dist=dist, require_web_assets=require_web_assets),
    )
    app.state.service = service
    app.state.memory_enabled = memory_enabled
    conversations = Conversations(clock=clock, limits=memory_limits)
    app.state.conversations = conversations
    admission = Admission(admission_settings or AdmissionSettings(), clock)
    app.state.admission = admission

    if voice_settings is None:
        voice_settings = (
            VoiceSettings() if service is None else VoiceSettings.model_construct()
        )
    voice = Voice(voice_settings)
    app.add_middleware(RequestContext, admission=admission, voice=voice)

    register_error_handlers(app)
    if enable_docs:
        register_documentation(app)

    register_chat_routes(app, admission, conversations, voice)
    voice.register(app, conversations)
    register_conversation_routes(app, conversations, admission)
    register_document_routes(app)

    @app.get("/health", include_in_schema=False)
    async def health() -> JSONResponse:
        ready = app.state.service is not None and (dist / "index.html").is_file()
        return JSONResponse(
            {"status": "ready" if ready else "unavailable"},
            status_code=200 if ready else 503,
        )

    @app.get("/documents", include_in_schema=False)
    @app.get("/", include_in_schema=False)
    async def index() -> Response:
        if not (dist / "index.html").is_file():
            return JSONResponse(
                {
                    "message": "Run pnpm dev for development, or pnpm build for built assets."
                },
                status_code=503,
            )
        return application_page(dist / "index.html", extra_policy=voice.csp())

    if (dist / "assets").is_dir():
        app.mount("/assets", GrammarAssets(directory=dist / "assets"), name="assets")
    return app


def require_memory(app: FastAPI) -> None:
    if not app.state.memory_enabled:
        raise AppError(
            "conversation_memory_disabled",
            "Conversation memory is disabled.",
            503,
            False,
        )


def register_chat_routes(
    app: FastAPI, admission: Admission, conversations: Conversations, voice: Voice
) -> None:
    @app.post(
        "/api/chat",
        response_model=ChatResponse | ClarificationResponse,
        response_model_exclude_none=True,
        operation_id="chat",
        responses={
            **{
                status: {"model": ApiError}
                for status in (404, 409, 422, 500, 502, 503, 504)
            },
            503: {
                "model": ApiError,
                "description": "Service/configuration unavailable, or model circuit open "
                "(model_temporarily_unavailable). AI chat is temporarily unavailable. "
                "Please try again shortly.",
            },
            429: {
                "model": ApiError,
                "description": "Client rate/concurrent-run limit exhausted, or AI provider rate limiting.",
                "headers": {
                    "Retry-After": {
                        "description": "Optional seconds until rate budget is available; "
                        "absent for concurrency and provider rejections.",
                        "schema": {"type": "integer", "minimum": 1},
                    }
                },
            },
        },
    )
    async def chat(
        body: ChatRequest,
        request: Request,
        response: Response,
        authorization: CapabilityHeader = None,
    ) -> ChatResponse | ClarificationResponse:
        service = cast(AnswerService | None, request.app.state.service)
        if isinstance(service, ChatService):
            service = service.for_thinking_level(body.thinking_level)
        deadline = (
            service.execution_deadline()
            if isinstance(service, ChatService)
            else ExecutionDeadline()
        )
        deadline.request_id = request.state.request_id

        async def run(message: str, history: list[tuple[str, str]]) -> ChatResponse:
            if service is None:
                raise AppError(
                    "configuration_unavailable",
                    "Run db:setup and configure GOOGLE_API_KEY.",
                    503,
                    False,
                )
            activity: list[ToolActivity] = []
            tables: list[TableAttachment] = []
            if isinstance(service, ChatService):
                answer, limitations, activity = await service.answer_with_activity(
                    message, history=history, attachments=tables, deadline=deadline
                )
            else:
                answer, limitations = await service.answer(message), [LIMITATION]
            result = ChatResponse(
                request_id=request.state.request_id,
                answer=answer,
                limitations=limitations,
                tool_calls=activity,
                tables=tables,
            )
            deadline.remaining()
            return result

        if isinstance(body, ConversationChatRequest):
            require_memory(app)
            entry = await conversations.authorize(
                body.conversation_id,
                voice.chat_authorization(body.conversation_id, authorization),
            )
            result = conversations.reserve(
                entry,
                body.submission_id,
                body.message,
                body.expected_revision,
                supports_clarification=body.supports_clarification,
                thinking_level=body.thinking_level,
            )
            if result is None:
                try:
                    with admission.run_slot():
                        result = await connected(
                            request,
                            conversations.execute(
                                body.conversation_id,
                                entry,
                                body.submission_id,
                                body.message,
                                body.expected_revision,
                                request.state.request_id,
                                run,
                                deadline=deadline,
                                analytical=analytical_turn(
                                    service,
                                    deadline,
                                    supports_clarification=body.supports_clarification,
                                ),
                            ),
                        )
                except AppError as error:
                    conversations.remember_failure(
                        entry,
                        body.submission_id,
                        body.message,
                        body.expected_revision,
                        error,
                        request.state.request_id,
                    )
                    raise
                finally:
                    # The route owns the reservation through watcher cleanup.
                    entry.busy = False
            logger.info(
                "conversation_outcome attempt_id=%s replay=%s revision=%d",
                request.state.request_id,
                result.request_id != request.state.request_id,
                result.revision,
            )
            if result.request_id != request.state.request_id:
                execution_event(
                    "execution_replayed",
                    attempt_id=request.state.request_id,
                    request_id=result.request_id,
                    outcome="success",
                )
            response.headers["X-Request-ID"] = result.request_id
            return result
        with admission.run_slot():
            return await deadline.wait(lambda: run(body.message, []))


def analytical_turn(
    service: AnswerService | None,
    deadline: ExecutionDeadline,
    *,
    supports_clarification: bool = False,
) -> AnalyticalTurn | None:
    if isinstance(service, ChatService) and (
        service.settings.analytical_tools or service.settings.document_rag
    ):
        settings = service.settings.model_copy(
            update={
                "clarification_enabled": service.settings.clarification_enabled
                and supports_clarification,
            }
        )
        return AnalyticalTurn(settings, service.model, deadline)
    return None


def register_snapshot_route(
    app: FastAPI,
    conversations: Conversations,
    admission: Admission,
    responses: dict[int | str, dict[str, Any]],
) -> None:
    snapshot_admission = Admission(admission.settings, admission.clock)
    app.state.snapshot_admission = snapshot_admission

    @app.get(
        "/api/conversations/{identifier}",
        operation_id="getConversation",
        response_model=ConversationSnapshot,
        responses=responses,
    )
    async def get_conversation(
        identifier: str, request: Request, authorization: CapabilityHeader = None
    ) -> ConversationSnapshot:
        peer = client_peer(request)
        try:
            require_memory(app)
            entry = await conversations.authorize(identifier, authorization)
        except AppError:
            admission.check_rate(peer)
            raise
        snapshot_admission.check_rate(peer)
        return conversations.snapshot(identifier, entry)


def register_conversation_routes(
    app: FastAPI, conversations: Conversations, admission: Admission
) -> None:
    conversation_errors: dict[int | str, dict[str, Any]] = {
        status: {"model": ApiError} for status in (404, 409, 422, 429, 500, 503)
    }

    @app.post(
        "/api/conversations",
        operation_id="createConversation",
        status_code=201,
        response_model=ConversationCreated,
        responses=conversation_errors,
    )
    async def create_conversation(_body: CreateConversation) -> dict[str, object]:
        require_memory(app)
        return await conversations.create()

    register_snapshot_route(app, conversations, admission, conversation_errors)

    @app.post(
        "/api/conversations/{identifier}/clarification/answers",
        operation_id="answerClarification",
        response_model=ClarificationResponse,
        responses={
            **conversation_errors,
            502: {"model": ApiError},
            504: {"model": ApiError},
        },
    )
    async def answer_clarification(
        identifier: str,
        body: SubmitClarification,
        request: Request,
        authorization: CapabilityHeader = None,
    ) -> ClarificationResponse:
        require_memory(app)
        entry = await conversations.authorize(identifier, authorization)
        accepted = conversations.control(entry, body, request.state.request_id)
        service = cast(AnswerService | None, request.app.state.service)
        attempt = entry.attempt
        # Duplicate acceptance may retry dispatch after admission rejection, but never rerun completed work.
        if (
            attempt
            and attempt.view.status == "running"
            and not entry.busy
            and attempt.continuation.checkpoint_reference
            and isinstance(service, ChatService)
        ):
            deadline = service.execution_deadline()
            deadline.request_id = request.state.request_id
            turn = analytical_turn(
                service.for_thinking_level(attempt.thinking_level),
                deadline,
                supports_clarification=attempt.supports_clarification,
            )
            if turn is None:
                raise AppError(
                    "configuration_unavailable",
                    "Analytical continuation is unavailable.",
                    503,
                    False,
                )

            async def unused(_attempt: Any, _history: Any) -> ChatResponse:
                raise AssertionError(
                    "Analytical continuation must use its checkpoint graph"
                )

            # Claim dispatch before connected() schedules the continuation task.
            entry.busy = True
            try:
                with admission.run_slot():
                    await connected(
                        request,
                        conversations.continue_attempt(
                            identifier,
                            entry,
                            request.state.request_id,
                            unused,
                            deadline=deadline,
                            analytical=turn,
                            reserved=True,
                        ),
                    )
            finally:
                # Keep ownership through admission failure and watcher cleanup.
                entry.busy = False
            return conversations.lifecycle_response_for_entry(
                entry, body.submission_id, request.state.request_id
            )
        return accepted

    @app.post(
        "/api/conversations/{identifier}/clarification/cancel",
        operation_id="cancelClarification",
        response_model=ClarificationResponse,
        responses=conversation_errors,
    )
    async def cancel_clarification(
        identifier: str,
        body: CancelClarification,
        request: Request,
        authorization: CapabilityHeader = None,
    ) -> ClarificationResponse:
        require_memory(app)
        entry = await conversations.authorize(identifier, authorization)
        result = conversations.control(entry, body, request.state.request_id)
        if not entry.busy:
            await conversations.collect()
        return result

    @app.delete(
        "/api/conversations/{identifier}",
        operation_id="deleteConversation",
        status_code=204,
        responses=conversation_errors,
    )
    async def delete_conversation(
        identifier: str, authorization: CapabilityHeader = None
    ) -> Response:
        require_memory(app)
        entry = await conversations.authorize(identifier, authorization)
        await conversations.remove(identifier, entry)
        return Response(status_code=204)


async def connected(
    request: Request, work: Awaitable[ChatResponse | ClarificationResponse]
) -> ChatResponse | ClarificationResponse:
    """Keep reservations until a disconnected request's task has actually ended."""
    task = asyncio.ensure_future(work)

    async def disconnect() -> None:
        while not await request.is_disconnected():
            await asyncio.sleep(0.1)

    watcher = asyncio.create_task(disconnect())
    try:
        done, _pending = await asyncio.wait(
            {task, watcher}, return_when=asyncio.FIRST_COMPLETED
        )
        if task in done:
            return await task
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise AppError("request_cancelled", "The request was cancelled.", 503)
    finally:
        watcher.cancel()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, watcher, return_exceptions=True)
