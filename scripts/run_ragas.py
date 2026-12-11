"""Evaluate the document chat service against checked-in synthetic guides."""

import argparse
import asyncio
import hashlib
import json
import logging
import math
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from statistics import mean
from typing import Any, TypeVar
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_core.runnables.config import set_config_context
from pydantic import BaseModel, SecretStr, TypeAdapter

from scripts.test_documents import CHROMA_IMAGE, docker, wait_for_chroma

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.agent import ChatService  # noqa: E402
from app.contracts import AppError  # noqa: E402
from app.document_answer import NO_EVIDENCE, parse_tool_answer  # noqa: E402
from app.document_ingest import extract  # noqa: E402
from app.document_store import DocumentStore, Encoder  # noqa: E402
from app.documents import DocumentSettings, chunks  # noqa: E402
from app.settings import Settings  # noqa: E402
from app.tool_contracts import DocumentData, DocumentPassage  # noqa: E402

SUITE = ROOT / "evals/document-rag"
REPORTS = ROOT / "artifacts/ragas"
METRICS = ("faithfulness", "factual_correctness", "abstention")
CORRECTNESS_RUBRIC = {
    "score1_description": "No requested facts are correct.",
    "score2_description": "Some requested facts are correct, but the answer contains a material factual error.",
    "score3_description": "At least one requested fact is correct, but another is missing.",
    "score4_description": "The answer includes all main facts but misses a minor requested detail.",
    "score5_description": "The answer states all requested facts in the reference without error. Equivalent wording is correct.",
}
JudgeResponse = TypeVar("JudgeResponse", bound=BaseModel)


class Case(BaseModel):
    id: str
    question: str
    reference: str | None


class ChatTrace(BaseCallbackHandler):
    """Capture only document passages sent to Gemini and the final claim text."""

    run_inline = True
    raise_error = True

    def __init__(self) -> None:
        self.passages: dict[str, DocumentPassage] = {}
        self.final_text: str | None = None

    def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[BaseMessage]],
        **kwargs: Any,
    ) -> None:
        for batch in messages:
            for message in batch:
                if (
                    isinstance(message, ToolMessage)
                    and message.name == "search_documents"
                ):
                    result = json.loads(message.text)
                    if result["ok"]:
                        for passage in DocumentData.model_validate(
                            result["data"]
                        ).passages:
                            self.passages[passage.source_id] = passage

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for batch in response.generations:
            for result in batch:
                if (
                    isinstance(result, ChatGeneration)
                    and isinstance(result.message, AIMessage)
                    and not result.message.tool_calls
                ):
                    self.final_text = str(result.message.text)


@contextmanager
def isolated_chroma() -> Iterator[None]:
    name = f"lootern-ragas-{uuid4().hex}"
    try:
        docker(
            "run",
            "-d",
            "--name",
            name,
            "--tmpfs",
            "/data",
            "-p",
            "127.0.0.1::8000",
            CHROMA_IMAGE,
        )
        port = docker("port", name, "8000/tcp").rsplit(":", 1)[1]
        wait_for_chroma(int(port))
        # The real tool constructs DocumentSettings on each call.
        os.environ.update(CHROMA_HOST="127.0.0.1", CHROMA_PORT=port)
        yield
    finally:
        try:
            docker("rm", "-f", name)
        except (OSError, subprocess.SubprocessError):
            print(
                "Could not remove the disposable Ragas Chroma container.",
                file=sys.stderr,
            )


def index_guides() -> None:
    guides = sorted((SUITE / "guides").glob("*.txt"))
    if not guides:
        raise ValueError("The benchmark has no guides.")
    settings = DocumentSettings()
    encoder = Encoder(cache=settings.model_cache)
    with DocumentStore(settings) as store:
        store.setup()
        # The benchmark owns these fixtures. Start with indexing, outside upload handling.
        for guide in guides:
            data = guide.read_bytes()
            document_id = hashlib.sha256(data).hexdigest()
            pages = extract(data, guide.suffix)
            passages = chunks(document_id, pages, encoder.token_count)
            store.put(document_id, guide.name, guide.suffix, pages, passages, encoder)


def valid_score(value: float) -> float:
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("Ragas returned a missing or invalid score.")
    return float(value)


