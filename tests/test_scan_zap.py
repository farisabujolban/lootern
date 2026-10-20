"""Check optional ZAP isolation, report validation, and failures without Docker."""

import json
import runpy
import signal
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import scan_zap as runner

IMAGE_ID = "sha256:" + "a" * 64
SCANNER_ID = "sha256:" + "b" * 64


def report():
    return {
        "@version": runner.ZAP_VERSION,
        "site": [{"@name": runner.TARGET, "alerts": []}],
    }


def copy_report(args, mode):
    path = Path(args[-1])
    if path.name == "report.json":
        path.write_text(mode.get("json", json.dumps(report())))
    else:
        path.write_text(mode.get("html", "<html>ZAP report</html>"))


@pytest.fixture
def engine(monkeypatch, tmp_path):
    commands = []
    mode: dict = {}
    output = tmp_path / "reports"

    def docker(*args, timeout=90, check=True, output=None):
        commands.append(args)
        if mode.get("failure") == args[0] or mode.get("failure") == " ".join(args[:2]):
            raise subprocess.CalledProcessError(23, args)
        if args[:2] == ("image", "inspect"):
            text = SCANNER_ID if args[-1] == runner.ZAP_IMAGE else IMAGE_ID
        elif args[0] == "inspect":
            text = json.dumps(
                mode.get(
                    "state",
                    {
                        "Running": False,
                        "OOMKilled": False,
                        "Error": "",
                        "ExitCode": mode.get("status", 0),
                    },
                )
            )
        elif args[0] == "cp":
            copy_report(args, mode)
            text = ""
        else:
            text = ""
        if args[0] == "start":
            assert timeout == runner.SCAN_TIMEOUT
            output.write(
                mode.get(
                    "log", f"Total of 5 URLs\n{runner.PASSIVE_COMPLETE}\nPASS: rule\n"
                )
            )
            if mode.get("interrupt"):
                runner.interrupted(signal.SIGTERM, None)
            if mode.get("timeout"):
                raise subprocess.TimeoutExpired(args, timeout)
        if args[0] == "logs" and mode.get("log_timeout"):
            raise subprocess.TimeoutExpired(args, timeout)
        status = 23 if args[0] == "rm" and mode.get("cleanup_failure") else 0
        return subprocess.CompletedProcess(args, status, stdout=text)

    monkeypatch.setattr(runner, "docker", docker)
    return commands, mode, output


def removals(commands):
    return [
        command
        for command in commands
        if command[0] == "rm" or command[:2] == ("network", "rm")
    ]


def test_exact_images_private_network_and_no_host_credentials(engine, monkeypatch):
    commands, _, output = engine
    monkeypatch.setenv("GOOGLE_API_KEY", "must-not-pass")
    runner.scan("local:built", output)
    assert commands[0][-1] == "local:built"
    assert commands[1][-1] == runner.ZAP_IMAGE
    assert "--internal" in commands[2]
    app = next(command for command in commands if command[0] == "run")
    scan = next(command for command in commands if command[0] == "create")
    assert app[-1] == IMAGE_ID
    assert SCANNER_ID in scan
    for command in (app, scan):
        assert "--pull=never" in command
        assert not any(
            flag in command
            for flag in ("-p", "--publish", "--mount", "--env-file", "--volume")
        )
        assert "must-not-pass" not in str(command)
    assert "--autooff" in scan
    assert scan[scan.index("--hook") + 1] == "/zap/wrk/passive-hook.py"
    assert (
        "-silent -config spider.processform=false -config spider.postform=false" in scan
    )
    assert not any(
        flag in scan[scan.index("zap-baseline.py") + 1 :]
        for flag in ("-I", "-i", "-c", "-u", "-j")
    )
    assert runner.TARGET in scan
    assert (output / "run.json").is_file()
    assert len(removals(commands)) == 3
    assert removals(commands)[-1][:2] == ("network", "rm")
    assert not any(command[:2] == ("image", "rm") for command in commands)


@pytest.mark.parametrize("status", [1, 2, 3, 23, None, "0"])
def test_nonzero_or_invalid_scanner_status_fails_and_removes_resources(engine, status):
    commands, mode, output = engine
    mode["status"] = status
    with pytest.raises(RuntimeError):
        runner.scan("local:built", output)
    assert len(removals(commands)) == 3


@pytest.mark.parametrize(
    "contents",
    [
        "not JSON",
        "null",
        "[]",
        "{}",
        json.dumps({"@version": "wrong", "site": []}),
        json.dumps({"@version": runner.ZAP_VERSION, "site": []}),
        json.dumps({"@version": runner.ZAP_VERSION, "site": [None]}),
        json.dumps(
            {
                "@version": runner.ZAP_VERSION,
                "site": [{"@name": "https://external.invalid", "alerts": []}],
            }
        ),
        json.dumps(
            {"@version": runner.ZAP_VERSION, "site": [{"@name": runner.TARGET}]}
        ),
    ],
)
def test_incomplete_or_malformed_report_cannot_pass(engine, contents):
    commands, mode, output = engine
    mode["json"] = contents
    with pytest.raises((RuntimeError, ValueError)):
        runner.scan("local:built", output)
    assert len(removals(commands)) == 3


def test_alerts_fail_even_if_scanner_exits_zero(engine):
    _, mode, output = engine
    data = report()
    data["site"][0]["alerts"] = [{"pluginid": "10021", "riskcode": "1"}]
    mode["json"] = json.dumps(data)
    with pytest.raises(RuntimeError, match="1 alert types"):
        runner.scan("local:built", output)


