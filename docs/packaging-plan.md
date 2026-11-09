# Packaging and installation plan

Status: research complete, implementation not started.

## Goal and constraints

Install `desktop-mcp` on a second machine (`ws205`, Ubuntu 24.04.5 + Hyprland)
and on Omarchy/Arch from a versioned artifact, without transferring this
checkout as the installation method. Development stays in this repository.

The install must be reproducible, declare its host dependencies, set up
`ydotool`/`uinput` correctly, and prove itself with `desktop-mcp-doctor`.

## Target facts

| | Omarchy (this machine) | ws205 |
| --- | --- | --- |
| OS | Arch / Omarchy | Ubuntu 24.04.5 LTS |
| Python | 3.14 | 3.12.3 |
| Hyprland | 0.57.1 | installed; PPA `ppa:cppiber/hyprland` |
| ydotool | 1.0.4, packaged, user unit active | not installed |
| `/dev/uinput` | `root:uinput` + ACL, user in `uinput`/`input` | `root:root` 0600, user in `input` |
| `wtype` / `grim` | installed | installed |
| `uv` / `pipx` | `uv` | `uv` 0.13.7 via mise (not on default PATH), `pipx` |

## Recommended delivery

Three tracks, in order:

1. **Portable release + `install.sh`** for both distros. This is the first
   artifact for ws205 and does not require a git checkout.
2. **Arch PKGBUILD/AUR** for Omarchy. All Python and host dependencies are
   packaged in Arch extra, so this can be a clean native package.
3. **Ubuntu PPA/.deb** after the portable installer works. The `.deb` depends on
   `hyprland` from `ppa:cppiber/hyprland` and ships a private
   `--system-site-packages` venv (or an equivalent private vendor tree), because
   noble has no `python3-mcp`, pydantic 1.10, and httpx 0.26.

### Artifact

`make dist` (or an equivalent release script) produces:

```text
dist/desktop_mcp-<version>-py3-none-any.whl
dist/wheelhouse/                  # target Python/arch wheels
dist/install.sh
dist/SHA256SUMS
```

The wheelhouse is optional for online installs. Include it for an offline
install and for reproducible installs on a machine without PyPI access. Build
separate wheelhouses for Python 3.12 (Ubuntu 24.04) and 3.14 (Ubuntu 26.04,
Arch) because `pydantic-core` is compiled.

### Installer behavior

`install.sh` is idempotent and supports:

```text
--check            run the doctor only
--dry-run          print every planned action
--prefix DIR       user install root (default ~/.local/share/desktop-mcp)
--system           install under /opt/desktop-mcp and /usr/local/bin
--offline          require dist/wheelhouse; do not use PyPI
--no-system        skip host package installation
--setup-uinput     install the udev rule and user unit (prompted, sudo)
--with-dev         install test dependencies
```

It should:

- detect Arch, Ubuntu 24.04, and Ubuntu 26.04 from `/etc/os-release`;
- install host packages with the distro package manager, with a clear prompt;
- create a venv with `python3 -m venv --system-site-packages` so `gi`/Atspi is
  visible, then install the wheel and wheelhouse. `uv` is available on ws205
  through mise (`mise which uv` / the shim, currently 0.13.7), but it is not on
  the default non-interactive `PATH`; use `uv venv --system-site-packages` only
  when resolved, otherwise `python3 -m venv`. Do not make `uv` a package
  dependency, and do not use `uv tool install` because it has no
  `--system-site-packages`;
- write a `desktop-mcp` wrapper in the chosen bin directory;
- print an OpenCode MCP snippet with `TYPESAFE_API_KEY_COMMAND`; never store a
  key;
- set up `ydotool` and `uinput` only through the explicit `--setup-uinput`
  path;
- run `desktop-mcp-doctor` and exit non-zero if a required check fails.

## Dependency matrix

| Need | Arch package | Ubuntu 24.04 package |
| --- | --- | --- |
| Python 3.12+ | `python` | `python3`, `python3-venv` |
| Python env helper | `uv` optional | `python3-venv`; `uv` optional via mise |
| AT-SPI GI bindings | `python-gobject`, `at-spi2-core` | `python3-gi`, `gir1.2-atspi-2.0`, `at-spi2-core` |
| MCP/Pydantic/HTTP | `python-mcp`, `python-pydantic`, `python-httpx` | private venv (no `python3-mcp`; pydantic 1.x, httpx 0.26) |
| Window control | `hyprland` | `hyprland` from `ppa:cppiber/hyprland` |
| Screenshots | `grim` | `grim` |
| Keyboard | `wtype` | `wtype` |
| Pointer/scroll/drag | `ydotool` 1.0.4 | `ydotool` >=1.0.4 (backport/source; noble ships 0.1.8) |
| Image resize | `imagemagick` | `imagemagick` |
| Notifications | `libnotify` | `libnotify-bin` |
| Optional | `wezterm`, `tmux`, `neovim` | same |

`wtype` works on Hyprland through the virtual-keyboard protocol. It does not
work on GNOME/Mutter, which is fine for ws205's Hyprland session.

## ydotool and uinput

This is the main portability risk.

- **Arch** ships ydotool 1.0.4 with `/usr/bin/ydotoold`, a user unit
  (`/usr/lib/systemd/user/ydotool.service`), and
  `/usr/lib/udev/rules.d/80-uinput.rules`. The package rule uses
  `GROUP="input"`, but a local `/etc/udev/rules.d/99-input.rules` can override
  the group to `uinput`. The doctor must test write access to `/dev/uinput`,
  not a group name.
