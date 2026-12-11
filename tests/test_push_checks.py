"""Verify push failures stop execution and disposable image tags are cleaned up."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_push.sh"


@pytest.fixture
def push_runner(tmp_path):
    log = tmp_path / "commands"
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("docker", "node", "pnpm", "uv"):
        tool = tools / name
        tool.write_text(
            '#!/bin/sh\ncommand="${0##*/} $*"\n'
            'printf "%s\\n" "$command" >> "$PUSH_TEST_LOG"\n'
            'case "$command" in\n'
            '  pnpm*|uv*) test "$UV_NO_SYNC" = 1 || exit 90\n'
            '    test "$LANGSMITH_TRACING" = false || exit 91\n'
            '    test "$LANGCHAIN_TRACING_V2" = false || exit 92;;\n'
            "esac\n"
            'case "$command" in\n'
            '  "$PUSH_TEST_FAIL"*) exit 23;;\n'
            "esac\n"
            "exit 0\n"
        )
        tool.chmod(0o700)

    def run(failure, *, scan_image="0", scan_code="0", scan_zap="0"):
        # Fixed local script; PATH substitutes only its developer tools for this test.
        result = subprocess.run(  # noqa: S603
            ["/bin/sh", str(SCRIPT)],
            cwd=SCRIPT.parents[1],
            env={
                **os.environ,
                "PATH": str(tools),
                "PUSH_TEST_LOG": str(log),
                "PUSH_TEST_FAIL": failure,
                "SCAN_IMAGE": scan_image,
                "SCAN_CODE": scan_code,
                "SCAN_ZAP": scan_zap,
            },
            capture_output=True,
            text=True,
            check=False,
        )
        return result, log.read_text().splitlines()

    return run


def test_missing_docker_fails_before_running_checks(push_runner):
    result, commands = push_runner("docker info")
    assert result.returncode == 1
    assert "requires running Docker" in result.stderr
    assert commands == ["docker info"]


@pytest.mark.parametrize(
    "failure",
    [
        "pnpm check",
        "node --test scripts/dev-env.test.mjs",
        "pnpm api:types:verify",
        "pnpm knip",
        "pnpm knip:verify",
        "pnpm secrets:staged",
        "pnpm secrets:verify",
        "pnpm secrets:history",
        "pnpm audit:python",
        "pnpm audit:javascript",
        "pnpm test:coverage",
        "pnpm docker:check",
    ],
)
def test_quality_security_or_test_failure_blocks_build(push_runner, failure):
    result, commands = push_runner(failure)
    assert result.returncode == 23
    assert commands[-1] == failure
    assert not any(command.startswith("docker build") for command in commands)


@pytest.mark.parametrize(
    "failure",
    ["docker build", "uv run --locked --no-sync python scripts/check_image.py"],
)
def test_failed_build_or_startup_removes_only_generated_tag(push_runner, failure):
    result, commands = push_runner(failure)
    assert result.returncode == 23
    build = next(command for command in commands if command.startswith("docker build"))
    tag = build.split()[3]
    assert tag.startswith("lootern-pre-push:run-")
    assert commands[-1] == f"docker image rm {tag}"


def test_success_cleans_generated_image(push_runner):
    result, commands = push_runner("does-not-match")
    assert result.returncode == 0, result.stderr
    assert "pnpm audit:javascript" in commands
    assert "pnpm test:coverage" in commands
    assert "pnpm api:types:verify" in commands
    assert "pnpm knip" in commands
    assert "pnpm knip:verify" in commands
    assert commands.index("pnpm test:performance --built") < commands.index(
        "pnpm docker:check"
    )
    build = next(command for command in commands if command.startswith("docker build"))
    assert commands.index("pnpm docker:check") < commands.index(build)
    assert not any("react-doctor" in command for command in commands)
    assert "scripts/check_image.py lootern-pre-push:run-" in commands[-2]
    assert commands[-1].startswith("docker image rm lootern-pre-push:run-")


def test_default_push_does_not_invoke_trivy(push_runner):
    result, commands = push_runner("does-not-match")
    assert result.returncode == 0
    assert not any(
        "scan_image.py" in command or "trivy" in command for command in commands
    )


def test_opt_in_scans_the_existing_push_image_once(push_runner):
    result, commands = push_runner("does-not-match", scan_image="1")
    assert result.returncode == 0, result.stderr
    builds = [command for command in commands if command.startswith("docker build")]
    assert len(builds) == 1
    tag = builds[0].split()[3]
    assert commands[-3].endswith(f"scripts/check_image.py {tag}")
    assert (
        commands[-2]
        == f"uv run --locked --no-sync python scripts/scan_image.py --image {tag}"
    )
    assert commands[-1] == f"docker image rm {tag}"


def test_opt_in_scan_failure_blocks_push_and_cleans_image(push_runner):
    result, commands = push_runner(
        "uv run --locked --no-sync python scripts/scan_image.py", scan_image="1"
    )
    assert result.returncode == 23
    assert "scan_image.py --image lootern-pre-push:" in commands[-2]
    assert commands[-1].startswith("docker image rm lootern-pre-push:run-")


@pytest.mark.parametrize("code,image", [("0", "0"), ("1", "0"), ("0", "1"), ("1", "1")])
def test_source_and_image_scans_are_independent(push_runner, code, image):
    # The fake PATH has no Semgrep executable, including for the ordinary push.
    result, commands = push_runner("does-not-match", scan_code=code, scan_image=image)
    assert result.returncode == 0, result.stderr
    assert ("pnpm security:scan" in commands) == (code == "1")
    assert any("scan_image.py" in command for command in commands) == (image == "1")
    if code == "1":
        assert commands.index("pnpm audit:javascript") < commands.index(
            "pnpm security:scan"
        )
        assert commands.index("pnpm security:scan") < commands.index(
            "pnpm test:coverage"
        )


def test_source_failure_stops_before_tests_and_image_build(push_runner):
    result, commands = push_runner("pnpm security:scan", scan_code="1", scan_image="1")
    assert result.returncode == 23
    assert commands[-1] == "pnpm security:scan"
    assert "pnpm test:coverage" not in commands
    assert not any(command.startswith("docker build") for command in commands)


@pytest.mark.parametrize(
    "code,image,zap",
    [
        (code, image, zap)
        for code in ("0", "1")
        for image in ("0", "1")
        for zap in ("0", "1")
    ],
)
def test_all_optional_scans_are_independent(push_runner, code, image, zap):
    result, commands = push_runner(
        "does-not-match", scan_code=code, scan_image=image, scan_zap=zap
    )
    assert result.returncode == 0, result.stderr
    assert ("pnpm security:scan" in commands) == (code == "1")
    assert any("scan_image.py" in command for command in commands) == (image == "1")
    scans = [command for command in commands if "scan_zap.py" in command]
    assert len(scans) == int(zap)
    builds = [command for command in commands if command.startswith("docker build")]
    assert len(builds) == 1
    if zap == "1":
        tag = builds[0].split()[3]
        assert scans == [
            f"uv run --locked --no-sync python scripts/scan_zap.py --image {tag}"
        ]
        startup = next(command for command in commands if "check_image.py" in command)
        assert commands.index(startup) < commands.index(scans[0])
    assert commands[-1].startswith("docker image rm lootern-pre-push:run-")


def test_zap_failure_blocks_push_and_cleans_image(push_runner):
    result, commands = push_runner(
        "uv run --locked --no-sync python scripts/scan_zap.py",
        scan_zap="1",
        scan_image="1",
    )
    assert result.returncode == 23
    assert "scan_zap.py" in commands[-2]
    assert not any("scan_image.py" in command for command in commands)
    assert commands[-1].startswith("docker image rm lootern-pre-push:run-")


@pytest.mark.parametrize("value", ["", "true", "yes", "2"])
def test_zap_requires_literal_opt_in(push_runner, value):
    result, commands = push_runner("does-not-match", scan_zap=value)
    assert result.returncode == 0
    assert not any("zap" in command for command in commands)
