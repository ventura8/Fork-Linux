"""Shared pytest setup: import fork_linux from src/ and isolate every test from the real home."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from fixtures import real_tier

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"
FAKES_BIN = Path(__file__).resolve().parent / "fakes" / "bin"

# Shared fixture modules under tests/fixtures/ (registered once, not imported per test file).
pytest_plugins = ["fixtures.http_server"]

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Before anything else: a real Wine / Fork tier never runs on the host (AGENTS.md hard rule 18).

    ``FL_E2E_FORK=1``, ``FL_REAL_WINE=1`` (any ``FL_E2E_*`` / ``FL_REAL_*`` switch) run only inside a
    container (scripts/e2e-docker.sh, scripts/ci-*.sh). ``pytest.exit`` here ends the session with
    status 2 before any test, fixture or directory exists; there is no host override.
    """
    real_tier.enforce()


@pytest.fixture(autouse=True)
def _no_telemetry(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """Tests and their subprocesses never send default-on reports to the project."""
    from fork_linux import telemetry

    monkeypatch.setenv("FORK_LINUX_TELEMETRY_ENABLED", "false")
    # Transport tests replace the HTTP opener themselves; other tests never deliver.
    if request.module.__name__ != "test_telemetry":
        monkeypatch.setattr(telemetry, "_post", lambda *args: False)


@pytest.fixture(autouse=True)
def _no_system_editors(monkeypatch: pytest.MonkeyPatch) -> None:
    """IDE discovery never sees the host's system-wide Flatpak apps."""
    from fork_linux import editors

    monkeypatch.setattr(editors, "SYSTEM_DIRS", ())
    monkeypatch.setattr(editors, "SYSTEM_DATA_DIRS", ())
    monkeypatch.setattr(editors, "DEFAULT_DATA_DIRS", ())


@pytest.fixture
def xdg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point HOME and every XDG base and search directory at a fresh temp tree; return the fake HOME."""
    home = tmp_path / "home"
    for sub in (".config", ".local/share", ".cache", ".local/state", "run"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    # The system search dirs too: a fork-linux package installed on the host (its menu entry in
    # /usr/share/applications, its icon) must not change what a user install does under test.
    system = tmp_path / "system"
    for sub in ("share", "xdg"):
        (system / sub).mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / ".cache"))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local/state"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(home / "run"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(system / "share"))
    monkeypatch.setenv("XDG_CONFIG_DIRS", str(system / "xdg"))
    # SSH_AUTH_SOCK: the developer's own ssh-agent must not switch the launcher's ssh-agent relay on.
    for var in ("FORK_LINUX_PREFIX", "WINEPREFIX", "FLATPAK_ID", "SNAP", "APPIMAGE", "APPDIR", "SSH_AUTH_SOCK"):
        monkeypatch.delenv(var, raising=False)
    return home


@pytest.fixture
def fake_bin(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Put tests/fakes/bin first on PATH; fakes append JSON lines to $FL_FAKE_LOG."""
    log = tmp_path / "fake-calls.jsonl"
    monkeypatch.setenv("FL_FAKE_LOG", str(log))
    monkeypatch.setenv("PATH", f"{FAKES_BIN}:{Path(sys.executable).parent}:/usr/bin:/bin")
    return log
