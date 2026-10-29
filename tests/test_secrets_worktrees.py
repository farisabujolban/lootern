"""Exercise scanner discovery and Git boundaries in disposable worktrees."""

import json
import os
import platform
import shutil
import sys
from pathlib import Path

import pytest

from scripts import check_secrets


@pytest.fixture
def git_environment(tmp_path):
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "GIT_CONFIG_NOSYSTEM": "1",
    }


def git(repo, environment, *arguments):
    result = check_secrets.run("git", *arguments, cwd=repo, env=environment)
    result.check_returncode()
    return result.stdout.strip()


@pytest.fixture
def repositories(tmp_path, git_environment):
    primary = tmp_path / "primary checkout"
    primary.mkdir()
    git(primary, git_environment, "init", "--quiet")
    for key, value in (
        ("user.email", "security-test@example.invalid"),
        ("user.name", "Security test"),
        ("core.hooksPath", "/dev/null"),
        ("commit.gpgsign", "false"),
    ):
        git(primary, git_environment, "config", key, value)
    (primary / "scripts").mkdir()
    shutil.copy2(
        check_secrets.ROOT / "scripts" / "check_secrets.py",
        primary / "scripts" / "check_secrets.py",
    )
    shutil.copy2(check_secrets.CONFIG, primary / ".gitleaks.toml")
    (primary / ".gitignore").write_text(".tools/\n")
    (primary / "probe.txt").write_text("Clean fixture.\n")
    git(primary, git_environment, "add", ".")
    git(primary, git_environment, "commit", "--quiet", "-m", "clean fixture")
    linked = tmp_path / "linked checkout"
    git(
        primary,
        git_environment,
        "worktree",
        "add",
        "--quiet",
        "-b",
        "linked",
        str(linked),
    )
    return primary, linked


def shared_binary(repo, environment):
    common = Path(
        git(
            repo, environment, "rev-parse", "--path-format=absolute", "--git-common-dir"
        )
    )
    archive = check_secrets.ARCHIVES[(platform.system(), platform.machine())][0]
    return common / "tools" / "gitleaks" / check_secrets.VERSION / archive / "gitleaks"


def scanner_probe(binary, *, version=check_secrets.VERSION):
    """Record real Git index selection without needing a scanner download in CI."""
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text(
        f"#!{sys.executable}\n"
        "import json, pathlib, subprocess, sys\n"
        "if sys.argv[1:] == ['version']:\n"
        f"    print({version!r})\n"
        "else:\n"
        "    names = subprocess.check_output(['git', 'diff', '--cached', '--name-only'], text=True)\n"
        "    print(json.dumps({'binary': str(pathlib.Path(__file__).resolve()), "
        "'cwd': str(pathlib.Path.cwd()), 'arguments': sys.argv[1:], 'staged': names.splitlines()}))\n"
    )
    binary.chmod(0o755)


def invoke(repo, environment, command="staged"):
    return check_secrets.run(
        sys.executable,
        str(repo / "scripts" / "check_secrets.py"),
        command,
        cwd=repo,
        env=environment,
    )


@pytest.mark.parametrize("checkout", [0, 1])
def test_shared_scanner_is_used_by_primary_and_fresh_worktree(
    repositories, git_environment, checkout
):
    primary, linked = repositories
    expected = shared_binary(primary, git_environment)
    scanner_probe(expected)
    repo = (primary, linked)[checkout]
    assert not (repo / ".tools").exists()

    result = invoke(repo, git_environment)

    assert result.returncode == 0, result.stderr
    observed = json.loads(result.stdout)
    assert observed["binary"] == str(expected.resolve())
    assert observed["cwd"] == str(repo.resolve())
    assert f"--config={repo / '.gitleaks.toml'}" in observed["arguments"]
    assert "--redact=100" in observed["arguments"]


def test_standalone_clone_has_its_own_shared_installation(
    repositories, git_environment, tmp_path
):
    primary, _ = repositories
    scanner_probe(shared_binary(primary, git_environment))
    clone = tmp_path / "standalone"
    git(
        primary,
        git_environment,
        "clone",
        "--quiet",
        "--no-local",
        str(primary),
        str(clone),
    )
    expected = shared_binary(clone, git_environment)
    scanner_probe(expected)
    result = invoke(clone, git_environment)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["binary"] == str(expected.resolve())
    assert expected != shared_binary(primary, git_environment)


@pytest.mark.parametrize("checkout", [0, 1])
def test_shared_installation_wins_over_checkout_local_copy(
    repositories, git_environment, checkout
):
    repo = repositories[checkout]
    expected = shared_binary(repo, git_environment)
    scanner_probe(expected)
    scanner_probe(repo / ".tools" / "gitleaks", version="0.0.0")
    result = invoke(repo, git_environment)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["binary"] == str(expected.resolve())


