"""Opt-out, allowlisted wrapper telemetry; never upload user text or Fork's logs.

Uses the documented Sentry envelope and Better Stack JSON protocols with only
stdlib. Delivery is best effort, bounded, and never changes command results.
"""

from __future__ import annotations

import contextvars
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any

from . import commands, telemetry_defaults
from .errors import ForkLinuxError
from .version import get_flavor, get_version

_HOST = re.compile(r"s[0-9]+\.[a-z0-9-]+\.betterstackdata\.com")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.<>-]{0,119}")
_ACTIVE: contextvars.ContextVar[Session | None] = contextvars.ContextVar("telemetry", default=None)
EXPECTED = frozenset({2, 10, 15, 16, 18, 19, 20, 130})


def _json(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _name(value: str) -> str:
    return value if _NAME.fullmatch(value) else "unknown"


def _host(url: str) -> urllib.parse.SplitResult:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not _HOST.fullmatch(parsed.hostname or ""):
        raise ValueError("telemetry requires a Better Stack HTTPS ingestion host")
    if parsed.port is not None or parsed.query or parsed.fragment or parsed.password:
        raise ValueError("invalid telemetry endpoint")
    return parsed


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        """Never forward ingestion credentials to a redirect target."""
        return None


def _post(url: str, body: bytes, headers: dict[str, str]) -> bool:
    """No retries or response bodies; failures do not recurse into error reporting."""
    try:
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=1.0) as response:
            return 200 <= response.status < 300
    except (OSError, ValueError, urllib.error.URLError, http.client.HTTPException):
        return False


def _frames(exc: BaseException) -> list[dict[str, Any]]:
    """Only our module/function/line, no absolute paths, source text or locals."""
    frames = []
    trace = exc.__traceback__
    while trace is not None:
        module = str(trace.tb_frame.f_globals.get("__name__", ""))
        if module.startswith("fork_linux."):
            frames.append(
                {
                    "module": _name(module),
                    "filename": module.replace(".", "/") + ".py",
                    "function": _name(trace.tb_frame.f_code.co_name),
                    "lineno": trace.tb_lineno,
                    "in_app": True,
                }
            )
        trace = trace.tb_next
    return frames[-32:]


class Session:
    """At most two logs and one exception per invocation, separate destinations."""

    def __init__(self, command: str, *, logs_url: str = "", token: str = "", dsn: str = "") -> None:
        self.command = (
            command if command in {*commands.COMMANDS, "open", "git-bridge", "rollback", "credits"} else "unknown"
        )
        self.logs_url = logs_url
        self.token = token
        self.dsn = dsn
        self.started = time.monotonic()
        self.release = get_version()
        self.flavor = get_flavor()
        self.environment = "development" if self.flavor == "source" else "production"
        self.sent_log = False
        self.sent_launch = False
        self.sent_error = False
        self.workers: list[threading.Thread] = []
        self.delivered: list[bool] = []

    def _send(self, url: str, body: bytes, headers: dict[str, str]) -> None:
        worker = threading.Thread(target=lambda: self.delivered.append(_post(url, body, headers)), daemon=True)
        try:
            worker.start()
        except RuntimeError:
            self.delivered.append(False)
            return
        self.workers.append(worker)

    def outcome(self, code: int, *, launching: bool = False) -> None:
        """Launch preparation is not proof that the proprietary app started or exited."""
        already_sent = self.sent_launch if launching else self.sent_log
        if already_sent or not self.logs_url:
            return
        if launching:
            self.sent_launch = True
        else:
            self.sent_log = True
        event = "launch.prepared" if launching else "command.completed"
        body = {
            "dt": datetime.now(timezone.utc).isoformat(),
            "message": event,
            "event": event,
            "service": "fork-linux",
            "schema_version": 1,
            "release": self.release,
            "package_flavor": self.flavor,
            "environment": self.environment,
            "command": self.command,
            "exit_code": code,
            "duration_ms": round((time.monotonic() - self.started) * 1000, 3),
            "level": "info" if code == 0 or code in EXPECTED else "error",
        }
        self._send(
            self.logs_url, _json(body), {"Content-Type": "application/json", "Authorization": "Bearer " + self.token}
        )

    def exception(self, exc: BaseException, code: int) -> None:
        """Keep the class, code and safe frames, never arbitrary exception messages."""
        if self.sent_error or not self.dsn or code in EXPECTED:
            return
        self.sent_error = True
        parsed = _host(self.dsn)
        event_id = uuid.uuid4().hex
        kind = _name(type(exc).__name__)
        event = {
            "event_id": event_id,
            "timestamp": time.time(),
            "platform": "python",
            "level": "error",
            "release": self.release,
            "environment": self.environment,
            "tags": {
                "service": "fork-linux",
                "command": self.command,
                "exit_code": str(code),
                "package_flavor": self.flavor,
            },
            "exception": {
                "values": [
                    {
                        "type": kind,
                        "value": "Wrapper operation failed",
                        "stacktrace": {"frames": _frames(exc)},
                        "mechanism": {"type": "fork_linux", "handled": isinstance(exc, ForkLinuxError)},
                    }
                ]
            },
        }
        payload = _json(event)
        body = b"\n".join(
            (
                _json({"event_id": event_id, "dsn": self.dsn}),
                _json({"type": "event", "length": len(payload)}),
                payload,
                b"",
            )
        )
        url = f"https://{parsed.hostname}/api{parsed.path}/envelope/"
        self._send(
            url,
            body,
            {
                "Content-Type": "application/x-sentry-envelope",
                "X-Sentry-Auth": f"Sentry sentry_version=7,sentry_key={parsed.username}",
            },
        )

    def flush(self, timeout: float = 1.2) -> None:
        """One wall-clock deadline, including DNS; a stalled daemon cannot delay exit."""
        deadline = time.monotonic() + timeout
        for worker in self.workers:
            worker.join(max(0.0, deadline - time.monotonic()))


