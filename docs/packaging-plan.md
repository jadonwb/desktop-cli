# Packaging and installation plan

Status: first packaged version installed on Omarchy and ws205; install UX is
one command.

## First packaged version

Implemented in this checkout:

- `scripts/release.sh` builds a wheel, `wheelhouse-cp312` and
  `wheelhouse-cp314`, `install.sh`, `SHA256SUMS`, and the ydotool backport
  under `dist/`.
- `scripts/install.sh` has no required flags. `sudo ./install.sh` is a system
  install (`/opt/desktop-mcp`, `/usr/local/bin/desktop-mcp`); `./install.sh` is
  a per-user install (`~/.local`). Both install host packages, the ydotool
  backport, the udev rule, and the user unit, then run the doctor as the target
  user. Optional flags: `--dry-run`, `--check`, `--skip-packages`,
  `--no-uinput`, `--offline`, `--python`, `--prefix`, `--bin-dir`.
- `desktop-mcp doctor` is a subcommand of the installed command, with
  `--no-session` for SSH checks and `--json` for automation. `--version`
  prints the version. The old `desktop-mcp-doctor` console script remains only
  inside the venv as a compatibility alias.
- The installer exposes one command, `desktop-mcp`. It never deletes a prior
  install; a shadowing per-user wrapper is reported. The install manifest records
  the wrapper, venv, and uniquely named udev rule; `uninstall.sh` removes only
  those items, and only when their content still matches. It does not remove
  `/dev/uinput` group membership.
- `packaging/PKGBUILD` and `packaging/desktop-mcp.install` are the Arch package
  template.
- `packaging/ydotool-backport/` contains the verified official Ubuntu 26.04
  ydotool 1.0.4 binary, its pinned source package, checksums, and a native noble
  rebuild script. The release includes the `.deb`; the installer installs it on
  24.04 automatically. Docker is optional, not required.
- `docs/install.md` is the target-machine guide, including SSH, sudo, offline,
  Python selection, ydotool/uinput, and troubleshooting.

Verified on Omarchy:

- installed from a **copied** `dist/` into a temporary per-user prefix and into
  a temporary system prefix, with no repository checkout;
- full doctor: 26/26; install-time doctor: 21/21;
- installed command exposes exactly one `desktop` tool and `observe` works;
- `desktop-mcp --version`, `desktop-mcp doctor`, and `desktop-mcp --help` work;
- `--check` passes; `--dry-run` creates nothing; `SHA256SUMS` verifies;
- 98 unit tests pass.

Verified on ws205 (Ubuntu 24.04.5):

- per-user 0.1.1 install: full doctor 26/26, ydotool 1.0.4-3 active,
  `/dev/uinput` writable, keyring provider works;
- one `desktop` tool, `observe` works.

Not yet verified:

- the 0.1.2 system install with `sudo` on ws205 and Omarchy (sudo requires a
  password; the copy-to-temp-prefix path is verified);
- `makepkg` build of the PKGBUILD (metadata validates; makedepends not
  installed here);