async def score_case(
    case: Case, service: ChatService, faithfulness: Any, correctness: Any
) -> dict[str, Any]:
    trace = ChatTrace()
    with set_config_context({"callbacks": [trace]}) as context:
        task = context.run(
            asyncio.create_task, service.answer_with_activity(case.question, history=[])
        )
        answer, _, activity = await task
    if trace.final_text is None or any(item.status == "error" for item in activity):
        raise ValueError("Chat did not complete with a usable trace.")

    grounded = parse_tool_answer(trace.final_text)
    claims = [claim.text for claim in grounded.claims]
    claims.extend(claim.text for claim in grounded.database_claims)
    contexts = [passage.text for passage in trace.passages.values()]
    scores: dict[str, float | None] = dict.fromkeys(METRICS)
    result = {
        **case.model_dump(),
        "response": answer,
        "retrieved_passages": [
            passage.model_dump() for passage in trace.passages.values()
        ],
        "scores": scores,
    }
    if case.reference is None:
        scores["abstention"] = float(answer == NO_EVIDENCE and not claims)
    elif not claims:
        # An empty answer misses every reference fact. It has no claims to ground.
        scores["factual_correctness"] = 0.0
    else:
        response = "\n".join(claims)
        try:
            if contexts:
                grounded_score = await asyncio.wait_for(
                    faithfulness.ascore(
                        user_input=case.question,
                        response=response,
                        retrieved_contexts=contexts,
                    ),
                    timeout=90,
                )
                scores["faithfulness"] = valid_score(grounded_score.value)
            else:
                scores["faithfulness"] = 0.0
            factual_score = await asyncio.wait_for(
                correctness.ascore(
                    user_input=case.question,
                    response=response,
                    reference=case.reference,
                ),
                timeout=90,
            )
            scores["factual_correctness"] = valid_score((factual_score.value - 1) / 4)
            result["factual_correctness_reason"] = factual_score.reason
        except Exception as error:
            result["error"] = f"judge_{type(error).__name__}"
    return result


async def evaluate(cases: list[Case], service: ChatService) -> list[dict[str, Any]]:
    from ragas.llms.base import InstructorBaseRagasLLM
    from ragas.metrics.collections import Faithfulness, RubricsScoreWithReference

    class GeminiJudge(InstructorBaseRagasLLM):
        """Use the chat model's native JSON schema support for Ragas verdicts."""

        def generate(
            self, prompt: str, response_model: type[JudgeResponse]
        ) -> JudgeResponse:
            result = service.model.with_structured_output(response_model).invoke(prompt)
            return response_model.model_validate(result)

        async def agenerate(
            self, prompt: str, response_model: type[JudgeResponse]
        ) -> JudgeResponse:
            result = await service.model.with_structured_output(response_model).ainvoke(
                prompt
            )
            return response_model.model_validate(result)

    judge = GeminiJudge()
    faithfulness = Faithfulness(llm=judge)
    correctness = RubricsScoreWithReference(llm=judge, rubrics=CORRECTNESS_RUBRIC)
    results: list[dict[str, Any]] = []
    for case in cases:
        if results:
            # Chat and the judge share the same provider quota.
            await asyncio.sleep(25)
        print(f"Evaluating {case.id}...", flush=True)
        try:
            result = await score_case(case, service, faithfulness, correctness)
        except AppError as error:
            result = {**case.model_dump(), "error": error.code}
        except Exception as error:
            result = {**case.model_dump(), "error": type(error).__name__}
        results.append(result)
    return results


def write_report(model: str, cases: list[dict[str, Any]]) -> int:
    summary = {}
    for metric in METRICS:
        scores = [case["scores"][metric] for case in cases if "scores" in case]
        values = [score for score in scores if score is not None]
        summary[metric] = {
            "mean": mean(values) if values else None,
            "count": len(values),
        }
    failures = sum("error" in case for case in cases)
    report = {"model": model, "summary": summary, "errors": failures, "cases": cases}
    directory = REPORTS / uuid4().hex
    directory.mkdir(parents=True)
    path = directory / "results.json"
    path.write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    for metric, result in summary.items():
        score = result["mean"]
        value = f"{score:.3f}" if score is not None else "n/a"
        print(f"{metric}: {value} ({result['count']} scored)")
    print(f"{len(cases)} cases, {failures} execution errors. Report: {path}")
    return int(failures > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", dest="case_id", help="Run a single case by ID.")
    args = parser.parse_args()
    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    logging.disable(logging.CRITICAL)
    try:
        settings = Settings(
            # The chat graph still advertises schema lookup in document-only mode.
            host="/dev/null",
            owner_password=SecretStr(""),
            reader_password=SecretStr("unused-by-document-eval"),
            document_rag=True,
            analytical_tools=False,
            conversation_memory=False,
            clarification_enabled=False,
        )
        service = ChatService(settings)
        cases = TypeAdapter(list[Case]).validate_json(
            (SUITE / "cases.json").read_bytes()
        )
        if args.case_id is not None:
            cases = [case for case in cases if case.id == args.case_id]
            if not cases:
                parser.error(f"unknown case ID: {args.case_id}")
        if not cases:
            raise ValueError("The benchmark has no cases.")
        with isolated_chroma():
            index_guides()
            results = asyncio.run(evaluate(cases, service))
        return write_report(settings.model, results)
    except AppError as error:
        print(f"Document evaluation could not start: {error.code}.", file=sys.stderr)
    except (ImportError, OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print(
            "Document evaluation could not run. Check Docker, the document model cache, "
            "and the optional Ragas installation.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
