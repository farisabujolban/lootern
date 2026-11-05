"""Exercise Dockerfile policy, prerequisite failures, and the real lint engines."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import check_dockerfile

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def dockerfile_runner(tmp_path):
    project = tmp_path / "project"
    (project / "scripts").mkdir(parents=True)
    shutil.copy2(ROOT / "scripts/check_dockerfile.py", project / "scripts")
    shutil.copy2(ROOT / ".hadolint.yaml", project)
    (project / "Dockerfile").write_text("FROM scratch\n")
    log = tmp_path / "commands.jsonl"
    tools = tmp_path / "bin"
    tools.mkdir()
    program = (
        f"#!{sys.executable}\n"
        + """
import json
import os
import sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
command = " ".join([name, *args])
with Path(os.environ["DOCKERFILE_TEST_LOG"]).open("a") as stream:
    stream.write(json.dumps({"command": command, "args": args,
        "cwd": str(Path.cwd()), "executable": sys.argv[0]}) + "\\n")
assert not any(key.startswith("HADOLINT_") for key in os.environ)
if command.startswith(os.environ.get("DOCKERFILE_TEST_FAIL", "does-not-match")):
    print("tool failure sentinel", file=sys.stderr)
    sys.exit(23)
if command == "hadolint --version":
    print(os.environ.get("DOCKERFILE_TEST_HADOLINT", "Haskell Dockerfile Linter 2.14.0"))
elif command == "docker buildx version":
    print(os.environ.get("DOCKERFILE_TEST_BUILDX", "github.com/docker/buildx v0.38.1 abc"))
elif name == "hadolint":
    assert Path(args[args.index("--config") + 1]).is_file()
    if os.environ.get("DOCKERFILE_TEST_WARNING") == "1":
        print("Dockerfile:2 DL3002 warning: Last USER should not be root")
        sys.exit(1)
elif command == "docker build --check .":
    if os.environ.get("DOCKERFILE_TEST_VIOLATION") == "1":
        print("StageNameCasing: Dockerfile:2 stage name should be lowercase")
        sys.exit(1)
