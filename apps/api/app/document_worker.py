"""Isolated upload ingestion. Only explicit maintenance may download models."""

import json
import logging
import resource
import sys
from pathlib import Path

from .contracts import AppError
from .document_pipeline import import_document
from .documents import DocumentSettings


def main() -> None:
    logging.disable(logging.CRITICAL)
    resource.setrlimit(resource.RLIMIT_CPU, (180, 180))
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024 * 1024,) * 2)
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (8 * 1024**3,) * 2)
    try:
        config = json.load(sys.stdin)
        identifier, pages, count = import_document(
            Path(sys.argv[1]),
            DocumentSettings(**config),
            allow_download=False,
            title=sys.argv[2],
        )
        print(
            json.dumps(
                {
                    "document_id": identifier,
                    "pages": pages,
                    "chunks": count,
                    "status": "indexed",
                }
            )
        )
    except AppError as error:
        print(
            json.dumps(
                {
                    "code": error.code,
                    "message": error.message,
                    "status": error.status,
                    "retryable": error.retryable,
                }
            )
        )


if __name__ == "__main__":
    main()
