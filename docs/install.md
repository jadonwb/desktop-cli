# Install desktop-mcp

`desktop-mcp` is one MCP server. Install it as a user, then point your MCP
client at the installed `desktop-mcp` command.

The supported path is the **release directory**: a wheel, an offline wheelhouse,
and `install.sh`. You do not need this git checkout on the target machine.

## Quick start

```sh
tar xzf desktop-mcp-<version>-release.tar.gz
cd desktop-mcp-<version>
./install.sh --dry-run
./install.sh --offline --setup-uinput
```

Then run the full doctor from the graphical session:

```sh
desktop-mcp-doctor
```

The first command prints every action. The second installs into
`~/.local/share/desktop-mcp`, writes wrappers to `~/.local/bin`, installs host
packages, sets up `/dev/uinput`, enables the ydotool user unit, and runs the
install-time doctor.

## What the installer does

| Step | Default |
| --- | --- |
| host packages | Arch: `pacman`; Ubuntu: `apt`; see below |
| Python venv | `~/.local/share/desktop-mcp/venv` with `--system-site-packages` |
| console scripts | `~/.local/bin/desktop-mcp`, `desktop-mcp-doctor`, `desktop-plan` |
| wheel | installed from the release directory; offline wheelhouse when present |
| `/dev/uinput` | only with `--setup-uinput` |
| ydotool unit | `systemctl --user enable --now ydotool.service` |
| doctor | install-time check with `--no-session` |

The installer is per-user by default. Use `--system` only for a system-wide
install under `/opt/desktop-mcp` and `/usr/local/bin`; it requires root.

## Sudo

The installer may run `sudo`, but `--dry-run` prints every command first. The
privileged actions are limited to:

| Action | Why |
| --- | --- |
| install host packages | AT-SPI, Hyprland tools, `grim`, `wtype`, ImageMagick, Python GI |
| write `/etc/udev/rules.d/80-uinput.rules` | let the user open `/dev/uinput` for pointer/scroll/drag |
| `udevadm control --reload-rules` and `udevadm trigger /dev/uinput` | apply the rule now |
| `usermod -aG <group> $USER` | only if the user is not in the group named by the rule; requires a re-login |

No sudo is needed for the venv, wrappers, user unit, or doctor. The installer
never stores a key.

### SSH installs

The installer is designed for a non-interactive SSH session. Run:

```sh
ssh ws205
sudo -v                    # cache the sudo password first if you prefer
cd /path/to/release
./install.sh --dry-run
./install.sh --offline --setup-uinput
```

`--yes` answers the installer's own prompts, not the sudo password prompt.
`systemctl --user` may need `XDG_RUNTIME_DIR`/`DBUS_SESSION_BUS_ADDRESS`; if it
fails over SSH, run the enable command from a terminal in the graphical session.

The install-time doctor skips session/Hyprland/AT-SPI desktop checks because
SSH has no Hyprland instance. Run the full doctor from a terminal inside the
Hyprland session.

## Host packages

**Arch / Omarchy**

```sh
sudo pacman -S --needed \
  python python-gobject at-spi2-core grim wtype ydotool \
  imagemagick libnotify
```

**Ubuntu 24.04 / 26.04**

```sh
sudo apt-get install -y \
  python3 python3-venv python3-gi gir1.2-atspi-2.0 at-spi2-core \
  grim wtype imagemagick libnotify-bin
```

Hyprland is a prerequisite on Ubuntu. This project assumes the existing
`ppa:cppiber/hyprland` installation; it does not add the PPA for you.

Ubuntu 24.04's `ydotool` is 0.1.8 and cannot do the pointer/scroll/drag calls
this tool uses. The release includes
`ydotool-backport/ydotool_1.0.4-3_amd64.deb`, and the installer installs it
automatically on 24.04. It is the official Ubuntu 26.04 binary; its only
dependencies are `libc6 (>= 2.34)` and `init-system-helpers (>= 1.52)`, which
noble satisfies (2.39 and 1.66).

To rebuild it against noble itself, without Docker:

```sh
sudo apt-get install -y build-essential cmake debhelper pkgconf scdoc dpkg-dev fakeroot
cd packaging/ydotool-backport   # or ydotool-backport/ in the release
./build.sh --native
```