@pytest.mark.parametrize("completion", ["", "prefix LOOTERN_ZAP_PASSIVE_SCAN_COMPLETE"])
def test_incomplete_passive_scan_cannot_pass_with_zero_exit_status(engine, completion):
    commands, mode, output = engine
    mode["log"] = f"Total of 5 URLs\n{completion}\nPASS: rule\n"
    with pytest.raises(RuntimeError, match="Passive scan completion"):
        runner.scan("local:built", output)
    assert len(removals(commands)) == 3


@pytest.mark.parametrize("pending", ["17", "-1", "invalid"])
def test_passive_hook_rejects_pending_or_invalid_queue(tmp_path, capsys, pending):
    hook = tmp_path / "passive_hook.py"
    hook.write_text(runner.PASSIVE_HOOK)
    namespace = runpy.run_path(str(hook))
    zap = SimpleNamespace(pscan=SimpleNamespace(records_to_scan=pending))
    with pytest.raises((RuntimeError, ValueError)):
        namespace["zap_get_alerts"](zap, runner.TARGET, [], {})
    assert runner.PASSIVE_COMPLETE not in capsys.readouterr().out


def test_passive_hook_confirms_drained_queue(tmp_path, capsys):
    hook = tmp_path / "passive_hook.py"
    hook.write_text(runner.PASSIVE_HOOK)
    namespace = runpy.run_path(str(hook))
    zap = SimpleNamespace(pscan=SimpleNamespace(records_to_scan="0"))
    namespace["zap_get_alerts"](zap, runner.TARGET, [], {})
    assert capsys.readouterr().out.splitlines() == [runner.PASSIVE_COMPLETE]


@pytest.mark.parametrize(
    "field,value", [("html", ""), ("log", "Total of 0 URLs"), ("log", "")]
)
def test_empty_reports_or_coverage_cannot_pass(engine, field, value):
    _, mode, output = engine
    mode[field] = value
    with pytest.raises(RuntimeError):
        runner.scan("local:built", output)


@pytest.mark.parametrize(
    "failure,count",
    [("network create", 1), ("run", 2), ("exec", 2), ("create", 3), ("cp", 3)],
)
def test_failures_clean_every_attempted_resource(engine, failure, count):
    commands, mode, output = engine
    mode["failure"] = failure
    with pytest.raises(subprocess.CalledProcessError):
        runner.scan("local:built", output)
    assert len(removals(commands)) == count


@pytest.mark.parametrize(
    "field,error", [("interrupt", SystemExit), ("timeout", subprocess.TimeoutExpired)]
)
def test_interrupt_and_timeout_remove_owned_resources(engine, field, error):
    commands, mode, output = engine
    mode[field] = True
    with pytest.raises(error):
        runner.scan("local:built", output)
    assert len(removals(commands)) == 3


def test_log_timeout_does_not_prevent_cleanup(engine):
    commands, mode, output = engine
    mode["log_timeout"] = True
    runner.scan("local:built", output)
    assert len(removals(commands)) == 3


def test_cleanup_failure_fails_and_attempts_remaining_removals(engine):
    commands, mode, output = engine
    mode["cleanup_failure"] = True
    with pytest.raises(RuntimeError, match="Could not remove"):
        runner.scan("local:built", output)
    assert len(removals(commands)) == 3


@pytest.mark.parametrize(
    "state",
    [None, {}, {"Running": True}, {"Running": False, "OOMKilled": True, "Error": ""}],
)
def test_abnormal_state_fails(engine, state):
    _, mode, output = engine
    mode["state"] = state
    with pytest.raises(RuntimeError):
        runner.scan("local:built", output)


@pytest.mark.parametrize("existing", [False, True])
def test_main_build_and_image_ownership(engine, monkeypatch, existing):
    commands, _, _ = engine
    monkeypatch.setattr(runner, "ROOT", Path.cwd())
    monkeypatch.setattr(
        sys, "argv", ["scan_zap.py", *(["--image", "local:built"] if existing else [])]
    )
    monkeypatch.setattr(runner, "scan", lambda *_: None)
    assert runner.main() == 0
    assert any(command[0] == "build" for command in commands) is not existing
    assert any(command[:2] == ("image", "rm") for command in commands) is not existing


@pytest.mark.parametrize("failure", ["info", "image inspect"])
def test_missing_prerequisites_fail_before_build(engine, monkeypatch, failure):
    commands, mode, _ = engine
    mode["failure"] = failure
    monkeypatch.setattr(sys, "argv", ["scan_zap.py"])
    assert runner.main() == 1
    assert not any(command[0] == "build" for command in commands)


def test_native_nonblocking_informational_marker_remains_visible(engine):
    _, mode, output = engine
    data = report()
    data["site"][0]["alerts"] = [{"pluginid": "10109", "riskcode": "0"}]
    mode["json"] = json.dumps(data)
    runner.scan("local:built", output)
    assert json.loads((output / "report.json").read_text()) == data


@pytest.mark.parametrize("alerts", [[None], [{}], [{"riskcode": "unknown"}]])
def test_malformed_alerts_fail(engine, alerts):
    _, mode, output = engine
    data = report()
    data["site"][0]["alerts"] = alerts
    mode["json"] = json.dumps(data)
    with pytest.raises(RuntimeError, match="Malformed alert"):
        runner.scan("local:built", output)