"""
    )
    for name in ("hadolint", "docker"):
        tool = tools / name
        tool.write_text(program)
        tool.chmod(0o700)

    def run(*, missing=None, local=False, **environment):
        if local:
            local_directory = project / ".tools/hadolint"
            local_directory.mkdir(parents=True)
            shutil.copy2(tools / "hadolint", local_directory)
        if missing:
            (tools / missing).unlink()
        result = subprocess.run(  # noqa: S603
            [sys.executable, str(project / "scripts/check_dockerfile.py")],
            cwd=tmp_path,
            env={
                **os.environ,
                "PATH": str(tools),
                "DOCKERFILE_TEST_LOG": str(log),
                **environment,
            },
            capture_output=True,
            text=True,
            check=False,
        )
        records = (
            [json.loads(line) for line in log.read_text().splitlines()]
            if log.exists()
            else []
        )
        return result, records

    return run


def test_checks_root_with_explicit_repository_policy(dockerfile_runner):
    result, records = dockerfile_runner()
    assert result.returncode == 0, result.stderr
    lint = next(record for record in records if "--config" in record["args"])
    project = Path(lint["cwd"])
    assert lint["args"] == [
        "--config",
        str(project / ".hadolint.yaml"),
        "--failure-threshold",
        "warning",
        "--format",
        "tty",
        "Dockerfile",
    ]
    assert all(record["cwd"] == str(project) for record in records)
    assert records[-1]["command"] == "docker build --check ."
    assert not any("--tag" in record["args"] for record in records)


def test_local_pinned_binary_takes_precedence_over_path(dockerfile_runner):
    result, records = dockerfile_runner(local=True, missing="hadolint")
    assert result.returncode == 0, result.stderr
    assert "/.tools/hadolint/hadolint" in records[0]["executable"]


@pytest.mark.parametrize("tool", ["hadolint", "docker"])
def test_missing_prerequisite_cannot_pass(dockerfile_runner, tool):
    result, records = dockerfile_runner(missing=tool)
    assert result.returncode == 1
    assert "Not a clean result" in result.stderr
    assert not any(record["command"] == "docker build --check ." for record in records)


@pytest.mark.parametrize("version", ["", "2.14.0", "Haskell Dockerfile Linter 2.14.1"])
def test_hadolint_requires_exact_release(dockerfile_runner, version):
    result, records = dockerfile_runner(DOCKERFILE_TEST_HADOLINT=version)
    assert result.returncode == 1
    assert "Hadolint 2.14.0 is required" in result.stderr
    assert len(records) == 1


@pytest.mark.parametrize("version", ["", "v0.14.1", "v0.15.0-rc1", "unrecognized"])
def test_unsupported_buildx_fails_before_checks(dockerfile_runner, version):
    result, records = dockerfile_runner(DOCKERFILE_TEST_BUILDX=version)
    assert result.returncode == 1
    assert "Buildx 0.15.0 or later" in result.stderr
    assert records[-1]["command"] == "docker buildx version"


@pytest.mark.parametrize(
    "version", ["v0.15.0", "v0.15.0-desktop.1 abc", "v0.38.1", "v1.0.0+vendor abc"]
)
def test_supported_buildx_versions(dockerfile_runner, version):
    result, _ = dockerfile_runner(DOCKERFILE_TEST_BUILDX=version)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "hadolint --version",
        "docker buildx version",
        "docker info",
        "hadolint --config",
        "docker build --check .",
    ],
)
def test_execution_errors_stop_checks_with_diagnostics(dockerfile_runner, command):
    result, records = dockerfile_runner(DOCKERFILE_TEST_FAIL=command)
    assert result.returncode == 1
    assert "tool failure sentinel" in result.stderr
    assert "Not a clean result" in result.stderr
    assert records[-1]["command"].startswith(command)


@pytest.mark.parametrize(
    "setting,rule",
    [
        ("DOCKERFILE_TEST_WARNING", "DL3002"),
        ("DOCKERFILE_TEST_VIOLATION", "StageNameCasing"),
    ],
)
def test_rule_violations_fail_with_original_locations(dockerfile_runner, setting, rule):
    result, records = dockerfile_runner(**{setting: "1"})
    assert result.returncode == 1
    assert rule in result.stdout
    assert "Dockerfile:2" in result.stdout
    if rule == "DL3002":
        assert not any(
            record["command"] == "docker build --check ." for record in records
        )


def test_personal_hadolint_overrides_cannot_weaken_policy(dockerfile_runner):
    result, _ = dockerfile_runner(
        DOCKERFILE_TEST_WARNING="1",
        HADOLINT_NOFAIL="1",
        HADOLINT_IGNORE="DL3002",
        HADOLINT_FAILURE_THRESHOLD="none",
        HADOLINT_OVERRIDE_STYLE="DL3002",
        HADOLINT_CONFIG="/missing/personal.yaml",
    )
    assert result.returncode == 1
    assert "DL3002" in result.stdout
    assert "AssertionError" not in result.stderr


@pytest.mark.integration
@pytest.mark.parametrize(
    "instructions,status,rule",
    [
        ("FROM scratch\nRUN false\n", 0, None),
        ("FROM scratch\nRUN echo one\nRUN false\n", 0, "DL3059"),
        ("FROM scratch\nUSER root\n", 1, "DL3002"),
        ("FROM scratch AS UPPERCASE\nRUN false\n", 1, "StageNameCasing"),
    ],
)
def test_real_engines(tmp_path, monkeypatch, capfd, instructions, status, rule):
    # These fixtures create no images. RUN false proves checks execute no steps.
    # Resolve the actual pinned binary before selecting the disposable context.
    binary = check_dockerfile.hadolint()
    shutil.copy2(ROOT / ".hadolint.yaml", tmp_path)
    (tmp_path / "Dockerfile").write_text(
        "# syntax=docker/dockerfile:1\n" + instructions
    )
    monkeypatch.setattr(check_dockerfile, "ROOT", tmp_path)
    # Real-engine proof that personal overrides cannot hide the warning fixture.
    monkeypatch.setenv("HADOLINT_NOFAIL", "1")
    monkeypatch.setenv("HADOLINT_IGNORE", "DL3002")
    monkeypatch.setenv(
        "PATH", os.pathsep.join([str(Path(binary).parent), os.environ["PATH"]])
    )
    assert check_dockerfile.main() == status
    captured = capfd.readouterr()
    if rule:
        assert rule in captured.out + captured.err