`--docker` is available when Docker is accessible, but it is optional. Ubuntu
26.04 ships 1.0.4 and needs no backport.

## Python

The venv must see the system PyGObject/Atspi typelib. The installer discovers a
Python that can `import gi`, `require_version("Atspi", "2.0")`, and open the
typelib. It does not assume 3.12 or any specific version.

```sh
./install.sh --python /usr/bin/python3.12
```

A newer Python is supported only when PyGObject/Atspi is available for that
interpreter. `--system-site-packages` does not cross the C-extension ABI
boundary; the venv must be created from the interpreter that owns the system
PyGObject build.

The wheelhouse is selected by the venv's ABI (`cp312`, `cp314`, …). If the
matching wheelhouse is absent and `--offline` is set, the installer stops.

## Offline

The release contains:

```text
desktop_mcp-<version>-py3-none-any.whl
wheelhouse-cp312/        # Ubuntu 24.04 (Python 3.12)
wheelhouse-cp314/        # Arch / Ubuntu 26.04 (Python 3.14)
install.sh
SHA256SUMS
```

A wheelhouse is a directory of pre-downloaded wheels. The installer uses
`--no-index --find-links` and needs no PyPI access. Build a release with:

```sh
scripts/release.sh
```

## ydotool and uinput

`ydotool` 1.0.4 or newer is required for pointer/scroll/drag. It needs write
access to `/dev/uinput`:

```udev
KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"
```

`--setup-uinput` writes that rule, reloads udev, and enables the user unit. If
the user is not in the rule's group, it also runs `usermod`; a logout/login is
then required. The installer never pretends the current session has the new
group.

Check the result:

```sh
desktop-mcp-doctor
test -w /dev/uinput && echo writable
```

A future Python uinput backend can replace ydotool; it still needs `/dev/uinput`.
A Wayland virtual-pointer backend could remove `/dev/uinput` entirely. See
[packaging-plan.md](packaging-plan.md).

## MCP client

Point the client at the wrapper, not at a project checkout:

```jsonc
"desktop": {
  "type": "local",
  "command": ["/home/<user>/.local/bin/desktop-mcp"],
  "environment": {
    "TYPESAFE_API_KEY_COMMAND": "<your provider command>"
  }
}
```

The key provider is personal: `secret-tool`, `op read`, `pass`, or an env var.
The server never writes the key to the release or the repository.

## Verify

```sh
desktop-mcp-doctor --json
```

From the graphical session, the full doctor should show all required checks
green. From SSH, `desktop-mcp-doctor --no-session` checks the install without
requiring Hyprland.

## Upgrade

Install the new release over the same prefix:

```sh
./install.sh --offline --prefix ~/.local/share/desktop-mcp --bin-dir ~/.local/bin
```

The venv is reused and the wheel is replaced. Restart the MCP client afterward.

## Uninstall

```sh
rm -f ~/.local/bin/desktop-mcp ~/.local/bin/desktop-mcp-doctor ~/.local/bin/desktop-plan
rm -rf ~/.local/share/desktop-mcp
```

Remove the udev rule and the ydotool unit only if nothing else uses them.

## Troubleshooting

- **`no Python can import gi/Atspi`** — install `python3-gi` and
  `gir1.2-atspi-2.0` (Ubuntu) or `python-gobject` and `at-spi2-core` (Arch), or
  pass `--python` for an interpreter with PyGObject.
- **`/dev/uinput` is not writable** — rerun with `--setup-uinput`; if the group
  changed, log out and back in. Check `stat -c '%A %G' /dev/uinput`.
- **ydotool 0.1.8 on Ubuntu 24.04** — install the 1.0.4 backport. Keyboard and
  AT-SPI still work without it; pointer/scroll/drag do not.
- **`ydotool daemon` has no socket** — `systemctl --user enable --now
  ydotool.service` from the graphical session.
- **Full doctor fails only session checks over SSH** — expected; run it in the
  Hyprland session.
- **MCP client sees no tool** — check the command path, restart the client, and
  run `desktop-mcp-doctor`.

## `pipx` alternative

A prepared machine can use:

```sh
pipx install --system-site-packages desktop-mcp
```

This works only when the chosen Python already sees `gi`/Atspi and the host
packages, udev rule, and user unit exist. `pipx` does not install those, so the
release installer remains the supported path.
