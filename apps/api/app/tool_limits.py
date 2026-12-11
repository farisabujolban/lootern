"""Request-owned budgets. Reserve calls before validation or concurrent dispatch."""

import time
from dataclasses import InitVar, dataclass, field

from .contracts import AppError
from .model_execution import ExecutionDeadline
from .settings import Settings
from .table_attachments import ResultRegistry
from .tool_contracts import DocumentPassage


@dataclass
class ToolBudget:
    settings: Settings
    execution: InitVar[ExecutionDeadline | None] = None
    deadline: float = field(init=False)
    results: ResultRegistry = field(init=False)
    calls: int = 0
    schema_succeeded: bool = False
    document_passages: list[DocumentPassage] = field(default_factory=list)

    def __post_init__(self, execution: ExecutionDeadline | None) -> None:
        self.results = ResultRegistry(
            max_results=self.settings.agent_tool_calls,
            max_rows=self.settings.tool_max_rows,
            max_bytes=self.settings.tool_max_bytes,
        )
        self.deadline = (
            execution.expires_at
            if execution is not None
            else time.monotonic() + self.settings.agent_timeout_seconds
        )

    def remaining(self) -> float:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise AppError(
                "execution_limit", "The execution deadline was reached.", 504, False
            )
        return remaining

    def reserve(self) -> None:
        # No await between the check and increment, including parallel tool batches.
        self.remaining()
        if self.calls >= self.settings.agent_tool_calls:
            raise AppError(
                "execution_limit", "The tool call limit was reached.", 502, False
            )
        self.calls += 1

    def clear(self) -> None:
        self.results.clear()
        self.document_passages.clear()
