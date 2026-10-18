"""Check that security tooling fails closed without changing application state."""

import hashlib
import io
import os
import shlex
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import audit_python, check_secrets


@pytest.mark.parametrize("arguments", [("--only", "probe.txt"), ("--all",)])
def test_commit_preserves_temporary_hook_index(tmp_path, arguments):
    repo = tmp_path / "repo"
    repo.mkdir()
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }

    def git(*args):
        result = check_secrets.run("git", *args, cwd=repo, env=environment)
        result.check_returncode()
        return result

    git("init", "--quiet")
    git("config", "user.email", "security-test@example.invalid")
    git("config", "user.name", "Security test")
    git("config", "commit.gpgsign", "false")
    git("config", "core.hooksPath", str(repo / "disabled-hooks"))
    fixture = repo / "probe.txt"
    fixture.write_text("Original content.\n")
    git("add", "probe.txt")
    git("commit", "--quiet", "-m", "clean fixture")
    original_head = git("rev-parse", "HEAD").stdout

    hooks = repo / "hooks"
    hooks.mkdir()
    hook = hooks / "pre-commit"
    # Exercise the scanner's subprocess boundary without requiring Gitleaks in CI.
    probe = hooks / "probe.py"
    probe.write_text(
        "import sys\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {str(check_secrets.ROOT)!r})\n"
        "from scripts import check_secrets\n"
        "result = check_secrets.run('git', 'diff', '--cached', '--exit-code', "
        "cwd=Path.cwd())\n"
        "if result.returncode == 1:\n"
        "    print('Hook detected pending change')\n"
        "raise SystemExit(result.returncode)\n"
    )
    interpreter = shlex.quote(Path(sys.executable).as_posix())
    script = shlex.quote(probe.as_posix())
    hook.write_bytes(f"#!/bin/sh\nexec {interpreter} {script}\n".encode())
    hook.chmod(0o755)
    git("config", "core.hooksPath", str(hooks))
    fixture.write_text("The hook must inspect this pending change.\n")

    result = check_secrets.run(
        "git",
        "commit",
        "--quiet",
        *arguments,
        "-m",
        "blocked fixture",
        cwd=repo,
        env=environment,
    )

    assert result.returncode != 0
    assert "Hook detected pending change" in result.stdout + result.stderr
    assert git("rev-parse", "HEAD").stdout == original_head


def test_verification_isolates_git_hook_environment(monkeypatch, tmp_path):
    parent = tmp_path / "parent"
    parent.mkdir()
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    check_secrets.run(
        "git", "init", "--quiet", cwd=parent, env=environment
    ).check_returncode()
    git_dir = parent / ".git"
    original_config = (git_dir / "config").read_bytes()
    original_head = (git_dir / "HEAD").read_bytes()
    monkeypatch.setenv("GIT_DIR", str(git_dir))
    monkeypatch.setenv("GIT_WORK_TREE", str(parent))
    monkeypatch.setenv("GIT_INDEX_FILE", str(git_dir / "index"))
    monkeypatch.setenv("GIT_COMMON_DIR", str(git_dir))
    monkeypatch.setattr(
        check_secrets,
        "scan",
        Mock(
            side_effect=[
                subprocess.CompletedProcess([], status, "github-pat REDACTED", "")
                for status in [
                    0,
                    0,
                    0,
                    check_secrets.LEAK_STATUS,
                    0,
                    check_secrets.LEAK_STATUS,
                ]
            ]
        ),
    )

    check_secrets.verify()

    assert (git_dir / "config").read_bytes() == original_config
    assert (git_dir / "HEAD").read_bytes() == original_head
    assert not (git_dir / "index").exists()
    assert not list((git_dir / "refs" / "heads").iterdir())
    assert not (parent / "probe.txt").exists()


@pytest.mark.parametrize("status", [1, 2])
def test_export_failure_stops_before_audit(monkeypatch, capsys, status):
    runner = Mock(return_value=status)
    monkeypatch.setattr(audit_python, "run", runner)

    assert audit_python.main() == status
    runner.assert_called_once()
    assert "no audit was completed" in capsys.readouterr().err


@pytest.mark.parametrize("status", [0, 1, 2])
def test_audit_preserves_status_and_uses_fresh_locked_export(
    monkeypatch, capsys, status
):
    exports = []
    caches = []

    def run(arguments):
        if "export" in arguments:
            assert {"--locked", "--all-extras", "--all-groups"} <= set(arguments)
            assert "--no-hashes" not in arguments
            exports.append(Path(arguments[arguments.index("--output-file") + 1]))
            return 0
        assert {"--strict", "--require-hashes", "--disable-pip"} <= set(arguments)
        assert "--vulnerability-service=pypi" in arguments
        assert "--ignore-vuln" not in arguments
        assert Path(arguments[arguments.index("--requirement") + 1]) == exports[-1]
        cache = Path(arguments[arguments.index("--cache-dir") + 1])
        assert not cache.exists()
        cache.mkdir()
        caches.append(cache)
        return status

    monkeypatch.setattr(audit_python, "run", run)
    assert audit_python.main() == status
    assert audit_python.main() == status
    assert len(set(caches)) == 2
    assert all(not path.parent.exists() for path in exports + caches)
    output = capsys.readouterr()
    assert "all dependency groups" in output.out
    assert ("not a clean result" in output.err) == (status != 0)


