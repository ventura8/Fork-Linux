# Architecture

The high-level diagram and lifecycle rules are in [AGENTS.md §2](../../AGENTS.md). This page
maps the pieces to files.

## Runtime

| Piece | Files | Notes |
|---|---|---|
| Launchers | `bin/fork-linux.in` → `bin/fork-linux`, `bin/fork` (symlink) | `#!@PYTHON@ -I`; relocatable: finds `<root>/share/fork-linux` (or `src/` in a checkout); `fork` dispatches on argv[0] |
| CLI | `src/fork_linux/cli.py`, `commands/*` | argparse; also the single source of the completions and man pages (`scripts/gen-data.py`) |
| Setup | `bootstrap.py`, `steps/*` | resumable steps with markers; one flock |
| Launch | `launcher.py`, `pathmap.py`, `gitconfig.py` | `os.execve` into Wine |
| Setup: text rendering | `steps/fonts.py`, `steps/font_fallback.py`, `manifest.py` (`ui_font`), `data/runtime-manifest.json` | steps `fonts` → `ui_font` (Noto Sans faces, pinned files, renamed to FL UI Sans by `font_names.py`) → `font_replacements` (Segoe UI → FL UI Sans, `WindowMetrics` system fonts) → `font_fallback` (a marked block of `FontFamilyMap`s naming installed Linux fonts at the top of every `FamilyMaps` section of WPF's `GlobalUserInterface.CompositeFont`, in the copy the installed .NET reads: `Framework64\v4.0.30319\WPF\` on 4.8, `WPF\Fonts\` on 4.7.2); [spike S10](../spikes/S10-text-rendering.md) |
| Setup: winetricks | `winetricks.py`, `steps/prefix.py` (`run_verbs`) | every verb runs with `W_CACHE=~/.cache/fork-linux/winetricks`, seeded read-only from `~/.cache/winetricks` |
| Desktop integration | `desktop_integration.py`, `data/templates/*` | per-user menu entry and file-manager actions (`--file-managers auto` by default: the installed ones; Thunar's `uca.xml` seeded from the desktop's own); packages ship the same entry system-wide |
| Icons | `pe_resources.py`, `imaging.py`, `icon_extract.py` | Fork's icon from the user's `Fork.exe` at every hicolor size (missing sizes shrunk from the largest image) plus a scalable SVG; our neutral placeholder until then |
| Host helpers | `libexec/*` → `<prefix>/lib/fork-linux/`, `host_helper.py`, `handoff.py`, `helpers.py` | Wine starts `fork-linux-{terminal,explorer,open-url}`; `fork-linux-handoff` runs `fork-linux-host terminal\|reveal\|open\|open-url ARG` outside Wine's process tree: a transient `systemd-run --user` unit, else `fork-linux-host --handoff` asks the launcher's daemon (`FL_REQ_HANDOFF`; with the bridge off the launcher starts a `--handoff-only` daemon when there is no systemd user manager or the ssh-agent relay needs one, `bridge.start_handoff`), else (logged in `<logs>/handoff.log`) inside Wine's tree; doctor `desktop.handoff` reports the route and recent fallbacks; from an AppImage the helpers run through stable launchers in `<data_dir>/helpers/` (AppRun `--libexec`), from a snap through `/snap/<name>/current` |
| Updates | `updates.py`, `snapshots.py`, `fork_install.py`, `fork_userdata.py`, `commands/update.py`, `commands/snapshot.py`, `procs.py` | Fork's own Velopack updates are noticed, snapshotted and can be rolled back; `update --fork` downloads first, snapshots (copy), installs and undoes an unverified install; the user's files in `AppData\Local\Fork`, which the official installer deletes, are moved aside and back (`fork_userdata.py`); Velopack's `Update.exe` counts as Fork being busy. Scenarios: [docs/qa/UPDATE-SCENARIOS.md](../qa/UPDATE-SCENARIOS.md) |
| ssh | `ssh_sync.py`, `bridge.py` (`agent_socket`), `bridge/unix/fl_agent_relay.c` | `~/.ssh` keys / `known_hosts` / a translated config shared with Fork's bundled (msys) ssh; while Fork runs with bundled git and the session has an ssh-agent, the launcher's daemon relays it (`[ssh] agent_relay`): an msys socket file in `C:\fork-linux\ssh-agent\` that Fork's `SSH_AUTH_SOCK` names, listing and signing only; doctor `ssh.agent`. See [bridge/README.md](../../bridge/README.md) "ssh-agent relay" |
| Bridge | `bridge/` → `fl-bridge-helper` + personas, `win64/fl-shim.exe`, `fl-launch.exe` | see [bridge/README.md](../../bridge/README.md) |

## Build and packaging

| Piece | Files |
|---|---|
| Build | `meson.build`, `meson.options`, `bridge/meson.build`, `data/fm-actions/` |
| Generated data | `scripts/gen-data.py` (desktop, metainfo, file-manager actions, `_build.py`, completions, man pages) |
| Debian / PPA | `debian/`, `scripts/release-deb.sh`, `scripts/ppa-docker.sh` |
| RPM | `packaging/rpm/{fedora,opensuse}/fork-linux.spec`, `scripts/release-rpm.sh` |
| Arch / AUR | `packaging/arch/PKGBUILD.in`, `scripts/release-arch.sh`, `scripts/aur-render.sh` |
| Portable | `scripts/release-portable.sh`, `packaging/appimage/`, `packaging/flatpak/`, `packaging/snap/`, `packaging/common/find-python.sh`, `install.sh`, `uninstall.sh` |
| Shared helpers | `scripts/release-common.sh` |
| Other versions | `scripts/build-version-variant.sh` + `scripts/version-variant.py` (N-1 builds for the upgrade / downgrade E2E) |

Distribution packages ship the glibc PIE `fl-bridge-helper`; the portable channels (tarball,
AppImage, snap) ship the static musl build (ET_EXEC) so they run on any host libc. The
Flatpak runs on its runtime's glibc.

## CI

`scripts/ci-docker.sh` (stages lint / coverage / bridge / compat), `scripts/ci-matrix.sh`,
`scripts/ci-packaging-{cell,matrix}.sh`, `scripts/ci-pipeline.sh`, `scripts/ci-e2e-wine.sh`;
workflows `check.yml`, `release.yml`, `e2e-wine.yml`, `upstream-watch.yml`; one Dockerfile per
stage / cell under `docker/`. The coverage stage ends with `scripts/check-coverage.py`:
SonarQube's per-file coverage of every measured Python and C file (every file >= 90%, Python
100% line + branch), its scope read from `sonar-project.properties`.

## Wrapper telemetry

`cli.py` owns one `telemetry.Session` per invocation. Errors and structured
command outcomes use separate destinations. `launcher._exec` flushes a launch
preparation event before replacing Python with Wine. The stdlib transport has
bounded daemon workers, fixed payload fields, no redirects and no persistent
queue. See [privacy and delivery limits](../TELEMETRY.md).
