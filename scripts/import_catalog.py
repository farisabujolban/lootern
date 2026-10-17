"""Import the pinned catalog/monthly artifacts with explicit recovery options."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.settings import Settings  # noqa: E402

from scripts.catalog_loader import (  # noqa: E402
    CATALOG_HASH,
    MONTHLY_HASH,
    PROCESSING_VERSION,
    ImportLoadError,
    import_file,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("catalog", "monthly"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--processing-version", default=PROCESSING_VERSION)
    parser.add_argument("--reprocess", action="store_true")
    parser.add_argument("--correct-source", type=int)
    args = parser.parse_args()
    if args.correct_source is not None and (
        args.kind != "monthly" or not args.reprocess
    ):
        parser.error("--correct-source requires monthly --reprocess")
    try:
        result = import_file(
            Settings.load(),
            args.kind,
            args.path,
            processing_version=args.processing_version,
            reprocess=args.reprocess,
            correction_source=args.correct_source,
            expected_hash=CATALOG_HASH if args.kind == "catalog" else MONTHLY_HASH,
        )
        print(json.dumps(result, sort_keys=True))
    except ImportLoadError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None
    except Exception as exc:
        print(
            f"Import failed ({type(exc).__name__}); inspect its import attempt.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
