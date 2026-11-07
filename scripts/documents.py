"""Explicit operator commands for the local document corpus."""

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.document_answer import retrieve  # noqa: E402
from app.document_pipeline import import_document  # noqa: E402
from app.document_store import DocumentStore, Encoder  # noqa: E402
from app.documents import (  # noqa: E402
    DocumentSettings,
    evidence_text,
)
from app.tool_contracts import DocumentSearchInput  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "setup", help="Explicitly create Neo4j constraints and indexes."
    )
    commands.add_parser("warmup", help="Download and load the pinned embedding model.")
    importer = commands.add_parser(
        "import", help="Validate, scan, store, and index documents."
    )
    importer.add_argument("files", type=Path, nargs="+")
    search = commands.add_parser(
        "search", help="Test read-only hybrid retrieval without an LLM."
    )
    search.add_argument("query", help="Standalone query, at most 1000 characters.")
    args = parser.parse_args()
    # Libraries must not dump document text, provider endpoints, or credentials.
    logging.disable(logging.CRITICAL)
    try:
        settings = DocumentSettings()
        if args.command == "warmup":
            Encoder(allow_download=True, cache=settings.model_cache).encode(
                ["Model readiness check."]
            )
            print("Document embedding model is ready.")
        elif args.command == "setup":
            with DocumentStore(settings) as store:
                store.setup()
            print("Document indexes are ready.")
        elif args.command == "search":
            query = DocumentSearchInput(query=args.query).query
            passages = retrieve(settings, query)
            print(
                json.dumps(
                    {
                        "passages": [
                            json.loads(evidence_text(p, p.id)) for p in passages
                        ]
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            for path in args.files:
                identifier, pages, count = import_document(path, settings)
                print(f"Imported {identifier}: {pages} pages, {count} chunks.")
    except Exception:
        if args.command == "search":
            print(
                "Document search failed. Check the query, existing indexes, local model cache, "
                "and Neo4j configuration. No import or index maintenance was performed.",
                file=sys.stderr,
            )
            return 1
        print(
            "Document operation failed. Check the supported format and limits, ClamAV, "
            "Tesseract, model availability, and Neo4j configuration. "
            "Earlier completed files remain; the failed file's index transaction was rolled back.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
