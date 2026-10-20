"""Check optional scanning with disposable CLI substitutes; real rules use --verify."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from scripts import scan_code


@pytest.fixture
def code_runner(tmp_path):
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    shutil.copyfile(scan_code.__file__, root / "scripts" / "scan_code.py")
    shutil.copytree(scan_code.ROOT / ".semgrep", root / ".semgrep")
    (root / ".gitignore").write_text(".tools/\nnode_modules/\n.env*\n")
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)  # noqa: S603,S607
    for name in ("tests/check.py", "scripts/tool.py", "apps/a.ts", "apps/a.tsx"):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# source\n" if name.endswith(".py") else "// source\n")
    settings = tmp_path / "mode.json"
    binary = root / ".tools" / "bin" / "semgrep"
    binary.parent.mkdir(parents=True)
    binary.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\nfrom pathlib import Path\n"
        f"mode = json.loads(Path({str(settings)!r}).read_text())\n"
        "assert 'SEMGREP_APP_TOKEN' not in os.environ\n"
        "assert 'DATABASE_URL' not in os.environ\n"
        "assert 'SEMGREP_RULES' not in os.environ\n"
        "if '--version' in sys.argv:\n"
        f"    print(mode.get('version', {scan_code.SEMGREP_VERSION!r})); sys.exit(0)\n"
        "for flag in ['--oss-only', '--error', '--strict', '--metrics=off', '--disable-version-check']:\n"
        "    assert flag in sys.argv\n"
        "paths = sorted(p.as_posix() for p in Path('work').rglob('*') if p.is_file())\n"
        "assert 'work/tests/check.py' in paths\n"
        "assert 'work/scripts/tool.py' in paths\n"
        "assert not any('node_modules' in p or 'generated' in p for p in paths)\n"
        "report = {'version': '1.140.0', 'engine_requested': 'OSS', 'results': [],\n"
        "          'errors': [], 'skipped_rules': [], 'paths': {'scanned': paths}}\n"
        "if mode.get('drop_target'): report['paths']['scanned'].pop()\n"
        "if mode.get('missing_field'): del report[mode['missing_field']]\n"
        "report.update(mode.get('report', {}))\n"
        "print('broken JSON' if mode.get('malformed') else json.dumps(report))\n"
        "sys.exit(mode.get('status', 0))\n"
    )
    binary.chmod(0o700)

    def invoke(mode=None):
        settings.write_text(json.dumps(mode or {}))
        return subprocess.run(  # noqa: S603
            [sys.executable, str(root / "scripts" / "scan_code.py")],
            cwd=tmp_path,
            env={
                **os.environ,
                "PATH": "/usr/bin:/bin",
                "SEMGREP_APP_TOKEN": "unused",
                "DATABASE_URL": "unused",
                "SEMGREP_RULES": "https://example.invalid",
            },
            text=True,
            capture_output=True,
            check=False,
        )

    return root, binary, invoke


def test_full_inventory_and_private_environment(code_runner):
    root, _, invoke = code_runner
    for name in (
        "node_modules/bad.ts",
        "data/raw/bad.py",
        "apps/web/src/generated/api.d.ts",
    ):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("not source")
    result = invoke()
    assert result.returncode == 0, result.stderr
    assert "All 5 selected targets scanned" in result.stdout


@pytest.mark.parametrize(
    "mode",
    [
        {"version": "0.0.1"},
        {"status": 2},
        {"status": 1},
        {"malformed": True},
        {"drop_target": True},
        {"missing_field": "errors"},
        {"missing_field": "results"},
        {"report": {"errors": [{"type": "ParseError"}]}},
        {"report": {"errors": [{"type": "Timeout"}]}},
        {"report": {"skipped_rules": ["bad-rule"]}},
        {"report": {"time": {"fixpoint_timeouts": ["rule"]}}},
        {"report": {"engine_requested": "PRO"}},
    ],
)
def test_failures_never_pass(code_runner, mode):
    _, _, invoke = code_runner
    result = invoke(mode)
    assert result.returncode == 1
    assert "Not a clean result" in result.stderr


@pytest.mark.parametrize("status", [0, 1])
def test_every_finding_blocks_even_with_zero_exit_status(code_runner, status):
    _, _, invoke = code_runner
    result = invoke(
        {
            "status": status,
            "report": {
                "results": [
                    {
                        "path": "work/apps/a.ts",
                        "start": {"line": 3},
                        "check_id": "rule-id",
                        "extra": {"message": "finding", "severity": "INFO"},
                    }
                ]
            },
        }
    )
    assert result.returncode == 1
    assert "apps/a.ts:3: rule-id" in result.stdout


def test_missing_tool(code_runner):
    _, binary, invoke = code_runner
    binary.unlink()
    result = invoke()
    assert result.returncode == 1
    assert "Semgrep is missing" in result.stderr


@pytest.mark.parametrize("change", ["empty_rules", "modified_rule", "missing_language"])
def test_missing_inventory_fails(code_runner, change):
    root, _, invoke = code_runner
    if change == "empty_rules":
        (root / ".semgrep/manifest.json").write_text('{"rules": []}')
    elif change == "modified_rule":
        next((root / ".semgrep/rules").rglob("*.yaml")).write_text("rules: []")
    else:
        (root / "apps/a.tsx").unlink()
    assert invoke().returncode == 1


def test_process_timeout_fails(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["scan_code.py"])

    def timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("semgrep", 180)

    monkeypatch.setattr(scan_code, "run", timeout)
    monkeypatch.setattr(scan_code.shutil, "which", lambda _: "/fake/semgrep")
    assert scan_code.main() == 1
    assert "Not a clean result" in capsys.readouterr().err


def test_symlink_target_fails(code_runner):
    root, _, invoke = code_runner
    (root / "apps/link.py").symlink_to(root / "scripts/tool.py")
    assert invoke().returncode == 1


def test_invalid_python_cannot_be_reported_clean(code_runner):
    root, _, invoke = code_runner
    (root / "scripts/broken.py").write_text("def invalid(:\n")
    result = invoke()
    assert result.returncode == 1
    assert "Python parse failed at scripts/broken.py:1" in result.stderr
