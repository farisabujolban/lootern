"""Built-page fixture. Never imported or shipped by the production application."""

import argparse
import asyncio
from pathlib import Path
from typing import Literal

import uvicorn
from app.admission import AdmissionSettings
from app.contracts import AppError
from app.factory import create_app
from app.security import GrammarAssets, application_page
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from pydantic_settings import SettingsConfigDict

ANSWER = "Synthetic schema: **game** <script>literal text</script>."
LONG_ANSWER = "\n".join(f"Synthetic table {i}: " + "column_" * 15 for i in range(80))


class BrowserAdmissionSettings(AdmissionSettings):
    # Disable dotenv at the class level so the typed constructor needs no runtime-only kwargs.
    model_config = SettingsConfigDict(env_file=None)


class Scenario(BaseModel):
    memory: bool = False
    mode: Literal["success", "pending", "error-once", "long"] = "success"


class SyntheticService:
    def __init__(self, mode: str = "success") -> None:
        self.mode = mode
        self.calls: list[str] = []
        self.release = asyncio.Event()

    async def answer(self, message: str) -> str:
        self.calls.append(message)
        if self.mode == "pending":
            await asyncio.wait_for(self.release.wait(), timeout=30)
        if self.mode == "error-once" and len(self.calls) == 1:
            raise AppError("agent_unavailable", "Synthetic service unavailable.", 502)
        return LONG_ANSWER if self.mode == "long" else ANSWER


def fixture_app(dist: Path) -> FastAPI:
    app = create_app(
        service=SyntheticService(),
        web_dist=dist,
        require_web_assets=True,
        admission_settings=BrowserAdmissionSettings(
            requests=10, window_seconds=60, max_runs=1, max_clients=1
        ),
    )

    @app.post("/__fixture/reset", include_in_schema=False)
    async def reset(scenario: Scenario) -> dict[str, bool]:
        if app.state.admission.active_runs:
            raise HTTPException(409, "A request is still active.")
        for identifier, entry in list(app.state.conversations.entries.items()):
            await app.state.conversations.remove(identifier, entry)
        app.state.memory_enabled = scenario.memory
        app.state.service = SyntheticService(scenario.mode)
        app.state.admission.clients.clear()
        return {"reset": True}

    @app.post("/__fixture/release", include_in_schema=False)
    async def release() -> dict[str, bool]:
        app.state.service.release.set()
        return {"released": True}

    @app.get("/__fixture/state", include_in_schema=False)
    async def state() -> dict[str, list[str]]:
        return {"calls": app.state.service.calls}

    editor_dist = dist.parent / "test-editor-dist"
    if editor_dist.is_dir():
        app.mount("/__fixture/editor/assets", GrammarAssets(editor_dist / "assets"))

        @app.get("/__fixture/editor", include_in_schema=False)
        async def editor() -> HTMLResponse:
            return application_page(editor_dist / "tests/browser/editor-harness.html")

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fd", type=int, required=True)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    uvicorn.run(
        fixture_app(args.dist),
        fd=args.fd,
        forwarded_allow_ips="",
        timeout_graceful_shutdown=2,
    )
