"""Run the optional pinned ZAP baseline against an isolated built application."""

import argparse
import json
import re
import signal
import subprocess
import sys
from pathlib import Path
from typing import TextIO
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
ZAP_VERSION = "2.17.0"
ZAP_IMAGE = (
    "ghcr.io/zaproxy/zaproxy:2.17.0@sha256:"
    "5ccfff9a411743ab2615136a2edd7416bec9ce41572fa94e935df38c14adb2b6"
)
TARGET = "http://app:8000"
SCAN_TIMEOUT = 720
PASSIVE_COMPLETE = "LOOTERN_ZAP_PASSIVE_SCAN_COMPLETE"
# ZAP's baseline can return zero after its passive wait times out. Check the
# queue before it reads alerts, so incomplete responses cannot look clean.
PASSIVE_HOOK = f"""
def zap_get_alerts(zap, *_args):
    remaining = int(zap.pscan.records_to_scan)
    if remaining != 0:
        raise RuntimeError(
            f'Passive scan did not finish before timeout: {{remaining}} records remaining.'
        )
    print({PASSIVE_COMPLETE!r}, flush=True)
"""
READY = """
import json, time
from urllib.request import urlopen
from urllib.error import URLError
deadline = time.monotonic() + 60
while time.monotonic() < deadline:
    try:
        with urlopen('http://127.0.0.1:8000/health', timeout=2) as response:
            if response.status == 200 and json.load(response) == {'status': 'ready'}:
                break
    except (URLError, TimeoutError, ConnectionError):
        pass
    time.sleep(0.5)
else:
    raise SystemExit('Application readiness timed out.')
"""
# Create the report directory as the image's unprivileged user, without a host mount.
LAUNCH = (
    "import os, sys; from pathlib import Path; "
    "Path('/zap/wrk').mkdir(exist_ok=True); "
    f"Path('/zap/wrk/passive-hook.py').write_text({PASSIVE_HOOK!r}); "
    "os.execvp(sys.argv[1], sys.argv[1:])"
)


