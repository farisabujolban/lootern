"""Report all pnpm advisories; block high/critical findings and audit errors."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEVERITIES = ("info", "low", "moderate", "high", "critical")
AUDIT_TIMEOUT_SECONDS = 90


def report_status(output: str, returncode: int = 0) -> int:
    """Reject incomplete reports before applying the vulnerability threshold."""
    report = json.loads(output)
    if not isinstance(report, dict) or "error" in report:
        raise ValueError("Missing audit report or audit service error")
    counts = report.get("metadata", {}).get("vulnerabilities", {})
    advisories = report.get("advisories")
    if not isinstance(advisories, dict) or any(
        type(counts.get(severity)) is not int or counts[severity] < 0
        for severity in SEVERITIES
    ):
        raise ValueError("Missing or invalid vulnerability counts/advisories")
    if returncode and not any(counts.values()):
        raise ValueError("pnpm failed without reporting vulnerabilities")
    for advisory in advisories.values():
        if not isinstance(advisory, dict) or advisory.get("severity") not in SEVERITIES:
            raise ValueError("Missing or invalid advisory severity")
    return int(
        counts["high"] > 0
        or counts["critical"] > 0
        or any(item["severity"] in ("high", "critical") for item in advisories.values())
    )


def main() -> int:
    print(
        "Audit scope: pnpm-lock.yaml, entire workspace including root, "
        "production, development, and optional dependencies. "
        "All findings are reported; high/critical findings block pushes.",
        flush=True,
    )
    try:
        # Read the shared lockfile at the root; do not filter workspace packages.
        # Omit --prod/--dev: pnpm normalizes either flag to an exclusive scope.
        result = subprocess.run(  # noqa: S603
            [  # noqa: S607 - Use the installed pnpm on the developer tool PATH.
                "pnpm",
                "audit",
                "--json",
                "--audit-level=low",
                "--optional",
                "--ignore-registry-errors=false",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=AUDIT_TIMEOUT_SECONDS,
        )
        # Keep the complete report, including low/moderate findings and all paths.
        print(result.stdout, end="", flush=True)
        print(result.stderr, end="", file=sys.stderr, flush=True)
        if result.returncode not in (0, 1):
            raise ValueError(f"pnpm audit exited with status {result.returncode}")
        status = report_status(result.stdout, result.returncode)
    except subprocess.TimeoutExpired:
        print(
            f"JavaScript audit timed out after {AUDIT_TIMEOUT_SECONDS} seconds. "
            "Not a clean result.",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, AttributeError, TypeError) as error:
        print(f"JavaScript audit failed: {error}. Not a clean result.", file=sys.stderr)
        return 1
    if status:
        print("JavaScript audit found high/critical vulnerabilities.", file=sys.stderr)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
