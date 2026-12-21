"""Telemetry privacy, consent, transport, lifecycle and failure isolation."""

from __future__ import annotations

import argparse
import http.client
import json
import urllib.error
from types import SimpleNamespace

import pytest

from fork_linux import cli, telemetry
from fork_linux.errors import Declined, ForkLinuxError

HOST = "s123.eu-central-1a.betterstackdata.com"
DSN = f"https://public@{HOST}/123"


def test_allowlisted_payloads(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []
    monkeypatch.setattr(telemetry, "_post", lambda *args: sent.append(args) or True)
    session = telemetry.Session("setup", logs_url=f"https://{HOST}", token="test", dsn=DSN)
    try:
        exec(
            compile(
                "def failed():\n    raise ValueError('secret /home/alice/repo')\nfailed()",
                "<privacy fixture /home/alice/repo/private.py>",
                "exec",
            ),
            {"__name__": "fork_linux.setup"},
        )
    except ValueError as exc:
        session.exception(exc, 1)
        session.exception(exc, 1)
    session.outcome(1)
    session.outcome(0)
    session.flush()
    assert len(sent) == 2
    error = json.loads(sent[0][1].splitlines()[2])
    assert error["exception"]["values"][0]["stacktrace"]["frames"][-1]["function"] == "failed"
    assert b"alice" not in sent[0][1] and b"secret" not in sent[0][1]
    assert b"private.py" not in sent[0][1]
    assert sent[0][0] == f"https://{HOST}/api/123/envelope/"
    assert json.loads(sent[0][1].splitlines()[1])["length"] == len(sent[0][1].splitlines()[2])
    outcome = json.loads(sent[1][1])
    assert outcome["event"] == "command.completed" and outcome["exit_code"] == 1
    assert isinstance(outcome["duration_ms"], float)
    assert session.delivered == [True, True]


@pytest.mark.parametrize("code", sorted(telemetry.EXPECTED))
def test_expected_results_are_not_errors(code: int, monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []
    monkeypatch.setattr(telemetry, "_post", lambda *args: sent.append(args) or True)
    session = telemetry.Session("repo", dsn=DSN, logs_url=f"https://{HOST}", token="test")
    session.exception(Declined("no"), code)
    session.outcome(code)
    session.flush()
    assert len(sent) == 1 and json.loads(sent[0][1])["level"] == "info"


@pytest.mark.parametrize(
    "url",
    [
        "http://" + HOST,
        "https://evil.example",
        f"https://{HOST}.evil/",
        f"https://{HOST}:443",
        f"https://{HOST}?token=bad",
        f"https://{HOST}#bad",
        f"https://a:b@{HOST}",
    ],
)
def test_reject_unsafe_endpoint(url: str) -> None:
    with pytest.raises(ValueError):
        telemetry._host(url)


def context(**values: str) -> SimpleNamespace:
    config = SimpleNamespace(getbool=lambda *_: True, get=lambda _section, key: values.get(key, ""))
    return SimpleNamespace(
        args=argparse.Namespace(command="setup"),
        config=config,
        offline=False,
        env={"FORK_LINUX_TELEMETRY_LOGS_TOKEN": "test"},
    )


def test_create_opt_in_and_offline() -> None:
    ctx = context(errors_dsn=DSN, logs_url=f"https://{HOST}")
    assert telemetry.create(ctx).dsn == DSN
    assert telemetry.create(ctx).logs_url == f"https://{HOST}"
    ctx.offline = True
    assert telemetry.create(ctx).dsn == ""
    ctx.offline = False
    ctx.config.getbool = lambda *_: False
    assert telemetry.create(ctx).logs_url == ""
    assert telemetry.create(context()).dsn == ""


@pytest.mark.parametrize(
    "settings",
    [
        {"errors_dsn": f"https://{HOST}/123"},
        {"errors_dsn": f"https://public@{HOST}/bad"},
        {"logs_url": f"https://{HOST}/bad"},
        {"logs_url": f"https://user@{HOST}"},
    ],
)
def test_invalid_config_disables(settings: dict[str, str]) -> None:
    assert telemetry.create(context(**settings)).dsn == ""


def test_config_failure_and_invalid_token() -> None:
    ctx = context(logs_url=f"https://{HOST}")
    ctx.env.clear()
    assert telemetry.create(ctx).logs_url == ""
    ctx.env["FORK_LINUX_TELEMETRY_LOGS_TOKEN"] = "\n"
    assert telemetry.create(ctx).logs_url == ""

    def fail(*args: object) -> bool:
        raise ForkLinuxError("bad config")

    ctx.config.getbool = fail
    assert telemetry.create(ctx).dsn == ""


def test_launch_flush_and_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []
    monkeypatch.setattr(telemetry, "_post", lambda *args: sent.append(args) or True)
    telemetry.launch_prepared()
    session = telemetry.Session("run", logs_url=f"https://{HOST}", token="test")
    token = telemetry.activate(session)
    telemetry.launch_prepared()
    telemetry.reset(token)
    assert json.loads(sent[0][1])["event"] == "launch.prepared"
    session.outcome(0)
    session.flush()
    assert len(sent) == 2
    assert telemetry.Session("private/path").command == "unknown"
    assert telemetry._name("private/path") == "unknown"


def test_transport_status_and_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    class Response:
        status = 202

        def __enter__(self) -> Response:
            return self

        def __exit__(self, *args: object) -> None:
            pass

    response = Response()
    monkeypatch.setattr(
        telemetry.urllib.request, "build_opener", lambda *_: SimpleNamespace(open=lambda *a, **k: response)
    )
    assert telemetry._post(f"https://{HOST}", b"{}", {})
    response.status = 302
    assert not telemetry._post(f"https://{HOST}", b"{}", {})

    def fail(*args: object, **kwargs: object) -> None:
        raise urllib.error.URLError("secret")

    monkeypatch.setattr(telemetry.urllib.request, "build_opener", fail)
    assert not telemetry._post(f"https://{HOST}", b"{}", {})
    assert telemetry._NoRedirect().redirect_request(None, None, 302, "", None, "https://evil") is None


def test_flush_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    waits = []
    session = telemetry.Session("setup")
    session.workers = [SimpleNamespace(join=lambda wait: waits.append(wait)) for _ in range(2)]
    ticks = iter([1.0, 1.1, 3.0])
    monkeypatch.setattr(telemetry.time, "monotonic", lambda: next(ticks))
    session.flush(0.2)
    assert waits[0] == pytest.approx(0.1) and waits[1] == 0


def test_handled_error_and_disabled_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []
    monkeypatch.setattr(telemetry, "_post", lambda *args: sent.append(args) or True)
    session = telemetry.Session("setup")
    session.exception(ValueError(), 1)
    session.outcome(0)
    assert not sent
    session.dsn = DSN
    session.exception(ForkLinuxError("private"), 1)
    session.flush()
    assert json.loads(sent[0][1].splitlines()[2])["exception"]["values"][0]["mechanism"]["handled"]


def test_cli_integration(xdg: object, monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []
    monkeypatch.setattr(cli, "_is_root", lambda: False)
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_ENABLED", "true")
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_ERRORS_DSN", DSN)
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_LOGS_URL", f"https://{HOST}")
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_LOGS_TOKEN", "test")
    monkeypatch.setattr(telemetry, "_post", lambda *args: sent.append(args) or True)
    assert cli.main(["about"], prog="fork-linux") == 0
    assert len(sent) == 1
    assert cli.main(["about", "--offline"], prog="fork-linux") == 0
    assert len(sent) == 1


def test_thread_failure_is_nonfatal(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_self: object) -> None:
        raise RuntimeError("no threads")

    monkeypatch.setattr(telemetry.threading.Thread, "start", fail)
    session = telemetry.Session("setup", logs_url=f"https://{HOST}", token="test")
    session.outcome(0)
    session.flush()
    assert session.delivered == [False]


def test_telemetry_command(xdg: object, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cli, "_is_root", lambda: False)
    assert cli.main(["telemetry", "status", "--json"], prog="fork-linux") == 0
    assert json.loads(capsys.readouterr().out)["delivery"] == "not attempted"
    assert cli.main(["telemetry", "test"], prog="fork-linux") == 17
    assert "disabled" in capsys.readouterr().out
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_ENABLED", "true")
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_ERRORS_DSN", DSN)
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_LOGS_URL", f"https://{HOST}")
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_LOGS_TOKEN", "test")
    sent = []
    monkeypatch.setattr(telemetry, "_post", lambda *args: sent.append(args) or True)
    assert cli.main(["telemetry", "test", "--json"], prog="fork-linux") == 0
    assert json.loads(capsys.readouterr().out)["delivery"] == "accepted"
    assert len(sent) == 2 and b"telemetry-test" in sent[0][1] and b"telemetry-test" in sent[1][1]
    monkeypatch.setattr(telemetry, "_post", lambda *args: False)
    assert cli.main(["telemetry", "test"], prog="fork-linux") == 17


def test_destination_failures_are_independent() -> None:
    ctx = context(errors_dsn=DSN, logs_url="https://evil.example")
    assert telemetry.create(ctx).dsn == DSN
    assert telemetry.create(ctx).logs_url == ""
    ctx = context(errors_dsn="https://evil.example", logs_url=f"https://{HOST}")
    assert telemetry.create(ctx).logs_url == f"https://{HOST}"
    assert telemetry.create(ctx).dsn == ""


def test_development_and_test_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(telemetry, "get_flavor", lambda: "deb")
    assert telemetry.Session("setup").environment == "production"
    monkeypatch.setattr(telemetry, "get_flavor", lambda: "source")
    assert telemetry.Session("setup").environment == "development"
    ctx = context(errors_dsn=DSN)
    ctx.env["FL_E2E_FORK"] = "1"
    assert telemetry.create(ctx).dsn == ""
    ctx.env["FL_E2E_FORK"] = "0"
    assert telemetry.create(ctx).dsn == DSN


def test_invalid_http_response_is_nonfatal(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object) -> None:
        raise http.client.BadStatusLine("private server response")

    monkeypatch.setattr(telemetry.urllib.request, "build_opener", fail)
    assert not telemetry._post(f"https://{HOST}", b"{}", {})


@pytest.mark.parametrize("error_type", [ForkLinuxError, RuntimeError])
def test_cli_failure_reports_safely(xdg: object, monkeypatch: pytest.MonkeyPatch, error_type: type[Exception]) -> None:
    from fork_linux.commands import about

    monkeypatch.setattr(cli, "_is_root", lambda: False)
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_ENABLED", "true")
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_ERRORS_DSN", DSN)
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_LOGS_URL", f"https://{HOST}")
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_LOGS_TOKEN", "test")
    sent = []
    monkeypatch.setattr(telemetry, "_post", lambda *args: sent.append(args) or True)

    def fail(*args: object) -> int:
        raise error_type("/home/private/repository password=private")

    monkeypatch.setattr(about, "run", fail)
    assert cli.main(["about"], prog="fork-linux") == 1
    assert len(sent) == 2
    assert all(b"private" not in request[1] for request in sent)


def test_delivery_failure_keeps_command_result(xdg: object, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "_is_root", lambda: False)
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_ENABLED", "true")
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_LOGS_URL", f"https://{HOST}")
    monkeypatch.setenv("FORK_LINUX_TELEMETRY_LOGS_TOKEN", "test")
    sent = []
    monkeypatch.setattr(telemetry, "_post", lambda *args: sent.append(args) or False)
    assert cli.main(["about"], prog="fork-linux") == 0
    assert len(sent) == 1
    assert cli.main(["config", "set", "telemetry.enabled", "false"], prog="fork-linux") == 0
    assert len(sent) == 1


def test_failed_health_check_is_an_operational_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []
    monkeypatch.setattr(telemetry, "_post", lambda *args: sent.append(args) or True)
    session = telemetry.Session("doctor", logs_url=f"https://{HOST}", token="test")
    session.outcome(17)
    session.flush()
    assert json.loads(sent[0][1])["level"] == "error"


def test_all_registered_commands_have_safe_names() -> None:
    parser = cli.build_parser()
    commands_action = next(action for action in parser._actions if isinstance(action, argparse._SubParsersAction))
    for name in commands_action.choices:
        assert telemetry.Session(name).command == name


def test_default_reporting_and_persistent_opt_out(xdg: object, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "_is_root", lambda: False)
    monkeypatch.delenv("FORK_LINUX_TELEMETRY_ENABLED")
    sent = []
    monkeypatch.setattr(telemetry, "_post", lambda *args: sent.append(args) or True)
    assert cli.main(["telemetry", "test"], prog="fork-linux") == 0
    assert len(sent) == 2
    assert cli.main(["about"], prog="fork-linux") == 0
    assert len(sent) == 3
    assert cli.main(["about", "--offline"], prog="fork-linux") == 0
    assert len(sent) == 3
    assert cli.main(["config", "set", "telemetry.enabled", "false"], prog="fork-linux") == 0
    assert cli.main(["about"], prog="fork-linux") == 0
    assert len(sent) == 3


def test_project_destination_token_override_and_custom_isolation() -> None:
    ctx = context(errors_dsn="project", logs_url="project")
    assert telemetry.create(ctx).token == "test"
    ctx.env.clear()
    assert telemetry.create(ctx).token == telemetry.telemetry_defaults.LOGS_TOKEN
    ctx.config.get = lambda _section, key: {"errors_dsn": "", "logs_url": f"https://{HOST}"}[key]
    assert telemetry.create(ctx).logs_url == ""
