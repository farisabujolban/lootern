"""Reject Markdown outside the repository's documented locations."""

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = (".agents/skills/", "docs/decisions/", "docs/design/", "docs/templates/")
FILENAMES = {"AGENTS.md", "README.md", "proposal.md", "midterm-report.md"}


def main() -> int:
    git = shutil.which("git")
    if git is None:
        raise RuntimeError("Git is required to check repository documentation.")
    # Include new files before staging; Git still excludes ignored tool outputs.
    result = subprocess.run(  # noqa: S603
        [git, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    paths = {
        Path(name)
        for name in result.stdout.decode("utf-8").split("\0")
        if name and Path(name).suffix.lower() == ".md" and (ROOT / name).is_file()
    }
    unexpected = sorted(
        path.as_posix()
        for path in paths
        if path.name not in FILENAMES and not path.as_posix().startswith(DIRECTORIES)
    )
    if unexpected:
        print("Markdown outside allowed locations:")
        for name in unexpected:
            print(f"  {name}")
        print("See README.md#documentation-conventions for placement and ownership.")
        return 1
    print(f"All {len(paths)} Markdown files use allowed locations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
