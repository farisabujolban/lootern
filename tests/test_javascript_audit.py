"""Exercise pnpm's report boundary and the local push policy without a registry."""

import json
import subprocess
from unittest.mock import Mock

import pytest

from scripts import audit_javascript


def report(severity=None):
    counts = dict.fromkeys(audit_javascript.SEVERITIES, 0)
    advisories = {}
    if severity:
        counts[severity] = 1
        advisories["123"] = {"severity": severity, "title": "Synthetic advisory"}
    return json.dumps(
        {"metadata": {"vulnerabilities": counts}, "advisories": advisories}
    )


@pytest.mark.parametrize(
    ("severity", "expected"),
    [(None, 0), ("low", 0), ("moderate", 0), ("high", 1), ("critical", 1)],
)
def test_complete_report_and_threshold(monkeypatch, capsys, severity, expected):
    output = report(severity)
    runner = Mock(
        return_value=subprocess.CompletedProcess([], int(bool(severity)), output, "")
    )
    monkeypatch.setattr(audit_javascript.subprocess, "run", runner)

    assert audit_javascript.main() == expected
    assert output in capsys.readouterr().out
    assert runner.call_args.args[0] == [
        "pnpm",
        "audit",
        "--json",
        "--audit-level=low",
        "--optional",
        "--ignore-registry-errors=false",
    ]
    assert runner.call_args.kwargs == {
        "cwd": audit_javascript.ROOT,
        "capture_output": True,
        "text": True,
        "check": False,
        "timeout": 90,
    }


@pytest.mark.parametrize(
    ("status", "output"),
    [
        (1, '{"error": {"message": "Service unavailable"}}'),
        (1, '{"code": "ECONNRESET", "message": "Network error"}'),
        (0, "not JSON"),
        (0, "{}"),
        (0, "[]"),
        (0, '{"metadata": null}'),
        (0, '{"metadata": {"vulnerabilities": []}}'),
        (1, report()),
        (2, report()),
        (-15, report()),
    ],
)
def test_errors_fail_closed(monkeypatch, capsys, status, output):
    monkeypatch.setattr(
        audit_javascript.subprocess,
        "run",
        Mock(
            return_value=subprocess.CompletedProcess([], status, output, "diagnostic")
        ),
    )
    assert audit_javascript.main() == 1
    captured = capsys.readouterr()
    assert output in captured.out
    assert "diagnostic" in captured.err
    assert "Not a clean result" in captured.err


def test_missing_pnpm_fails_closed(monkeypatch, capsys):
    monkeypatch.setattr(
        audit_javascript.subprocess, "run", Mock(side_effect=FileNotFoundError("pnpm"))
    )
    assert audit_javascript.main() == 1
    assert "Not a clean result" in capsys.readouterr().err


def test_registry_deadline_fails_closed_without_traceback(monkeypatch, capsys):
    monkeypatch.setattr(
        audit_javascript.subprocess,
        "run",
        Mock(side_effect=subprocess.TimeoutExpired(["pnpm", "audit"], 90)),
    )
    assert audit_javascript.main() == 1
    assert "timed out after 90 seconds. Not a clean result" in capsys.readouterr().err


@pytest.mark.parametrize("counts", [{}, {"high": -1}, {"high": True}, {"high": "0"}])
def test_invalid_counts_are_not_clean(counts):
    value = json.loads(report())
    value["metadata"]["vulnerabilities"] = counts
    with pytest.raises(ValueError):
        audit_javascript.report_status(json.dumps(value))


def test_invalid_advisory_is_not_clean():
    value = json.loads(report())
    value["advisories"] = {"123": {"severity": "unknown"}}
    with pytest.raises(ValueError):
        audit_javascript.report_status(json.dumps(value))


def test_each_invocation_runs_a_fresh_audit(monkeypatch):
    runner = Mock(
        side_effect=[
            subprocess.CompletedProcess([], 0, report(), ""),
            subprocess.CompletedProcess([], 1, report("critical"), ""),
        ]
    )
    monkeypatch.setattr(audit_javascript.subprocess, "run", runner)
    assert audit_javascript.main() == 0
    assert audit_javascript.main() == 1
    assert runner.call_count == 2


def test_mixed_severities_keep_every_finding(monkeypatch, capsys):
    value = json.loads(report())
    for severity in ("low", "moderate", "high", "critical"):
        value["metadata"]["vulnerabilities"][severity] = 1
        value["advisories"][severity] = {"severity": severity, "title": severity}
    output = json.dumps(value)
    monkeypatch.setattr(
        audit_javascript.subprocess,
        "run",
        Mock(return_value=subprocess.CompletedProcess([], 1, output, "")),
    )
    assert audit_javascript.main() == 1
    assert output in capsys.readouterr().out
