"""Built-page fixture. Never imported or shipped by the production application."""

import argparse
import asyncio
from pathlib import Path
from typing import Literal

import uvicorn
from app import query_tools
from app.admission import AdmissionSettings
from app.agent import ChatService
from app.contracts import AppError, ToolActivity
from app.factory import create_app
from app.model_execution import ExecutionDeadline
from app.query_tools import dispatch
from app.security import GrammarAssets, application_page
from app.settings import Settings
from app.table_attachments import TableAttachment, TableColumn
from app.tool_activity import describe_tool_activity
from app.tool_limits import ToolBudget
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, SecretStr
from pydantic_settings import SettingsConfigDict

from tests import browser_clarification
from tests.fakes import SchemaModel

ANSWER = "Synthetic schema: **game** <script>literal text</script>."
LONG_ANSWER = "\n".join(f"Synthetic table {i}: " + "column_" * 15 for i in range(80))


class BrowserAdmissionSettings(AdmissionSettings):
    # Disable dotenv at the class level so the typed constructor needs no runtime-only kwargs.
    model_config = SettingsConfigDict(env_file=None)


class Scenario(BaseModel):
    memory: bool = False
    mode: Literal[
        "success",
        "pending",
        "error-once",
        "long",
        "tables",
        "clarification",
        "clarification-failure",
    ] = "success"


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


class SyntheticTableService(ChatService):
    def __init__(self) -> None:
        super().__init__(
            Settings(reader_password=SecretStr("synthetic"), analytical_tools=False),
            model=SchemaModel(),
        )
        self.calls: list[str] = []

    def execution_deadline(self) -> ExecutionDeadline:
        return ExecutionDeadline()

    async def answer_with_activity(
        self,
        message: str,
        history: list[tuple[str, str]] | None = None,
        *,
        attachments: list[TableAttachment] | None = None,
        deadline: ExecutionDeadline | None = None,
    ) -> tuple[str, list[str], list[ToolActivity]]:
        self.calls.append(message)
        budget = ToolBudget(self.settings, execution=deadline)
        registry = budget.results
        columns = [
            TableColumn(key="name", label="Stored game name"),
            TableColumn(key="score", label="Value", format="number"),
            TableColumn(key="known", label="Value", format="boolean"),
        ]
        rows: list[dict[str, str | int | float | bool | None]] = [
            {
                "name": '<img src=x onerror="alert(1)">' if i == 0 else f"Game {i}",
                "score": score,
                "known": None if i == 0 else i % 2 == 0,
            }
            for i, score in enumerate([100, 2, 10, 4, 5, 6, 7, 8, 9, 1, 3, 11])
        ]
        full = registry.retain(columns, rows, truncated=True)
        empty = registry.retain(columns, [], truncated=False)
        activity = []
        for result_id, title in [
            (full, "Stored query rows"),
            (empty, "Empty query rows"),
        ]:
            arguments = {
                "result_id": result_id,
                "column_keys": [c.key for c in columns],
                "title": title,
            }
            result = await dispatch("display_table", arguments, budget)
            if not result["ok"]:
                raise RuntimeError("Synthetic selection failed.")
            activity.append(describe_tool_activity("display_table", arguments, result))
        if attachments is not None:
            attachments.extend(registry.attachments())
        return (
            "These supplied results include numeric values and unknowns.",
            [],
            activity,
        )


def configure_scenario(app: FastAPI, scenario: Scenario) -> None:
    if scenario.mode.startswith("clarification"):
        app.state.service = browser_clarification.service(
            scenario.mode.endswith("failure")
        )
        query_tools.retrieve = browser_clarification.retrieve
        app.state.admission.settings = BrowserAdmissionSettings(
            requests=200, window_seconds=60, max_runs=1, max_clients=1
        )
    else:
        app.state.admission.settings = BrowserAdmissionSettings(
            requests=10, window_seconds=60, max_runs=1, max_clients=1
        )
        app.state.service = (
            SyntheticTableService()
            if scenario.mode == "tables"
            else SyntheticService(scenario.mode)
        )


def register_upload_fixture(app: FastAPI) -> None:
    @app.post("/__fixture/documents/upload", include_in_schema=False, status_code=201)
    async def fixture_upload(request: Request) -> dict[str, object]:
        # Synthetic browser-only transport fixture, excluded from production images.
        await request.body()
        app.state.upload_calls += 1
        if app.state.upload_calls > 1:
            raise AppError(
                "document_scanner_unavailable",
                "ClamAV is unavailable. Ask an operator to check the scanner, then retry.",
                503,
            )
        await asyncio.wait_for(app.state.service.release.wait(), timeout=30)
        return {"document_id": "a" * 64, "pages": 1, "chunks": 2, "status": "indexed"}


def fixture_app(dist: Path) -> FastAPI:
    app = create_app(
        service=SyntheticService(),
        web_dist=dist,
        require_web_assets=True,
        admission_settings=BrowserAdmissionSettings(
            requests=10, window_seconds=60, max_runs=1, max_clients=1
        ),
    )

    register_upload_fixture(app)

    @app.post("/__fixture/reset", include_in_schema=False)
    async def reset(scenario: Scenario) -> dict[str, bool]:
        if app.state.admission.active_runs:
            raise HTTPException(409, "A request is still active.")
        for identifier, entry in list(app.state.conversations.entries.items()):
            await app.state.conversations.remove(identifier, entry)
        app.state.upload_calls = 0
        app.state.memory_enabled = scenario.memory
        configure_scenario(app, scenario)
        app.state.admission.clients.clear()
        app.state.snapshot_admission.clients.clear()
        return {"reset": True}

    @app.post("/__fixture/hold", include_in_schema=False)
    async def hold() -> dict[str, bool]:
        app.state.fixture_slot = app.state.admission.run_slot()
        app.state.fixture_slot.__enter__()
        return {"held": True}

    @app.post("/__fixture/unhold", include_in_schema=False)
    async def unhold() -> dict[str, bool]:
        app.state.fixture_slot.__exit__(None, None, None)
        return {"released": True}

    @app.post("/__fixture/release", include_in_schema=False)
    async def release() -> dict[str, bool]:
        app.state.service.release.set()
        return {"released": True}

    @app.get("/__fixture/state", include_in_schema=False)
    async def state() -> dict[str, list[str]]:
        return {"calls": getattr(app.state.service, "calls", [])}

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