- **Ubuntu 26.04** ships ydotool 1.0.4 with the same unit and udev rule. This is
  the clean Ubuntu path.
- **Ubuntu 24.04** ships ydotool 0.1.8 (`ydotool` and a separate `ydotoold`)
  with no unit and no udev rule. Its CLI differs: `mousemove 100 100`,
  `mousemove_relative -- -100 100`, `click 2`; there is no `-D`, `-x/-y`, or
  `--wheel`. The current `input.py` uses 1.0.4 flags, so pointer, scroll, and
  drag do not work with 0.1.8.

Decision: **require ydotool >=1.0.4** for full functionality. Do not silently
degrade. On 24.04 the installer should use one of:

1. a ydotool 1.0.4 backport package in the app PPA (cleanest for a package);
2. a pinned source build in the installer (one-time `cmake`/`make` with build
   deps);
3. require Ubuntu 26.04 for the fully supported path.

A 0.1.8 adapter is possible for click/move, but wheel and drag remain gaps; it
should not be the default promise.

### uinput setup

The privileged step is a udev rule, not a Python dependency:

```udev
KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"
```

Optionally add `TAG+="uaccess"` for the active session. Then:

```sh
sudo udevadm control --reload-rules
sudo udevadm trigger /dev/uinput
test -w /dev/uinput
systemctl --user enable --now ydotool.service
```

If the user is not in the group named by the rule, `sudo usermod -aG <group>
$USER` and a re-login are required. The installer must not do this silently;
it should print the exact command or ask before the `--setup-uinput` path.

ws205 already has the user in `input`, but `/dev/uinput` is `root:root` 0600, so
the udev rule is the missing piece and no re-login is expected there.

The client and daemon must agree on the socket. The doctor should check
`YDOTOOL_SOCKET` and the actual socket path (`$XDG_RUNTIME_DIR/.ydotool_socket`
for 1.0.4; verify 0.1.8 if it is ever supported).

## Package formats

| Format | Verdict |
| --- | --- |
| Wheel + `install.sh` | Recommended first. Works on both distros; no repo transfer; carries a wheelhouse. |
| Arch PKGBUILD/AUR | Recommended native path. All deps packaged; `python-installer`; post-install message for ydotool/group. |
| Ubuntu PPA/.deb | Feasible after the portable installer. `Depends: hyprland` resolves from `ppa:cppiber/hyprland`; ship a private venv/wheelhouse and a ydotool 1.0.4 backport for noble. |
| Snap/Flatpak/container | Not suitable: isolates AT-SPI, Hyprland, Wayland, and `/dev/uinput`. |

The MCP server is launched by the client over stdio. Packaging installs a
console script and a client config snippet; only `ydotoold` is a daemon.

## Stages

1. **Release artifact**: wheel, target wheelhouse, `install.sh`, checksums.
2. **Portable installer**: distro detection, host deps, venv, wrapper, client
   snippet, doctor.
3. **ydotool/uinput**: minimum-version check, 24.04 backport/source path, udev
   rule, user unit, access test.
4. **Arch native**: PKGBUILD/AUR, install message, package test on Omarchy.
5. **Ubuntu native**: PPA/.deb with private venv, Hyprland PPA dependency,
   ydotool backport; test on ws205.
6. **Docs/CI/release**: install-arch.md, install-ubuntu.md, packaging.md,
   troubleshooting, CI build/lint, live checks on both machines.

## Remaining tool work

Packaging exposes some tool gaps that should be fixed alongside it:

1. **ydotool version handling** — detect the binary version and either require
   >=1.0.4 with a clear doctor failure or add a 0.1.8 adapter for click/move.
2. **Doctor** — distro/version, Python venv/gi, `/dev/uinput` write access,
   actual group/ACL, ydotool version/socket/unit, Hyprland reachability, key
   source, MCP client config.
3. **Installer** — release artifact path, wheelhouse/offline mode, user vs
   system prefix, idempotence, no secrets, `--check`/`--dry-run`.
4. **Arch package** — PKGBUILD/AUR and a `desktop-mcp.install` message.
5. **Ubuntu package** — PPA/.deb, private venv, Hyprland PPA dependency,
   ydotool backport.
6. **CI** — unit tests, shellcheck, wheel build, `namcap`/`lintian`, live
   ws205/Omarchy checks.
7. **Tool features still open** — Quickshell/layer-surface goals, failed-goal
   cleanup of launched apps, live visual drag/scroll goals, event-driven waits,
   capture-on-change evidence, automatic AT-SPI/window mapping.

## Open decisions

1. On Ubuntu 24.04, prefer a **ydotool 1.0.4 backport** in the app PPA, a
   **source build** in the installer, or **require 26.04**?
2. Install **per-user** (`~/.local`) or **system-wide** (`/opt` + `/usr/local`)?
   Recommendation: per-user for the portable installer, system-wide for the
   packages.
3. Is **offline installation** required? If yes, ship target wheelhouses and
   checksums.
4. Should `--setup-uinput` run `sudo` and modify the udev rule/group, or only
   print the commands? Recommendation: explicit opt-in, never silent.
5. Should the Ubuntu PPA ship the app and a ydotool backport together, or keep
   them separate?

## Research record

Session evidence: `art_0006237f`; plan: `art_f1aa25f0`.
