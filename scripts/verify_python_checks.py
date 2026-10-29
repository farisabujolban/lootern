"""Verify that the shared Python configuration rejects representative violations."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def run_tool(*arguments: str) -> subprocess.CompletedProcess[str]:
    # Fixed modules and disposable local fixtures, passed without a shell.
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", *arguments],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def require_result(
    result: subprocess.CompletedProcess[str],
    expected_status: int,
    diagnostics: tuple[str, ...] = (),
) -> None:
    if result.returncode != expected_status or any(
        diagnostic not in result.stdout for diagnostic in diagnostics
    ):
        raise RuntimeError(f"Unexpected checker result:\n{result.stdout}")


def main() -> None:
    # Place probes in the application so its actual mypy overrides apply.
    with TemporaryDirectory(prefix="quality_probe_", dir=ROOT / "apps/api/app") as temp:
        fixture = Path(temp) / "probe.py"
        fixture.write_text(
            "from app.contracts import StatelessChatRequest\n\n"
            'request = StatelessChatRequest(message="schema")\n'
        )
        require_result(run_tool("mypy", str(fixture)), 0)
        require_result(run_tool("deptry", ".", "--no-ansi"), 0)
        require_result(run_tool("ruff", "check", str(fixture)), 0)

        fixture.write_text('import os\n\nvalue = os.path.join("data", "probe.csv")\n')
        require_result(run_tool("ruff", "check", str(fixture)), 1, ("PTH118",))

        fixture.write_text(
            "from app.contracts import StatelessChatRequest\n"
            "request = StatelessChatRequest(message=123)\n"
            "def unchecked():\n"
            '    count: int = "invalid"\n'
        )
        require_result(
            run_tool("mypy", str(fixture)),
            1,
            ("[arg-type]", "[assignment]", "[no-untyped-def]"),
        )

        # Catch missing, transitive-only, and development-only application imports.
        fixture.write_text(
            "import lootern_missing_dependency_probe\nimport langsmith\nimport pytest\n"
        )
        require_result(
            run_tool("deptry", ".", "--no-ansi"), 1, ("DEP001", "DEP003", "DEP004")
        )
        # Removing real imports must also flag unused runtime dependencies.
        fixture.write_text("pass\n")
        require_result(
            run_tool("deptry", str(fixture.parent), "--no-ansi"), 1, ("DEP002",)
        )

        fixture.write_text("print('used probe')\n")
        require_result(run_tool("vulture"), 0)
        fixture.write_text("def unused_vulture_probe():\n    return 1\n")
        require_result(run_tool("vulture"), 3, ("unused_vulture_probe",))

        fixture.write_text(
            "def BadName(value):\n"
            "    assert value\n"
            "    eval(value)\n"
            + "".join(
                f"    if value == {number}:\n        return {number}\n"
                for number in range(11)
            )
        )
        lint = run_tool("ruff", "check", str(fixture), "--output-format", "json")
        if lint.returncode != 1:
            raise RuntimeError(f"Ruff did not reject violations:\n{lint.stdout}")
        codes = {diagnostic["code"] for diagnostic in json.loads(lint.stdout)}
        if not {"N802", "C901", "S101", "S307"} <= codes:
            raise RuntimeError(f"Missing Ruff diagnostics: {codes}")
    print(
        "Python checks rejected type, dependency, naming, complexity, security, "
        "pathlib, and unused-code violations."
    )


if __name__ == "__main__":
    main()
