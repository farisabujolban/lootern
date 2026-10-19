"""Exercise the image-scan CLI with disposable Docker/Trivy process substitutes."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.scan_image import TRIVY_VERSION

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "scan_image.py"
IMAGE_ID = "sha256:" + "a" * 64


@pytest.fixture
def scan_runner(tmp_path):
    root = tmp_path / "project"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    shutil.copyfile(SCRIPT, scripts / SCRIPT.name)
    tools = tmp_path / "bin"
    tools.mkdir()
    log = tmp_path / "commands.jsonl"
    substitute = f'''#!{sys.executable}
import json, os, signal, sys
from pathlib import Path
name = Path(sys.argv[0]).name
args = sys.argv[1:]
with Path(os.environ["SCAN_TEST_LOG"]).open("a") as stream:
    stream.write(json.dumps([name, *args]) + "\\n")
if name == "trivy" and args[0] == "version":
    print(json.dumps({{"Version": os.environ.get("SCAN_TEST_VERSION", "{TRIVY_VERSION}")}}))
    raise SystemExit(int(os.environ.get("SCAN_TEST_VERSION_STATUS", "0")))
if os.environ.get("SCAN_TEST_FAIL") == name + " " + " ".join(args[:2]):
    print("tool failure sentinel", file=sys.stderr)
    raise SystemExit(23)
if name == "docker" and args[:2] == ["context", "inspect"]:
    print("unix:///test/docker.sock")
if name == "docker" and args[:2] == ["image", "inspect"]:
    print("{IMAGE_ID}")
if name == "trivy" and args[0] == "image":
    assert not any(key.startswith("TRIVY_") for key in os.environ)
    assert Path(args[args.index("--config") + 1]).read_text() == "{{}}\\n"
    assert Path(args[args.index("--ignorefile") + 1]).read_text() == ""
    assert Path.cwd() != Path(os.environ["SCAN_TEST_ROOT"])
    if os.environ.get("SCAN_TEST_SIGNAL"):
        os.kill(os.getppid(), signal.SIGTERM)
    print("scanner diagnostic sentinel", file=sys.stderr)
    raise SystemExit(int(os.environ.get("SCAN_TEST_STATUS", "0")))
'''
    for name in ("docker", "trivy"):
        tool = tools / name
        tool.write_text(substitute)
        tool.chmod(0o700)

    def run(*args, missing=None, **environment):
        if missing:
            (tools / missing).unlink()
        result = subprocess.run(  # noqa: S603
            [sys.executable, str(scripts / SCRIPT.name), *args],
            cwd=tmp_path,
            env={
                **os.environ,
                "PATH": str(tools),
                "DOCKER_HOST": "",
                "DOCKER_CONTEXT": "",
                "SCAN_TEST_LOG": str(log),
                "SCAN_TEST_ROOT": str(root),
                **environment,
            },
            capture_output=True,
            text=True,
            check=False,
        )
        commands = (
            [json.loads(line) for line in log.read_text().splitlines()]
            if log.exists()
            else []
        )
        return result, commands

    return run


def test_builds_fresh_image_and_scans_its_exact_id(scan_runner):
    result, commands = scan_runner()
    assert result.returncode == 0, result.stderr
    build = next(command for command in commands if command[:2] == ["docker", "build"])
    tag = build[3]
    assert tag.startswith("lootern-scan:run-")
    assert ["docker", "image", "inspect", "--format", "{{.Id}}", tag] in commands
    scan = next(command for command in commands if command[:2] == ["trivy", "image"])
    for option, value in {
        "--image-src": "docker",
        "--scanners": "vuln",
        "--docker-host": "unix:///test/docker.sock",
        "--pkg-types": "os,library",
        "--severity": "HIGH,CRITICAL",
        "--exit-code": "1",
        "--format": "table",
    }.items():
        assert scan[scan.index(option) + 1] == value
    assert "--ignore-unfixed=false" in scan
    assert scan[-1] == IMAGE_ID
    assert IMAGE_ID in result.stdout
    assert commands[-1] == ["docker", "image", "rm", tag]


def test_existing_image_is_never_rebuilt_or_removed(scan_runner):
    result, commands = scan_runner("--image", "lootern-pre-push:run-123")
    assert result.returncode == 0, result.stderr
    assert not any(command[:2] == ["docker", "build"] for command in commands)
    assert not any(command[:3] == ["docker", "image", "rm"] for command in commands)


@pytest.mark.parametrize("arguments", [(), ("--image", "lootern-pre-push:run-123")])
def test_relative_path_scanner_survives_directory_change(
    scan_runner, tmp_path, arguments
):
    scanner_directory = tmp_path / "trivy-bin"
    scanner_directory.mkdir()
    (tmp_path / "bin" / "trivy").rename(scanner_directory / "trivy")

    result, commands = scan_runner(
        *arguments, PATH=os.pathsep.join([str(tmp_path / "bin"), "trivy-bin"])
    )

    assert result.returncode == 0, result.stderr
    assert any(command[:2] == ["trivy", "image"] for command in commands)


@pytest.mark.parametrize("status", ["1", "2", "23"])
def test_findings_and_scanner_or_update_errors_fail_and_clean_up(scan_runner, status):
    result, commands = scan_runner(SCAN_TEST_STATUS=status)
    assert result.returncode != 0
    assert "scanner diagnostic sentinel" in result.stderr
    assert "Not a clean result" in result.stderr
    assert commands[-1][:3] == ["docker", "image", "rm"]


@pytest.mark.parametrize("tool", ["docker", "trivy"])
def test_missing_tool_fails_before_build(scan_runner, tool):
    result, commands = scan_runner(missing=tool)
    assert result.returncode != 0
    assert "Not a clean result" in result.stderr
    assert not any(command[:2] == ["docker", "build"] for command in commands)


@pytest.mark.parametrize(
    "failure", ["docker info", "docker build --tag", "docker image inspect"]
)
def test_docker_failures_never_pass(scan_runner, failure):
    result, commands = scan_runner(SCAN_TEST_FAIL=failure)
    assert result.returncode != 0
    assert "tool failure sentinel" in result.stderr
    if failure != "docker info":
        assert commands[-1][:3] == ["docker", "image", "rm"]


@pytest.mark.parametrize("version", ["0.1.0", "0.75.1", ""])
def test_requires_exact_scanner_version(scan_runner, version):
    result, commands = scan_runner(SCAN_TEST_VERSION=version)
    assert result.returncode != 0
    assert f"Trivy {TRIVY_VERSION} is required" in result.stderr
    assert not any(command[:2] == ["docker", "build"] for command in commands)


def test_failed_version_command_cannot_pass(scan_runner):
    result, commands = scan_runner(SCAN_TEST_VERSION_STATUS="23")
    assert result.returncode != 0
    assert not any(command[:2] == ["docker", "build"] for command in commands)


def test_user_trivy_overrides_cannot_suppress_the_scan(scan_runner):
    result, _ = scan_runner(
        TRIVY_SKIP_DB_UPDATE="true",
        TRIVY_EXIT_CODE="0",
        TRIVY_IGNORE_UNFIXED="true",
        TRIVY_CONFIG="/missing/config",
        TRIVY_SERVER="https://example.invalid",
    )
    assert result.returncode == 0, result.stderr


def test_signal_cleans_up_owned_tag(scan_runner):
    result, commands = scan_runner(SCAN_TEST_SIGNAL="1")
    assert result.returncode == 143
    assert commands[-1][:3] == ["docker", "image", "rm"]


def test_explicit_docker_host_is_used(scan_runner):
    result, commands = scan_runner(DOCKER_HOST="unix:///custom/docker.sock")
    assert result.returncode == 0, result.stderr
    assert not any(
        command[:3] == ["docker", "context", "inspect"] for command in commands
    )
    scan = next(command for command in commands if command[:2] == ["trivy", "image"])
    assert scan[scan.index("--docker-host") + 1] == "unix:///custom/docker.sock"


def test_docker_context_takes_precedence_over_host(scan_runner):
    result, commands = scan_runner(
        DOCKER_CONTEXT="desktop-linux", DOCKER_HOST="unix:///other.sock"
    )
    assert result.returncode == 0, result.stderr
    scan = next(command for command in commands if command[:2] == ["trivy", "image"])
    assert scan[scan.index("--docker-host") + 1] == "unix:///test/docker.sock"


def test_cleanup_failure_cannot_pass(scan_runner):
    result, _ = scan_runner(SCAN_TEST_FAIL="docker image rm")
    assert result.returncode != 0
    assert "Could not remove scan tag" in result.stderr