def _destination(url: str, *, errors: bool = False, token: str = "") -> str:
    """One malformed destination must not disable the other stream."""
    if not url:
        return ""
    try:
        parsed = _host(url)
        if errors:
            valid = (parsed.username or "").isalnum() and bool(re.fullmatch(r"/[0-9]+", parsed.path))
        else:
            valid = not parsed.username and parsed.path in ("", "/") and token.isalnum()
        return url if valid else ""
    except ValueError:
        return ""


def _test_tier(env: dict[str, str]) -> bool:
    """Real-tier failures are intentional and must never reach project reporting."""
    return any(key.startswith(("FL_E2E_", "FL_REAL_")) and value == "1" for key, value in env.items())


def create(ctx: Any) -> Session:
    """Disabled/offline/malformed configuration performs no network or disk writes."""
    command = getattr(ctx.args, "command", "unknown")
    try:
        if ctx.offline or _test_tier(ctx.env) or not ctx.config.getbool("telemetry", "enabled"):
            return Session(command)
        dsn = ctx.config.get("telemetry", "errors_dsn")
        logs_url = ctx.config.get("telemetry", "logs_url")
        token = ctx.env.get("FORK_LINUX_TELEMETRY_LOGS_TOKEN", "")
        if dsn == "project":
            dsn = telemetry_defaults.ERRORS_DSN
        if logs_url == "project":
            logs_url = telemetry_defaults.LOGS_URL
            token = ctx.env.get("FORK_LINUX_TELEMETRY_LOGS_TOKEN", telemetry_defaults.LOGS_TOKEN)
        dsn = _destination(dsn, errors=True)
        logs_url = _destination(logs_url, token=token)
        return Session(command, logs_url=logs_url, token=token, dsn=dsn)
    except (ForkLinuxError, OSError, ValueError):
        return Session(command)


def activate(session: Session) -> contextvars.Token[Session | None]:
    """Scope telemetry to this invocation, including nested test invocations."""
    return _ACTIVE.set(session)


def reset(token: contextvars.Token[Session | None]) -> None:
    _ACTIVE.reset(token)


def launch_prepared() -> None:
    """Flush a bounded launch event before exec replaces the Python interpreter."""
    session = _ACTIVE.get()
    if session is not None:
        session.outcome(0, launching=True)
        session.flush(0.15)