- the real udev write path (this machine's `/dev/uinput` is already writable);
- a native noble rebuild of ydotool (`build.sh --native`) and the optional
  Docker build.

## Goal and constraints

Install `desktop-mcp` on a second machine (`ws205`, Ubuntu 24.04.5 + Hyprland)
and on Omarchy/Arch from a versioned artifact, without transferring this
checkout as the installation method. Development stays in this repository.

The install must be reproducible, declare its host dependencies, set up
`ydotool`/`uinput` correctly, and prove itself with `desktop-mcp doctor`.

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

A **wheelhouse** is just a directory of pre-downloaded Python `.whl` files for
the package and all of its dependencies. It is not a server or a package
repository. The installer can then run:

```sh
pip install --no-index --find-links dist/wheelhouse desktop_mcp-<version>-py3-none-any.whl
```

That installs with no PyPI/network access. Build the wheel with `uv build`; fill
the wheelhouse with `pip download` for the target platform and Python. Example
for Ubuntu 24.04 (Python 3.12, x86_64):

```sh
python3 -m pip download --dest dist/wheelhouse \
  --only-binary=:all: --platform manylinux2014_x86_64 \
  --python-version 3.12 --implementation cp --abi cp312 \
  mcp pydantic 'httpx>=0.27'
```

Build separate wheelhouses for Python 3.12 (Ubuntu 24.04) and 3.14 (Ubuntu 26.04,
Arch) because `pydantic-core` is a compiled wheel. The wheelhouse is optional for
online installs; include it for offline and reproducible installs.

### Installer behavior

`install.sh` is idempotent and needs no flags. `sudo ./install.sh` is a system
install; `./install.sh` is per-user. Optional flags:

```text
--check            run the doctor only
--dry-run          print every planned action
--prefix DIR       install root (default /opt/desktop-mcp or ~/.local/share/desktop-mcp)
--bin-dir DIR      command directory (default /usr/local/bin or ~/.local/bin)
--python PATH      force a gi-capable interpreter
--offline          require dist/wheelhouse; do not use PyPI
--skip-packages    skip host package installation
--no-uinput        skip the udev rule and group setup
--with-dev         install test dependencies
```

It does:

- detect Arch, Ubuntu 24.04, and Ubuntu 26.04 from `/etc/os-release`;
- install host packages with the distro package manager (`--noconfirm`/`-y`);
- create a venv with `python3 -m venv --system-site-packages` so `gi`/Atspi is
  visible, then install the wheel and wheelhouse. `uv` is available on ws205
  through mise (`mise which uv` / the shim, currently 0.13.7), but it is not on
  the default non-interactive `PATH`; use `uv venv --system-site-packages` only
  when resolved, otherwise `python3 -m venv`. Do not make `uv` a package
  dependency, and do not use `uv tool install` because it has no
  `--system-site-packages`;
- write one `desktop-mcp` wrapper in the chosen bin directory;
- report, without deleting, a shadowing per-user wrapper and point at the
  separate `uninstall.sh`;
- print an OpenCode MCP snippet with `TYPESAFE_API_KEY_COMMAND`; never store a
  key;
- set up `ydotool`, `/dev/uinput`, and the user unit automatically, and add the
  target user to the device group only when needed;
- run `desktop-mcp doctor` as the target user and exit non-zero if a required
  check fails.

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

## Python interpreter and wheelhouse

Do not hardcode the interpreter version. The installer must:

1. Discover a Python that can import `gi`, require `Atspi` 2.0, and open the
   AT-SPI desktop. Test this, not just `python3 --version`.
2. Allow `--python PATH`; validate the same import/typelib check before creating
   anything.
3. Create the venv from that interpreter with `--system-site-packages`, so the
   venv sees the system PyGObject/Atspi and the AT-SPI D-Bus typelib.
4. Fail with a clear message if the chosen Python is newer than the system
   PyGObject build. A newer Python does not see a C extension built for the
   system Python; the user would need a matching PyGObject/Atspi build.
5. Install a wheelhouse matching the chosen interpreter ABI, or fetch from PyPI
   when online. `pydantic-core` is compiled, so a cp312 wheelhouse does not work
   in a cp313/cp314 venv.

The MCP client launches the venv's `desktop-mcp` console script, so the runtime
interpreter is fixed at install time; the user does not choose a different
Python at run time.

The system Python is the safe default on Ubuntu: `python3-gi` is built for it.
A newer Python is supported only when PyGObject/Atspi is available for that
interpreter. This is the main difference from a pure-Python MCP such as
`pdf-mcp`, which `pipx` can install without a system ABI dependency.

An alternate install path, once the host packages and udev rule exist, is:

```sh
pipx install --system-site-packages desktop-mcp
```

It is not the complete setup because `pipx` will not install `grim`, `wtype`,
Hyprland, ImageMagick, or the uinput rule. The installer remains the supported
path; `pipx` is a convenience for an already-prepared machine.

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

Decision: **backport ydotool 1.0.4 for Ubuntu 24.04 so it matches Arch**, and
require >=1.0.4 for full functionality. Do not silently degrade. The backport
belongs in the app PPA and is also used by the installer. A 0.1.8 adapter is
possible for click/move, but wheel and drag remain gaps; it should not be the
default promise.

### Pointer backend alternatives

ydotool is a large dependency for click/scroll/drag because it adds a package,
a daemon, a socket, and a version backport. Two alternatives are worth testing:

1. **Python uinput backend (`python-evdev`)** — recommended spike. The MCP
   server opens `/dev/uinput` and creates one virtual mouse with `EV_KEY`
   (`BTN_LEFT`, `BTN_RIGHT`, `BTN_MIDDLE`) and `EV_REL` (`REL_X`, `REL_Y`,
   `REL_WHEEL`, `REL_HWHEEL`). Absolute cursor moves continue to use
   `hyprctl dispatch movecursor`. This removes ydotool, `ydotoold`, the socket,
   and the version backport. It does **not** remove the udev/group step: the
   server still needs write access to `/dev/uinput`. `python-evdev` is packaged
   in Arch (`python-evdev` 2.0.0) and Ubuntu (`python3-evdev`); it can also be
   installed in the venv/wheelhouse.
2. **Wayland virtual pointer (`wlrctl` / `zwlr_virtual_pointer_v1`)** — no
   `/dev/uinput`, no root, no daemon. Hyprland implements the protocol and
   `wlrctl` supports click, move, and scroll. The gap is drag: `wlrctl` exposes
   only a complete click, not separate press/move/release, so drag needs a small
   helper. This is the most dependency-light long-term option, but it is more
   work than the Python uinput spike.

Keep the ydotool 1.0.4 backport as the known-working first release. Prototype
the Python uinput backend in parallel; if it passes on ws205, make it the
default pointer backend and keep ydotool as a fallback. Do not use `dotool` as
an alternative: it is another uinput wrapper with the same permission
requirement.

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

If the user is not in the group named by the rule, the installer runs `sudo
usermod -aG <group> $USER` and says a re-login is required. `--dry-run` prints
every privileged action first.

ws205 has the user in `input` and `/dev/uinput` is `root:input` 0660, so the
rule and membership are already satisfied there. Arch uses the `uinput` group,
which the installer reads from the device instead of hardcoding a name.

The client and daemon must agree on the socket. The doctor should check
`YDOTOOL_SOCKET` and the actual socket path (`$XDG_RUNTIME_DIR/.ydotool_socket`
for 1.0.4; verify 0.1.8 if it is ever supported).

### Privileged actions

The default is determined by the user: `./install.sh` installs per-user under
`~/.local`; `sudo ./install.sh` installs system-wide under `/opt/desktop-mcp`
and `/usr/local/bin`. Distro packages are always system installs.

`install.sh` may run `sudo`, but `--dry-run` prints every command first and the
docs explain why. The privileged actions are limited to:

| Action | Why |
| --- | --- |
| `apt-get install` / `pacman -S` host packages | AT-SPI, Hyprland tools, `grim`, `wtype`, ImageMagick, `python3-gi`; on Ubuntu, the ydotool 1.0.4 backport |
| write `/etc/udev/rules.d/99-desktop-mcp-uinput.rules` | let the user open `/dev/uinput` for pointer/scroll/drag |
| `udevadm control --reload-rules` + `udevadm trigger /dev/uinput` | apply the rule without a reboot |
| `usermod -aG input $USER` **only if** the user is not in the rule's group | group membership; requires a re-login. ws205 is already in `input`, so this is skipped |

The uninstaller removes the uniquely named udev rule only when the install
manifest says this install created it and its content still matches. It does not
remove group membership, because the user may have had that access before the
install.

No sudo is needed for the venv, wrapper, user unit, or the doctor. The installer
never stores a key. The user unit is enabled with `systemctl --user enable
--now ydotool.service`; the `--system`/package cases use the distro-shipped
unit.

The group step is the only one that cannot take effect in the current session.
The installer prints that explicitly, and the doctor keeps failing until the
user logs back in and `/dev/uinput` is writable.

## Long-term dependency reduction

The tool should converge toward fewer host dependencies, but each step has a
different cost:

| Dependency | Now | Possible reduction |
| --- | --- | --- |
| `ydotool` + `ydotoold` + socket | pointer click/scroll/drag | Python `uinput` backend removes ydotool/daemon/socket/version; still needs `/dev/uinput` |
| `/dev/uinput` + udev rule | required by ydotool/uinput | Wayland virtual-pointer removes it entirely; `wlrctl` covers click/move/scroll, drag needs a small press/move/release helper |
| `hyprctl` | window list/focus/move/resize/cursor warp | Hyprland Unix socket can be spoken directly from Python; later |
| `grim` | screenshots | `wlr-screencopy` protocol client; later |
| `wtype` | keyboard | virtual-keyboard protocol client; later |
| PyGObject/Atspi | accessibility tree and actions | AT-SPI over D-Bus with `dbus-next`; removes the system C-extension/ABI coupling, but is a substantial rewrite |

Important limit: **Hyprland IPC is window-level control plus cursor warp. It
cannot click inside an application, scroll a widget, or drag content.** Those
need `uinput` or the virtual-pointer protocol.

Recommended order:

1. ydotool 1.0.4 backport for the first Ubuntu install.
2. Python `uinput` backend spike; if it passes, ydotool becomes a fallback.
3. Wayland virtual-pointer spike for click/move/scroll; add a drag helper if it
   is small enough. If it passes, remove `/dev/uinput` entirely.
4. Only then consider AT-SPI over D-Bus, Hyprland-socket Python, and protocol
   clients for `grim`/`wtype`. Those are larger rewrites, not packaging work.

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
3. **ydotool/uinput**: ydotool 1.0.4 backport for noble, minimum-version check,
   udev rule, user unit, access test. Prototype the Python uinput backend in
   parallel; if it works, make it the default and keep ydotool as a fallback.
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
   system prefix, idempotence, no secrets, `--check`/`--dry-run`, discovery of a
   `gi`-capable Python and an ABI-matched wheelhouse.
4. **Arch package** — PKGBUILD/AUR and a `desktop-mcp.install` message.
5. **Ubuntu package** — PPA/.deb, private venv, Hyprland PPA dependency,
   ydotool backport.
6. **CI** — unit tests, shellcheck, wheel build, `namcap`/`lintian`, live
   ws205/Omarchy checks.
7. **Pointer backend spike** — Python `uinput` (`python-evdev`) for
   click/scroll/drag; then Wayland virtual-pointer for a no-`/dev/uinput` path.
   Keep ydotool as the fallback.
8. **Tool features still open** — Quickshell/layer-surface goals, failed-goal
   cleanup of launched apps, live visual drag/scroll goals, event-driven waits,
   capture-on-change evidence, automatic AT-SPI/window mapping.

## Decisions and open questions

Settled:

- Ubuntu 24.04 gets a **ydotool 1.0.4 backport** matching Arch.
- The installer is **per-user**; distro packages are **system** installs.
- The installer **may run sudo**, with `--dry-run`, exact command output, and
  docs explaining each privileged action. The group step is skipped when the
  user already has access and is never silent.
- **Offline installation is supported**: ship the target wheelhouse and
  checksums.
- **Never hardcode Python.** The installer discovers a `gi`-capable Python,
  creates the venv from it, and uses an ABI-matched wheelhouse. A newer Python
  is supported only when PyGObject/Atspi is available for that interpreter.

Open:

1. Should the Ubuntu PPA ship the app and the ydotool 1.0.4 backport together,
   or keep the backport in a separate PPA? Recommendation: together, so one
   dependency chain is installable.
2. Should the **Python uinput backend** spike happen before the first ws205
   install or after? Recommendation: after the backport path works, then make
   it the default if it passes. That keeps the first install low-risk and may
   remove ydotool later.
3. Does the first release need Ubuntu 26.04 support, or is 24.04 the only
   target? Recommendation: 24.04 first, 26.04 once the installer is proven.

## Research record

Session evidence: `art_0006237f`; plan: `art_f1aa25f0`.
