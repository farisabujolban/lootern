"""Export the code-owned contract without starting application services."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.factory import create_app  # noqa: E402


def main() -> None:
    target = Path(sys.argv[1])
    target.write_text(
        json.dumps(create_app().openapi(), sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
