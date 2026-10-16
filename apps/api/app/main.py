import logging
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Protocol, cast
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .agent import ChatService
from .contracts import (
    LIMITATION,
    ApiError,
    AppError,
    ChatRequest,
    ChatResponse,
    ErrorDetail,
)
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


def register_error_handlers(app: FastAPI) -> None:
    def error_response(request: Request, error: AppError) -> JSONResponse:
        body = ApiError(
            request_id=request.state.request_id,
            error=ErrorDetail(
                code=error.code, message=error.message, retryable=error.retryable
            ),
        )
        return JSONResponse(body.model_dump(), status_code=error.status)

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


def create_app(
    *,
    service: AnswerService | None = None,
    web_dist: Path | None = None,
    require_web_assets: bool = False,
) -> FastAPI:
    dist = web_dist or ROOT / "apps" / "web" / "dist"

    app = FastAPI(
        title="Lootern schema proof of concept",
        lifespan=partial(lifespan, dist=dist, require_web_assets=require_web_assets),
    )
    app.state.service = service

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = str(uuid4())
        started = time.monotonic()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        logger.info(
            "request id=%s status=%d duration_ms=%d",
            request.state.request_id,
            response.status_code,
            (time.monotonic() - started) * 1000,
        )
        return response

    register_error_handlers(app)

    @app.post(
        "/api/chat",
        response_model=ChatResponse,
        operation_id="chat",
        responses={status: {"model": ApiError} for status in (422, 500, 502, 503, 504)},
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
        answer = await service.answer(body.message)
        return ChatResponse(
            request_id=request.state.request_id, answer=answer, limitations=[LIMITATION]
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
        return FileResponse(dist / "index.html")

    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    return app


app = create_app(require_web_assets=os.environ.get("LOOTERN_REQUIRE_WEB_BUILD") == "1")