def test_audit_runner_preserves_subprocess_failure(monkeypatch):
    runner = Mock(return_value=subprocess.CompletedProcess([], 7))
    monkeypatch.setattr(audit_python.subprocess, "run", runner)
    assert audit_python.run(["uv", "export", "--locked"]) == 7
    assert runner.call_args.kwargs == {"cwd": audit_python.ROOT, "check": False}


def test_history_rejects_shallow_checkout(monkeypatch, tmp_path):
    runner = Mock(return_value=subprocess.CompletedProcess([], 0, "true\n", ""))
    monkeypatch.setattr(check_secrets, "run", runner)
    with pytest.raises(RuntimeError, match="full Git checkout"):
        check_secrets.scan(tmp_path, staged=False)
    runner.assert_called_once()


def test_wrong_scanner_version_stops_scanning(monkeypatch, tmp_path):
    binary = tmp_path / "gitleaks"
    binary.touch()
    monkeypatch.setattr(check_secrets, "BINARY", binary)
    monkeypatch.setattr(
        check_secrets,
        "run",
        Mock(return_value=subprocess.CompletedProcess([], 0, "0.0.0\n", "")),
    )
    with pytest.raises(RuntimeError, match="Expected Gitleaks"):
        check_secrets.require_version()


def test_installer_rejects_checksum_mismatch_before_replacing_binary(
    monkeypatch, tmp_path
):
    binary = tmp_path / "gitleaks"
    binary.write_bytes(b"original binary")
    monkeypatch.setattr(check_secrets, "BINARY", binary)
    monkeypatch.setattr(check_secrets.platform, "system", lambda: "Linux")
    monkeypatch.setattr(check_secrets.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(
        check_secrets.urllib.request,
        "urlopen",
        lambda *args, **kwargs: io.BytesIO(b"bad"),
    )
    assert (
        hashlib.sha256(b"bad").hexdigest()
        != check_secrets.ARCHIVES[("Linux", "x86_64")][1]
    )
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        check_secrets.install()
    assert binary.read_bytes() == b"original binary"


@pytest.mark.parametrize("status", [0, 1, 2])
def test_scanner_errors_cannot_count_as_successful_detection(status):
    with pytest.raises(RuntimeError, match="verification failed"):
        check_secrets.require_detection(
            subprocess.CompletedProcess([], status, "github-pat REDACTED", ""), "probe"
        )


def test_failed_redaction_does_not_echo_secret(capsys):
    marker = "synthetic probe"
    with pytest.raises(RuntimeError, match="verification failed") as error:
        check_secrets.require_detection(
            subprocess.CompletedProcess(
                [], check_secrets.LEAK_STATUS, f"github-pat REDACTED {marker}", ""
            ),
            marker,
        )
    assert marker not in str(error.value)
    assert marker not in str(capsys.readouterr())


@pytest.mark.parametrize("machine", ["AMD64", "x86"])
def test_installer_reads_verified_windows_zip(monkeypatch, tmp_path, machine):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("gitleaks.exe", b"windows executable")
        bundle.writestr("../unwanted.txt", b"must never be extracted")
    data = archive.getvalue()
    binary = tmp_path / ".tools" / "gitleaks.exe"
    monkeypatch.setattr(check_secrets, "BINARY", binary)
    monkeypatch.setattr(check_secrets.platform, "system", lambda: "Windows")
    monkeypatch.setattr(check_secrets.platform, "machine", lambda: machine)
    name, _ = check_secrets.ARCHIVES[("Windows", machine)]
    monkeypatch.setitem(
        check_secrets.ARCHIVES,
        ("Windows", machine),
        (name, hashlib.sha256(data).hexdigest()),
    )
    urls = []

    def download(url, **kwargs):
        urls.append(url)
        return io.BytesIO(data)

    monkeypatch.setattr(check_secrets.urllib.request, "urlopen", download)
    version = Mock()
    monkeypatch.setattr(check_secrets, "require_version", version)
    check_secrets.install()
    assert binary.read_bytes() == b"windows executable"
    assert urls[0].endswith(f"_{name}.zip")
    assert not (tmp_path / "unwanted.txt").exists()
    version.assert_called_once()


def test_installer_still_reads_unix_tar(tmp_path):
    payload = tmp_path / "gitleaks"
    payload.write_bytes(b"unix executable")
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as bundle:
        bundle.add(payload, arcname="gitleaks")
    assert (
        check_secrets.unpack_binary(archive.getvalue(), windows=False)
        == b"unix executable"
    )
