"""Verify push failures stop execution and disposable image tags are cleaned up."""

import os
import subprocess
from unittest.mock import Mock

import pytest

from scripts import check_push


@pytest.fixture
def push_runner(monkeypatch):
    commands = []

    def run(failure):
        def invoke(*arguments, quiet=False):
            command = " ".join(arguments)
            commands.append(command)
            if arguments[0] != "docker":
                assert os.environ["UV_NO_SYNC"] == "1"
                assert os.environ["LANGSMITH_TRACING"] == "false"
                assert os.environ["LANGCHAIN_TRACING_V2"] == "false"
            return 23 if command.startswith(failure) else 0

        monkeypatch.setattr(check_push, "run", invoke)
        monkeypatch.setattr(os, "environ", os.environ.copy())
        status = check_push.main()
        return status, commands

    return run


def test_missing_docker_fails_before_running_checks(push_runner, capsys):
    result, commands = push_runner("docker info")
    assert result == 1
    assert "requires running Docker" in capsys.readouterr().err
    assert commands == ["docker info"]


@pytest.mark.parametrize(
    "failure",
    [
        "pnpm check",
        "pnpm api:types:verify",
        "pnpm knip",
        "pnpm knip:verify",
        "pnpm secrets:staged",
        "pnpm secrets:verify",
        "pnpm secrets:history",
        "pnpm audit:python",
        "pnpm test:coverage",
    ],
)
def test_quality_security_or_test_failure_blocks_build(push_runner, failure):
    result, commands = push_runner(failure)
    assert result == 23
    assert commands[-1] == failure
    assert not any(command.startswith("docker build") for command in commands)


@pytest.mark.parametrize(
    "failure",
    ["docker build", "uv run --locked --no-sync python scripts/check_image.py"],
)
def test_failed_build_or_startup_removes_only_generated_tag(push_runner, failure):
    result, commands = push_runner(failure)
    assert result == 23
    build = next(command for command in commands if command.startswith("docker build"))
    tag = build.split()[3]
    assert tag.startswith("lootern-pre-push:run-")
    assert commands[-1] == f"docker image rm {tag}"


def test_success_cleans_generated_image(push_runner):
    result, commands = push_runner("does-not-match")
    assert result == 0
    assert "pnpm test:coverage" in commands
    assert "pnpm api:types:verify" in commands
    assert "pnpm knip" in commands
    assert "pnpm knip:verify" in commands
    assert not any("react-doctor" in command for command in commands)
    assert "scripts/check_image.py lootern-pre-push:run-" in commands[-2]
    assert commands[-1].startswith("docker image rm lootern-pre-push:run-")


def test_windows_launcher_is_resolved_before_running(monkeypatch):
    launcher = r"C:\Program Files\pnpm\pnpm.CMD"
    monkeypatch.setattr(check_push.shutil, "which", lambda _: launcher)
    runner = Mock(return_value=subprocess.CompletedProcess([], 23))
    monkeypatch.setattr(check_push.subprocess, "run", runner)
    assert check_push.run("pnpm", "check") == 23
    assert runner.call_args.args[0] == [launcher, "check"]


def test_interrupt_cleans_generated_image(push_runner, monkeypatch):
    calls = []

    def run(*arguments, **kwargs):
        calls.append(arguments)
        if arguments[:2] == ("docker", "build"):
            check_push.interrupted(15, None)
        return 0

    monkeypatch.setattr(check_push, "run", run)
    monkeypatch.setattr(os, "environ", os.environ.copy())
    with pytest.raises(SystemExit) as error:
        check_push.main()
    assert error.value.code == 143
    assert calls[-1][:3] == ("docker", "image", "rm")
    assert calls[-1][3] == calls[-2][3]
