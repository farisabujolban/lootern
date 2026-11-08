"""HTTP timeout for the pinned Chroma SDK."""

from typing import Any

from chromadb.api.fastapi import FastAPI
from chromadb.config import Settings, System

CHROMA_HTTP_TIMEOUT_SECONDS = 5.0


class BoundedChromaAPI(FastAPI):
    def __init__(self, system: System) -> None:
        super().__init__(system)
        # Chroma 1.5.9 constructs this HTTPX session with timeout=None.
        self._session.timeout = CHROMA_HTTP_TIMEOUT_SECONDS


class ChromaHTTPSettings(Settings):
    def require(self, key: str) -> Any:
        if key == "chroma_api_impl":
            # Keep HttpClient's API identifier for Chroma's lifecycle checks.
            # Resolve our implementation when it creates each HTTP session,
            # before the client makes identity and tenant validation requests.
            return f"{__name__}.{BoundedChromaAPI.__name__}"
        return super().require(key)
