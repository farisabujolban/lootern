"""Browser policies for the built page and development-only API documentation."""

from pathlib import Path
from secrets import token_urlsafe

from fastapi import FastAPI, Request
from fastapi.openapi.docs import (
    get_redoc_html,
    get_swagger_ui_html,
    get_swagger_ui_oauth2_redirect_html,
)
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
}


def application_page(path: Path, *, extra_policy: str = "") -> HTMLResponse:
    nonce = token_urlsafe(32)
    html = path.read_text(encoding="utf-8").replace(
        "</head>", f'<meta name="csp-nonce" content="{nonce}"></head>'
    )
    # Authorize generated editor styles per document.
    policy = (
        CONTENT_SECURITY_POLICY.replace(
            "style-src 'self'", f"style-src 'self' 'nonce-{nonce}'"
        )
        + "; worker-src 'self'"
        + extra_policy
    )
    return HTMLResponse(
        html,
        headers={"Content-Security-Policy": policy, "Cache-Control": "no-store"},
    )


def documentation_page(response: HTMLResponse) -> HTMLResponse:
    nonce = token_urlsafe(32)
    # Only trusted FastAPI templates pass here, never user-supplied HTML.
    html = (
        bytes(response.body)
        .decode("utf-8")
        .replace("<script>", f'<script nonce="{nonce}">')
    )
    policy = CONTENT_SECURITY_POLICY.replace(
        "script-src 'self'",
        f"script-src 'self' https://cdn.jsdelivr.net 'nonce-{nonce}'",
    ).replace(
        "style-src 'self'",
        "style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'",
    )
    # ReDoc generates styles and a search worker; these permissions apply only
    # to documentation responses, not to the application or API responses.
    policy += (
        "; img-src 'self' data: https://fastapi.tiangolo.com "
        "https://cdn.redoc.ly/redoc/logo-mini.svg; worker-src 'self' blob:"
    )
    return HTMLResponse(
        html,
        headers={"Content-Security-Policy": policy, "Cache-Control": "no-store"},
    )


def register_documentation(app: FastAPI) -> None:
    @app.get("/docs", include_in_schema=False)
    async def swagger(request: Request) -> HTMLResponse:
        root = request.scope.get("root_path", "").rstrip("/")
        return documentation_page(
            get_swagger_ui_html(
                openapi_url=f"{root}/openapi.json",
                title=f"{app.title} - Swagger UI",
                oauth2_redirect_url=f"{root}/docs/oauth2-redirect",
            )
        )

    @app.get("/docs/oauth2-redirect", include_in_schema=False)
    async def oauth_redirect() -> HTMLResponse:
        return documentation_page(get_swagger_ui_oauth2_redirect_html())

    @app.get("/redoc", include_in_schema=False)
    async def redoc(request: Request) -> HTMLResponse:
        root = request.scope.get("root_path", "").rstrip("/")
        return documentation_page(
            get_redoc_html(
                openapi_url=f"{root}/openapi.json",
                title=f"{app.title} - ReDoc",
                with_google_fonts=False,
            )
        )


class GrammarAssets(StaticFiles):
    """Grant WASM compilation only to this build's dedicated grammar worker entry."""

    def __init__(self, directory: Path):
        super().__init__(directory=directory)
        self.worker_entries = {
            str(path.relative_to(directory))
            for path in (directory / "grammar").glob("harper.worker-*.js")
            if path.is_file()
        }

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if path in self.worker_entries and (
            200 <= response.status_code < 300 or response.status_code == 304
        ):
            response.headers["Content-Security-Policy"] = (
                CONTENT_SECURITY_POLICY.replace(
                    "script-src 'self'", "script-src 'self' 'wasm-unsafe-eval'"
                )
            )
        return response
