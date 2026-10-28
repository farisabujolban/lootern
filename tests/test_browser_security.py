"""Protect HTML, assets, and errors without breaking generated API documentation."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from app.admission import AdmissionSettings
from app.factory import create_app
from fastapi.testclient import TestClient


class Service:
    async def answer(self, message: str) -> str:
        if message == "crash":
            raise RuntimeError("Synthetic failure")
        return "Synthetic answer"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    (tmp_path / "index.html").write_text("<html><head></head><body>App</body></html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('app');")
    grammar = tmp_path / "assets" / "grammar"
    grammar.mkdir()
    (grammar / "harper.worker-test123.js").write_text("// worker entry")
    (grammar / "chunk.js").write_text("// normal chunk")
    (grammar / "harper_wasm-test.wasm").write_bytes(b"\x00asm")
    app = create_app(service=Service(), web_dist=tmp_path)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.mark.parametrize(
    "path,status",
    [
        ("/", 200),
        ("/health", 200),
        ("/openapi.json", 404),
        ("/assets/app.js", 200),
        ("/assets/missing.js", 404),
        ("/missing", 404),
        ("/docs", 404),
        ("/redoc", 404),
        ("/docs/oauth2-redirect", 404),
    ],
)
def test_security_headers_on_pages_assets_and_errors(client, path, status):
    response = client.get(path)
    assert response.status_code == status
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    policy = response.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in policy
    assert "object-src 'none'" in policy
    assert "base-uri 'none'" in policy
    assert "'unsafe-eval'" not in policy


@pytest.mark.parametrize("require_web_assets", [False, True])
def test_documentation_is_disabled_by_default_and_schema_export_still_works(
    tmp_path, require_web_assets
):
    (tmp_path / "index.html").write_text("<html><head></head><body>App</body></html>")
    app = create_app(
        service=Service(), web_dist=tmp_path, require_web_assets=require_web_assets
    )
    with TestClient(app) as client:
        for path in ("/docs", "/redoc", "/docs/oauth2-redirect", "/openapi.json"):
            response = client.get(path)
            assert response.status_code == 404
            assert "cdn.jsdelivr.net" not in response.headers["content-security-policy"]
            assert "'unsafe-inline'" not in response.headers["content-security-policy"]
        assert client.get("/").status_code == 200
    assert app.openapi()["paths"]["/api/chat"]["post"]["operationId"] == "chat"


@pytest.mark.parametrize("message,status", [(" ", 422), ("crash", 500), ("ok", 200)])
def test_api_responses_keep_security_headers_including_unhandled_errors(
    client, message, status
):
    response = client.post("/api/chat", json={"message": message})
    assert response.status_code == status
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "script-src 'self'" in response.headers["content-security-policy"]


def test_rate_rejection_has_security_headers():
    app = create_app(
        service=Service(), admission_settings=AdmissionSettings(requests=1)
    )
    with TestClient(app) as client:
        client.post("/api/chat", json={})
        response = client.post("/api/chat", json={})
    assert response.status_code == 429
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_application_nonce_is_fresh_and_does_not_allow_documentation_permissions(
    client,
):
    first, second = client.get("/"), client.get("/")
    nonce = re.search(r'name="csp-nonce" content="([^"]+)"', first.text)
    assert nonce is not None
    assert (
        f"style-src 'self' 'nonce-{nonce[1]}'"
        in first.headers["content-security-policy"]
    )
    assert nonce[1] not in second.text
    assert "'unsafe-inline'" not in first.headers["content-security-policy"]
    assert "cdn.jsdelivr.net" not in first.headers["content-security-policy"]
    assert first.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/docs", "/docs/oauth2-redirect"])
def test_documentation_initialization_has_a_fresh_authorized_script_nonce(
    documentation_client, path
):
    client = documentation_client
    first, second = client.get(path), client.get(path)
    nonce = re.search(r'<script nonce="([^"]+)">', first.text)
    assert nonce is not None
    policy = first.headers["content-security-policy"]
    script_policy = next(part for part in policy.split(";") if "script-src " in part)
    assert f"'nonce-{nonce[1]}'" in script_policy
    assert "'unsafe-inline'" not in script_policy
    assert nonce[1] not in second.text
    assert "<script>" not in first.text
    assert first.headers["cache-control"] == "no-store"


@pytest.fixture
def documentation_client() -> Iterator[TestClient]:
    with TestClient(create_app(service=Service(), enable_docs=True)) as client:
        yield client


@pytest.mark.parametrize(
    "path", ["/docs", "/redoc", "/docs/oauth2-redirect", "/openapi.json"]
)
def test_explicit_development_documentation_keeps_security_headers(
    documentation_client, path
):
    response = documentation_client.get(path)
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_documentation_respects_proxy_root_path_and_omits_google_fonts():
    with TestClient(
        create_app(service=Service(), enable_docs=True), root_path="/lootern"
    ) as client:
        swagger = client.get("/docs")
        redoc = client.get("/redoc")
    assert "url: '/lootern/openapi.json'" in swagger.text
    assert "'/lootern/docs/oauth2-redirect'" in swagger.text
    assert 'spec-url="/lootern/openapi.json"' in redoc.text
    assert "fonts.googleapis.com" not in redoc.text


def test_wasm_permission_applies_only_to_successful_build_worker_entry(client):
    worker = client.get("/assets/grammar/harper.worker-test123.js")
    assert worker.status_code == 200
    assert (
        "script-src 'self' 'wasm-unsafe-eval'"
        in worker.headers["content-security-policy"]
    )
    # Revalidation must preserve the worker policy when Chrome restarts it.
    for header, value in (
        ("If-None-Match", worker.headers["etag"]),
        ("If-Modified-Since", worker.headers["last-modified"]),
    ):
        cached = client.get(
            "/assets/grammar/harper.worker-test123.js", headers={header: value}
        )
        assert cached.status_code == 304
        assert (
            cached.headers["content-security-policy"]
            == worker.headers["content-security-policy"]
        )
    normal = client.get("/assets/app.js")
    cached_normal = client.get(
        "/assets/app.js", headers={"If-None-Match": normal.headers["etag"]}
    )
    assert cached_normal.status_code == 304
    assert "wasm-unsafe-eval" not in cached_normal.headers["content-security-policy"]
    for path in (
        "/",
        "/assets/app.js",
        "/assets/grammar/chunk.js",
        "/assets/grammar/harper_wasm-test.wasm",
        "/assets/grammar/harper.worker-missing.js",
        "/api/missing",
    ):
        response = client.get(path)
        assert "wasm-unsafe-eval" not in response.headers["content-security-policy"]
        assert "'unsafe-eval'" not in response.headers["content-security-policy"]
    assert (
        client.get("/assets/grammar/harper_wasm-test.wasm").headers["content-type"]
        == "application/wasm"
    )
    page = client.get("/")
    assert "worker-src 'self'" in page.headers["content-security-policy"]
    assert "blob:" not in page.headers["content-security-policy"]
    assert (
        "worker-src"
        not in client.get("/api/missing").headers["content-security-policy"]
    )
