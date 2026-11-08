"""Direct, read-only document retrieval under the shared request budget."""

import asyncio
import json

from .document_answer import DOCUMENT_LIMITATION, retrieve
from .documents import DocumentSettings, Passage, evidence_text, select_context
from .tool_contracts import DocumentData, DocumentPassage, Metadata, Success
from .tool_limits import ToolBudget


def as_passage(value: DocumentPassage) -> Passage:
    fields = value.model_dump()
    return Passage(id=fields.pop("source_id"), **fields)


async def search_documents(query: str, budget: ToolBudget) -> Success[DocumentData]:
    settings = DocumentSettings()
    # Native encoding/Chroma work cannot be cancelled by cancelling to_thread.
    # Retain admission through teardown and discard late results on cancellation.
    task = asyncio.create_task(asyncio.to_thread(retrieve, settings, query))
    try:
        found = await asyncio.shield(task)
    except asyncio.CancelledError:
        # A disconnect and deadline may both cancel the runner during teardown.
        # Neither cancellation may detach the still-running native worker.
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        await asyncio.gather(task, return_exceptions=True)
        raise
    budget.remaining()
    previous = [as_passage(value) for value in budget.document_passages]
    selected = select_context([*previous, *found], settings.context_chars)
    values = [
        DocumentPassage.model_validate(json.loads(evidence_text(p, p.id)))
        for p in selected
    ]
    # The evidence cap is cumulative for the logical attempt. The complete
    # delivered envelope also obeys the ordinary byte limit; never cut a passage.
    result = Success(
        data=DocumentData(passages=values),
        metadata=Metadata(returned_rows=len(values), limitations=[DOCUMENT_LIMITATION]),
    )
    while (
        len(
            json.dumps(
                result.model_dump(mode="json"),
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode()
        )
        > budget.settings.tool_max_bytes
    ):
        if not values:
            raise ValueError("Document metadata exceeds the result limit.")
        values.pop()
        result.data.passages = values
        result.metadata.returned_rows = len(values)
        result.metadata.truncated = True
    budget.remaining()
    budget.document_passages = list(values)
    return result