def test_missing_shared_installation_requires_explicit_migration(
    repositories, git_environment
):
    primary, linked = repositories
    scanner_probe(primary / ".tools" / "gitleaks")
    scanner_probe(linked / ".tools" / "gitleaks")
    environment = {
        **git_environment,
        "PATH": f"{primary / '.tools'}:{git_environment['PATH']}",
    }
    expected = shared_binary(linked, git_environment)
    result = invoke(linked, environment)
    assert result.returncode != 0
    assert str(expected) in result.stderr
    assert "pnpm secrets:install" in result.stderr
    assert not expected.exists()


@pytest.mark.parametrize(
    "version,executable", [("0.0.0", True), (check_secrets.VERSION, False)]
)
def test_incompatible_shared_installation_has_actionable_error(
    repositories, git_environment, version, executable
):
    primary, linked = repositories
    expected = shared_binary(primary, git_environment)
    scanner_probe(expected, version=version)
    if not executable:
        expected.chmod(0o644)
    scanner_probe(linked / ".tools" / "gitleaks")
    result = invoke(linked, git_environment)
    assert result.returncode != 0
    assert str(expected) in result.stderr
    assert f"Expected Gitleaks {check_secrets.VERSION}" in result.stderr
    assert "pnpm secrets:install" in result.stderr


def test_worktree_index_override_and_configuration_remain_local(
    repositories, git_environment, tmp_path
):
    primary, linked = repositories
    scanner_probe(shared_binary(primary, git_environment))
    (primary / "sibling.txt").write_text("Sibling's staged change.\n")
    git(primary, git_environment, "add", "sibling.txt")
    alternate = {**git_environment, "GIT_INDEX_FILE": str(tmp_path / "alternate-index")}
    git(linked, alternate, "read-tree", "HEAD")
    (linked / "hook-only.txt").write_text("Only in the hook index.\n")
    git(linked, alternate, "add", "hook-only.txt")
    (linked / ".gitleaks.toml").write_text('title = "Linked configuration"\n')

    result = invoke(linked, alternate)
    assert result.returncode == 0, result.stderr
    observed = json.loads(result.stdout)
    assert observed["staged"] == ["hook-only.txt"]
    assert f"--config={linked / '.gitleaks.toml'}" in observed["arguments"]
    clean = invoke(linked, git_environment)
    assert clean.returncode == 0, clean.stderr
    assert json.loads(clean.stdout)["staged"] == []
    assert (
        git(primary, git_environment, "diff", "--cached", "--name-only")
        == "sibling.txt"
    )


@pytest.fixture
def real_scanner(repositories, git_environment):
    # Integration checks require explicit setup, just like secrets:verify.
    check_secrets.require_version()
    target = shared_binary(repositories[0], git_environment)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(check_secrets.BINARY, target)
    return repositories


@pytest.mark.integration
def test_real_worktree_secret_detection_and_sibling_isolation(
    git_environment, real_scanner
):
    primary, linked = real_scanner
    token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    (linked / "probe.txt").write_text(f"github_token = {token}\n")
    git(linked, git_environment, "add", "probe.txt")
    (linked / "probe.txt").write_text("Unstaged cleanup.\n")
    check_secrets.require_detection(invoke(linked, git_environment), token)
    assert invoke(primary, git_environment).returncode == 0

    git(linked, git_environment, "reset", "--quiet", "HEAD", "--", "probe.txt")
    (primary / "probe.txt").write_text(f"github_token = {token}\n")
    git(primary, git_environment, "add", "probe.txt")
    check_secrets.require_detection(invoke(primary, git_environment), token)
    assert invoke(linked, git_environment).returncode == 0


@pytest.mark.integration
def test_real_scanner_respects_hook_index_override(
    git_environment, real_scanner, tmp_path
):
    primary, linked = real_scanner
    alternate = {**git_environment, "GIT_INDEX_FILE": str(tmp_path / "hook-index")}
    git(linked, alternate, "read-tree", "HEAD")
    token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    (linked / "probe.txt").write_text(f"github_token = {token}\n")
    git(linked, alternate, "add", "probe.txt")
    (linked / "probe.txt").write_text("Unstaged cleanup.\n")
    check_secrets.require_detection(invoke(linked, alternate), token)
    assert invoke(linked, git_environment).returncode == 0
    assert invoke(primary, git_environment).returncode == 0


@pytest.mark.integration
def test_real_verification_isolates_callers_git_environment(
    git_environment, real_scanner
):
    primary, linked = real_scanner
    git_dir = Path(git(linked, git_environment, "rev-parse", "--absolute-git-dir"))
    common = primary / ".git"
    paths = [git_dir / "index", git_dir / "HEAD", common / "config"]
    before = [path.read_bytes() for path in paths]
    environment = {
        **git_environment,
        "GIT_DIR": str(git_dir),
        "GIT_COMMON_DIR": str(common),
        "GIT_WORK_TREE": str(linked),
        "GIT_INDEX_FILE": str(git_dir / "index"),
    }
    result = invoke(linked, environment, "verify")
    assert result.returncode == 0, result.stderr
    assert "staged and historical synthetic secrets" in result.stdout
    assert [path.read_bytes() for path in paths] == before
    assert git(linked, git_environment, "status", "--porcelain") == ""
