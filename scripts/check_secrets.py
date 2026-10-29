"""Install pinned Gitleaks explicitly, or scan staged changes and Git history."""

import argparse
import hashlib
import io
import os
import platform
import subprocess
import tarfile
import urllib.request
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
VERSION = "8.30.0"
CONFIG = ROOT / ".gitleaks.toml"
LEAK_STATUS = 42
# SHA-256 values from the upstream v8.30.0 release checksums, pinned here.
ARCHIVES = {
    ("Linux", "x86_64"): (
        "linux_x64",
        "79a3ab579b53f71efd634f3aaf7e04a0fa0cf206b7ed434638d1547a2470a66e",
    ),
    ("Linux", "aarch64"): (
        "linux_arm64",
        "b4cbbb6ddf7d1b2a603088cd03a4e3f7ce48ee7fd449b51f7de6ee2906f5fa2f",
    ),
    ("Darwin", "x86_64"): (
        "darwin_x64",
        "ca221d012d247080c2f6f61f4b7a83bffa2453806b0c195c795bbe9a8c775ed5",
    ),
    ("Darwin", "arm64"): (
        "darwin_arm64",
        "b251ab2bcd4cd8ba9e56ff37698c033ebf38582b477d21ebd86586d927cf87e7",
    ),
}


def run(
    *args: str, cwd: Path = ROOT, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    # Fixed Git/scanner commands, with argument lists and no shell.
    # Real scans must inherit the repository and index selected by the Git hook.
    return subprocess.run(  # noqa: S603
        args, cwd=cwd, env=env, text=True, capture_output=True, check=False
    )


def isolated_git_environment() -> dict[str, str]:
    """Select disposable repositories or tool metadata without hook overrides."""
    return {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }


def installation_path() -> Path:
    # Discover metadata from this script's checkout, never a hook's alternate index
    # or repository. Only binary discovery is isolated; real scans inherit GIT_*.
    result = run(
        "git",
        "rev-parse",
        "--path-format=absolute",
        "--git-common-dir",
        env=isolated_git_environment(),
    )
    if result.returncode:
        raise RuntimeError("Cannot locate Git metadata for the Gitleaks installation")
    target = (platform.system(), platform.machine())
    if target not in ARCHIVES:
        raise RuntimeError(f"No pinned Gitleaks archive for {target}")
    archive, _ = ARCHIVES[target]
    return (
        Path(result.stdout.strip())
        / "tools"
        / "gitleaks"
        / VERSION
        / archive
        / "gitleaks"
    )


BINARY = installation_path()


def install() -> None:
    target = (platform.system(), platform.machine())
    if target not in ARCHIVES:
        raise RuntimeError(f"No pinned Gitleaks archive for {target}")
    archive, expected_hash = ARCHIVES[target]
    url = (
        f"https://github.com/gitleaks/gitleaks/releases/download/v{VERSION}/"
        f"gitleaks_{VERSION}_{archive}.tar.gz"
    )
    # Fixed HTTPS release URL, with a pinned checksum checked before extraction.
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310
        data = response.read()
    if hashlib.sha256(data).hexdigest() != expected_hash:
        raise RuntimeError("Gitleaks archive checksum mismatch")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as bundle:
        member = bundle.getmember("gitleaks")
        if not member.isfile():
            raise RuntimeError("Expected a regular Gitleaks binary")
        source = bundle.extractfile(member)
        if source is None:
            raise RuntimeError("Gitleaks archive has no binary")
        with source:
            binary = source.read()
    BINARY.parent.mkdir(parents=True, exist_ok=True)
    # Publish only a validated executable. Concurrent scans see a complete binary,
    # and a failed install leaves any previous installation intact.
    with TemporaryDirectory(prefix=".gitleaks-", dir=BINARY.parent) as temp:
        candidate = Path(temp) / "gitleaks"
        candidate.write_bytes(binary)
        candidate.chmod(0o755)
        require_version(candidate)
        candidate.replace(BINARY)
    print(f"Installed Gitleaks {VERSION} at {BINARY}")


def require_version(binary: Path | None = None) -> None:
    binary = BINARY if binary is None else binary
    message = f"Expected Gitleaks {VERSION} at {BINARY}; run pnpm secrets:install"
    if not binary.is_file():
        raise RuntimeError(message)
    try:
        result = run(str(binary), "version")
    except OSError as error:
        raise RuntimeError(message) from error
    if result.returncode or result.stdout.strip() != VERSION:
        raise RuntimeError(message)


def scan(
    repo: Path, *, staged: bool, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    arguments = [
        str(BINARY),
        "git",
        "--redact=100",
        "--no-banner",
        "--no-color",
        "--verbose",
        f"--exit-code={LEAK_STATUS}",
        f"--config={CONFIG}",
    ]
    if staged:
        arguments.extend(["--pre-commit", "--staged"])
    else:
        shallow = run("git", "rev-parse", "--is-shallow-repository", cwd=repo, env=env)
        if shallow.returncode or shallow.stdout.strip() != "false":
            raise RuntimeError(
                "History scan requires a full Git checkout, fetch depth 0"
            )
        arguments.append("--log-opts=--all")
    return run(*arguments, ".", cwd=repo, env=env)


def verify() -> None:
    """Check staged detection, redaction, and a secret deleted from current files."""
    # Only disposable repositories must ignore the parent hook's Git settings.
    environment = isolated_git_environment()
    with TemporaryDirectory(prefix="lootern-secrets-") as temp:
        repo = Path(temp)
        run_git = partial(run, "git", cwd=repo, env=environment)
        scan_fixture = partial(scan, repo, env=environment)
        git_commands = [
            ("init", "--quiet"),
            ("config", "user.email", "security-test@example.invalid"),
            ("config", "user.name", "Security test"),
            ("config", "core.hooksPath", "/dev/null"),
            ("config", "commit.gpgsign", "false"),
        ]
        for command in git_commands:
            run_git(*command).check_returncode()
        fixture = repo / "probe.txt"
        fixture.write_text("An ordinary fixture.\n")
        run_git("add", "probe.txt").check_returncode()
        if scan_fixture(staged=True).returncode:
            raise RuntimeError("Gitleaks rejected a clean staged fixture")
        run_git("commit", "--quiet", "-m", "clean fixture").check_returncode()
        if scan_fixture(staged=False).returncode:
            raise RuntimeError("Gitleaks rejected a clean history fixture")
        # Assemble a disposable synthetic token without tracking a secret literal.
        token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
        fixture.write_text(f"github_token = {token}\n")
        if scan_fixture(staged=True).returncode:
            raise RuntimeError("Staged scan included an unstaged change")
        run_git("add", "probe.txt").check_returncode()
        fixture.write_text("An unstaged cleanup must not hide the staged token.\n")
        require_detection(scan_fixture(staged=True), token)
        run_git("commit", "--quiet", "-m", "synthetic fixture").check_returncode()
        fixture.write_text("The synthetic token has been removed.\n")
        run_git("commit", "--quiet", "-am", "remove fixture").check_returncode()
        if scan_fixture(staged=True).returncode:
            raise RuntimeError("Gitleaks rejected empty staged changes")
        require_detection(scan_fixture(staged=False), token)
    print(
        "Gitleaks detected staged and historical synthetic secrets with redacted output."
    )


def require_detection(result: subprocess.CompletedProcess[str], token: str) -> None:
    output = result.stdout + result.stderr
    if (
        result.returncode != LEAK_STATUS
        or "github-pat" not in output
        or "REDACTED" not in output
        or token in output
    ):
        # Do not echo unexpected scanner output, since redaction may have failed.
        raise RuntimeError("Gitleaks detection or redaction verification failed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["install", "staged", "history", "verify"])
    command = parser.parse_args().command
    if command == "install":
        install()
        return 0
    require_version()
    if command == "verify":
        verify()
        return 0
    result = scan(ROOT, staged=command == "staged")
    print(result.stdout, end="")
    print(result.stderr, end="")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