def docker(
    *args: str,
    timeout: int = 90,
    check: bool = True,
    output: TextIO | None = None,
) -> subprocess.CompletedProcess[str]:
    # Fixed Docker executable, argument lists, and owned names. No shell is used.
    return subprocess.run(  # noqa: S603
        ["docker", *args],  # noqa: S607
        cwd=ROOT,
        timeout=timeout,
        check=check,
        text=True,
        stdout=output if output else subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def image_identity(image: str) -> str:
    identity = docker("image", "inspect", "--format", "{{.Id}}", image).stdout.strip()
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", identity):
        raise RuntimeError("Docker returned an invalid image ID.")
    return identity


def validate_scan_log(output: Path) -> None:
    log = (output / "scanner.log").read_text()
    if not re.search(r"Total of [1-9][0-9]* URLs", log):
        raise RuntimeError("Scanner did not establish nonempty URL coverage.")
    if PASSIVE_COMPLETE not in log.splitlines():
        raise RuntimeError("Passive scan completion was not established.")


def validate_report(output: Path, status: int) -> None:
    report = json.loads((output / "report.json").read_text())
    if not isinstance(report, dict) or report.get("@version") != ZAP_VERSION:
        raise RuntimeError("Missing or unexpected ZAP report version.")
    sites = report.get("site")
    if not isinstance(sites, list) or len(sites) != 1:
        raise RuntimeError("Report must contain the owned target site.")
    site = sites[0]
    if not isinstance(site, dict) or site.get("@name") != TARGET:
        raise RuntimeError("Report target differs from the owned app.")
    alerts = site.get("alerts")
    if not isinstance(alerts, list):
        raise RuntimeError("Missing alert inventory.")
    for alert in alerts:
        if not isinstance(alert, dict) or alert.get("riskcode") not in (
            "0",
            "1",
            "2",
            "3",
        ):
            raise RuntimeError("Malformed alert inventory.")
    if not (output / "report.html").stat().st_size:
        raise RuntimeError("Empty HTML report.")
    validate_scan_log(output)
    # The packaged baseline excludes some informational markers from warnings.
    # Retain those in reports; a risk-bearing alert still cannot pass with status 0.
    if status != 0 or any(alert["riskcode"] != "0" for alert in alerts):
        raise RuntimeError(
            f"ZAP baseline returned {status} with {len(alerts)} alert types. "
            "Review scanner.log and report.html."
        )


def collect(scanner: str, output: Path) -> None:
    # Copy only generated reports from the stopped container's writable layer.
    for filename in ("report.json", "report.html"):
        docker("cp", f"{scanner}:/zap/wrk/{filename}", str(output / filename))


def cleanup(resources: list[tuple[str, ...]], app: str, output: Path) -> None:
    try:
        with (output / "app.log").open("w") as log:
            docker("logs", app, check=False, output=log)
    except (OSError, subprocess.SubprocessError):
        # A log-copy error must not prevent resource removal.
        pass
    failures = []
    for command in reversed(resources):
        try:
            result = docker(*command, check=False)
            # A failed create may not have created anything to remove.
            missing = any(
                text in result.stdout.lower()
                for text in (
                    "no such container",
                    "network " + command[-1] + " not found",
                )
            )
            if result.returncode and not missing:
                failures.append(command[-1])
        except (OSError, subprocess.SubprocessError):
            failures.append(command[-1])
    if failures:
        raise RuntimeError(f"Could not remove owned resources: {', '.join(failures)}")


def scan(image: str, output: Path) -> None:
    identity = image_identity(image)
    scanner_identity = image_identity(ZAP_IMAGE)
    token = uuid4().hex
    network, app, scanner = (
        f"lootern-zap-{part}-{token}" for part in ("net", "app", "scan")
    )
    resources: list[tuple[str, ...]] = []
    output.mkdir(parents=True, exist_ok=False)
    (output / "run.json").write_text(
        json.dumps(
            {
                "applicationImage": identity,
                "scannerImage": ZAP_IMAGE,
                "scannerImageId": scanner_identity,
                "target": TARGET,
            },
            indent=2,
        )
        + "\n"
    )
    print(f"ZAP reports: {output}", flush=True)
    try:
        resources.append(("network", "rm", network))
        docker("network", "create", "--internal", network)
        resources.append(("rm", "-f", "-v", app))
        docker(
            "run",
            "--detach",
            "--pull=never",
            "--name",
            app,
            "--network",
            network,
            "--network-alias",
            "app",
            "--env",
            "LOOTERN_READER_PASSWORD=zap-fake-reader",
            "--env",
            "GOOGLE_API_KEY=zap-no-provider-calls",
            "--env",
            "POSTGRES_PORT=5432",
            "--env",
            "LANGSMITH_TRACING=false",
            "--env",
            "LANGCHAIN_TRACING_V2=false",
            identity,
        )
        docker("exec", app, "python", "-c", READY, timeout=70)
        resources.append(("rm", "-f", "-v", scanner))
        docker(
            "create",
            "--pull=never",
            "--name",
            scanner,
            "--network",
            network,
            "--entrypoint",
            "python",
            scanner_identity,
            "-c",
            LAUNCH,
            "zap-baseline.py",
            "--autooff",
            "--hook",
            "/zap/wrk/passive-hook.py",
            "-t",
            TARGET,
            "-m",
            "1",
            "-T",
            "5",
            "-r",
            "report.html",
            "-J",
            "report.json",
            "-z",
            "-silent -config spider.processform=false -config spider.postform=false",
        )
        with (output / "scanner.log").open("w") as log:
            docker(
                "start",
                "--attach",
                scanner,
                timeout=SCAN_TIMEOUT,
                check=False,
                output=log,
            )
        state = json.loads(
            docker("inspect", "--format", "{{json .State}}", scanner).stdout
        )
        if (
            not isinstance(state, dict)
            or state.get("Running") is not False
            or state.get("OOMKilled") is not False
            or state.get("Error") != ""
        ):
            raise RuntimeError("Scanner did not finish normally.")
        status = state.get("ExitCode")
        if type(status) is not int or status not in (0, 1, 2):
            raise RuntimeError(
                f"ZAP execution error, status {status}. See scanner.log."
            )
        collect(scanner, output)
        validate_report(output, status)
    finally:
        cleanup(resources, app, output)


def interrupted(signum: int, _frame: object) -> None:
    raise SystemExit(128 + signum)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--image", help="Scan an existing local image without removing it."
    )
    args = parser.parse_args()
    for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, interrupted)
    image = args.image or f"lootern-zap:run-{uuid4().hex}"
    try:
        docker("info")
        # Fail before building if the explicit setup pull has not been performed.
        image_identity(ZAP_IMAGE)
        try:
            if not args.image:
                docker("build", "--tag", image, ".", timeout=1200, output=sys.stdout)
            scan(image, ROOT / "artifacts" / "zap" / uuid4().hex)
        finally:
            if not args.image:
                docker("image", "rm", image)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(
            f"ZAP scan failed: {str(error).rstrip('.')}. Not a clean result.",
            file=sys.stderr,
        )
        print(
            "Follow README's optional ZAP scan setup; inspect local reports.",
            file=sys.stderr,
        )
        return 1
    print("ZAP baseline completed without blocking alerts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
