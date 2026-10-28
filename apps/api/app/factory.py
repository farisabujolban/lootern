import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Protocol, cast
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .admission import Admission, AdmissionError, AdmissionSettings
from .agent import ChatService
from .contracts import (
    LIMITATION,
    ApiError,
    AppError,
    ChatRequest,
    ChatResponse,
    ErrorDetail,
    ToolActivity,
)
from .security import SECURITY_HEADERS, application_page, register_documentation
from .settings import ROOT, Settings

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
logging.getLogger("app").setLevel(logging.INFO)
logger = logging.getLogger(__name__)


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
            app.state.service = ChatService(settings)
            logger.info("agent_configured model=%s", settings.model)
        except (ValueError, AppError):
            if require_web_assets:
                raise
            logger.warning("configuration_unavailable: run setup and configure .env")
    yield


def error_response(request: Request, error: AppError) -> JSONResponse:
    body = ApiError(
        request_id=request.state.request_id,
        error=ErrorDetail(
            code=error.code, message=error.message, retryable=error.retryable
        ),
    )
    # Unexpected errors are rendered outside user middleware by Starlette.
    headers = {**SECURITY_HEADERS, "X-Request-ID": request.state.request_id}
    if isinstance(error, AdmissionError):
        headers["Cache-Control"] = "no-store"
        if error.retry_after is not None:
            headers["Retry-After"] = str(error.retry_after)
        logger.info("admission_rejected id=%s code=%s", body.request_id, error.code)
    return JSONResponse(body.model_dump(), status_code=error.status, headers=headers)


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


class RequestContext:
    def __init__(self, app: ASGIApp, admission: Admission) -> None:
        self.app = app
        self.admission = admission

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
                headers["X-Request-ID"] = request.state.request_id
                logger.info(
                    "request id=%s status=%d duration_ms=%d",
                    request.state.request_id,
                    message["status"],
                    (time.monotonic() - started) * 1000,
                )
            await send(message)

        try:
            if request.method == "POST" and request.url.path == "/api/chat":
                self.admission.check_rate(
                    request.client.host if request.client else "unknown"
                )
        except AdmissionError as exc:
            await error_response(request, exc)(scope, receive, send_response)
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
    admission = Admission(admission_settings or AdmissionSettings(), clock)
    app.state.admission = admission

    app.add_middleware(RequestContext, admission=admission)

    register_error_handlers(app)
    if enable_docs:
        register_documentation(app)

    @app.post(
        "/api/chat",
        response_model=ChatResponse,
        operation_id="chat",
        responses={
            **{status: {"model": ApiError} for status in (422, 500, 502, 503, 504)},
            429: {
                "model": ApiError,
                "description": "Client rate or concurrent-run limit exhausted.",
                "headers": {
                    "Retry-After": {
                        "description": "Optional seconds until rate budget is available; "
                        "absent for concurrency rejections.",
                        "schema": {"type": "integer", "minimum": 1},
                    }
                },
            },
        },
    )
    async def chat(body: ChatRequest, request: Request) -> ChatResponse:
        service = cast(AnswerService | None, request.app.state.service)
        if service is None:
            raise AppError(
                "configuration_unavailable",
                "Run db:setup and configure GOOGLE_API_KEY.",
                503,
                False,
            )
        activity: list[ToolActivity] = []
        with admission.run_slot():
            if isinstance(service, ChatService):
                answer, limitations, activity = await service.answer_with_activity(
                    body.message
                )
            else:
                answer, limitations = await service.answer(body.message), [LIMITATION]
        return ChatResponse(
            request_id=request.state.request_id,
            answer=answer,
            limitations=limitations,
            tool_calls=activity,
        )

    @app.get("/health", include_in_schema=False)
    async def health() -> JSONResponse:
        ready = app.state.service is not None and (dist / "index.html").is_file()
        return JSONResponse(
            {"status": "ready" if ready else "unavailable"},
            status_code=200 if ready else 503,
        )

    @app.get("/", include_in_schema=False)
    async def index() -> Response:
        if not (dist / "index.html").is_file():
            return JSONResponse(
                {
                    "message": "Run pnpm dev for development, or pnpm build for built assets."
                },
                status_code=503,
            )
        return application_page(dist / "index.html")

    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    return app
