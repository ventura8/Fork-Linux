"""Inspect opt-out reporting or explicitly test both configured destinations."""

from __future__ import annotations

import argparse

from .. import telemetry
from ..cli import AppContext


class TelemetryTestError(Exception):
    """Synthetic verification, not a product failure."""


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser("telemetry", help="inspect or test optional Better Stack reporting")
    parser.add_argument("action", choices=("status", "test"), nargs="?", default="status")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: AppContext) -> int:
    session = telemetry.create(ctx)
    status = {
        "errors_configured": bool(session.dsn),
        "analytics_configured": bool(session.logs_url),
        "offline": ctx.offline,
        "delivery": "not attempted",
    }
    result = 0
    if args.action == "test":
        session.environment = "telemetry-test"
        try:
            raise TelemetryTestError("Synthetic verification")
        except TelemetryTestError as exc:
            session.exception(exc, 1)
        session.outcome(0)
        session.flush()
        success = bool(session.workers) and len(session.delivered) == len(session.workers) and all(session.delivered)
        status["delivery"] = "accepted" if success else "disabled, incomplete or failed"
        result = 0 if success else 17
    if ctx.json:
        ctx.print_json(status)
    else:
        for name, value in status.items():
            print(f"{name}: {value}")
    return result
