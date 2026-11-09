# Install desktop-mcp

`desktop-mcp` is one MCP server. Install it once; your MCP client then runs the
`desktop-mcp` command that is already on PATH.

The release directory contains the wheel, an offline wheelhouse, the installer,
and the ydotool 1.0.4 backport. You do not need this git checkout on the target
machine.

## One command

```sh
tar xzf desktop-mcp-<version>-release.tar.gz
cd desktop-mcp-<version>
sudo ./install.sh
```

That is a system install:

```text
/usr/local/bin/desktop-mcp          command on PATH
/opt/desktop-mcp/venv               private Python environment
```

`sudo ./install.sh` also installs host packages, the ydotool backport, applies
the `/dev/uinput` udev rule, enables the ydotool user service, and runs the
doctor as your user.

For a per-user install without sudo:

```sh
./install.sh
```

It writes `~/.local/bin/desktop-mcp` and `~/.local/share/desktop-mcp/venv`.

### A prior install

The installer never deletes a prior install. If an earlier per-user
`~/.local/bin/desktop-mcp` shadows the system command, it prints a warning with
the exact path. Remove an old install by hand; it is not the installer's or this
release's uninstaller's job.

`uninstall.sh` from this release matches only the install this release created.
The installer writes a small manifest at
`<prefix>/.desktop-mcp-install` with the version, prefix, and command path.
The uninstaller refuses to run when the manifest is missing or names a different
version.

```sh
./uninstall.sh             # remove this release's per-user install
sudo ./uninstall.sh        # remove this release's system install
```

It removes only the wrapper it wrote and the venv it created, after checking the
exact wrapper contents and the venv's console script. Host packages,
`/dev/uinput`, group membership, the ydotool service, and credentials are left
alone.
The command is the same in both modes, and so is the MCP configuration:

```jsonc
"desktop": {
  "type": "local",
  "command": ["desktop-mcp"],
  "environment": {
    "TYPESAFE_API_KEY_COMMAND": "<your provider command>"
  }
}
```

## What the installer does

| Step | Default |
| --- | --- |
| mode | root = system (`/opt`, `/usr/local/bin`); user = per-user (`~/.local`) |
| host packages | `pacman` on Arch; `apt` on Ubuntu |
| ydotool | installs the bundled 1.0.4 backport on Ubuntu 24.04 |
| Python venv | `--system-site-packages`, owned by the install |
| command | one wrapper, `desktop-mcp` |
| `/dev/uinput` | writes the udev rule, reloads udev, adds the user to the group |
| ydotool unit | `systemctl --user enable --now ydotool.service` |
| doctor | runs automatically as the target user |

The installer has no prompts. `--dry-run` prints every command and changes
nothing. `--check` runs the doctor of an existing install.

## Sudo

A system install runs these privileged actions:

| Action | Why |
| --- | --- |
| install host packages | AT-SPI, Hyprland tools, `grim`, `wtype`, ImageMagick, Python GI |
| install the ydotool backport | pointer, scroll, and drag on Ubuntu 24.04 |
| write `/etc/udev/rules.d/80-uinput.rules` | let the user open `/dev/uinput` |
| `udevadm control --reload-rules`, `udevadm trigger /dev/uinput` | apply the rule now |
| `usermod -aG <group> <user>` | only when the user is not in the group; needs a re-login |

The venv, the command wrapper, the user unit, and the doctor do not need root.
The installer never stores a key.

### SSH

The installer works over SSH. The only interactive step is the sudo password:

```sh
ssh ws205
cd /path/to/release
sudo ./install.sh
```

The installer runs the doctor as the invoking user with the session environment
it can discover. If there is no Hyprland session, it uses `--no-session`
automatically. Run `desktop-mcp doctor` later from a terminal inside the
graphical session for the full check.

## Host packages

**Arch / Omarchy**

```sh
sudo pacman -S --needed --noconfirm \
  python python-gobject at-spi2-core grim wtype ydotool \
  imagemagick libnotify
```

**Ubuntu 24.04 / 26.04**

```sh
sudo apt-get install -y --no-install-recommends \
  python3 python3-venv python3-gi gir1.2-atspi-2.0 at-spi2-core \
  grim wtype imagemagick libnotify-bin
```

Hyprland is a prerequisite on Ubuntu. This project assumes an existing
`ppa:cppiber/hyprland` installation; it does not add the PPA for you.

Ubuntu 24.04 ships ydotool 0.1.8, which cannot do the pointer, scroll, and drag
calls this tool uses. The release includes
`ydotool-backport/ydotool_1.0.4-3_amd64.deb`; the installer installs it
automatically. It is the official Ubuntu 26.04 binary, and its only dependencies
are `libc6 (>= 2.34)` and `init-system-helpers (>= 1.52)`, which noble satisfies
(2.39 and 1.66). Ubuntu 26.04 ships 1.0.4 and needs no backport.

To rebuild it against noble itself, without Docker:

```sh
sudo apt-get install -y build-essential cmake debhelper pkgconf scdoc dpkg-dev fakeroot
cd packaging/ydotool-backport   # or ydotool-backport/ in the release
./build.sh --native
```

`--docker` is available when Docker is accessible, but it is optional.

## Python

The venv must see the system PyGObject/Atspi typelib. The installer discovers a
Python that can `import gi`, `require_version("Atspi", "2.0")`, and open the
typelib. It does not assume 3.12 or any specific version.

```sh
sudo ./install.sh --python /usr/bin/python3.12
```

A newer Python is supported only when PyGObject/Atspi is available for that
interpreter. `--system-site-packages` does not cross the C-extension ABI
boundary; the venv must be created from the interpreter that owns the system
PyGObject build.

The wheelhouse is selected by the venv ABI (`cp312`, `cp314`, ...). If the
matching wheelhouse is absent and `--offline` is set, the installer stops.

## Offline

The release contains:

```text
desktop_mcp-<version>-py3-none-any.whl
wheelhouse-cp312/        # Ubuntu 24.04 (Python 3.12)
wheelhouse-cp314/        # Arch / Ubuntu 26.04 (Python 3.14)
ydotool-backport/
install.sh
SHA256SUMS
```

The installer uses the matching wheelhouse with `--no-index --find-links`, so a
normal install needs no PyPI access. Build a release with:

```sh
scripts/release.sh
```

## ydotool and uinput

`ydotool` 1.0.4 or newer is required for pointer, scroll, and drag. It needs
write access to `/dev/uinput`:

```udev
KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"
```

The installer writes that rule with the group that currently owns
`/dev/uinput` (`uinput` on Arch, `input` on Ubuntu), reloads udev, and adds the
target user to the group only when needed. A group change needs a logout/login;
the installer says so and does not pretend the current session has the new
group.

Check the result:

```sh
desktop-mcp doctor
test -w /dev/uinput && echo writable
```

A future Python uinput backend can replace ydotool; it still needs `/dev/uinput`.
A Wayland virtual-pointer backend could remove `/dev/uinput` entirely. See
[packaging-plan.md](packaging-plan.md).

## Verify

```sh
desktop-mcp --version
desktop-mcp doctor
desktop-mcp doctor --json
```

`doctor` is the project's diagnostic command, in the same spirit as
`docker info` or `npm doctor`: it checks dependencies, the session, the
ydotool daemon, `/dev/uinput`, credentials, and config permissions. It prints a
fix for anything missing and exits non-zero only when a required check fails.

From the graphical session, the full doctor should be green. From SSH,
`desktop-mcp doctor --no-session` checks the install without requiring
Hyprland.

## Upgrade

Install the new release with the same mode:

```sh
sudo ./install.sh          # system
./install.sh               # per-user
```

The venv is reused and the wheel is replaced. Restart the MCP client afterward.

## Uninstall

Use the uninstaller from the same release that created the install. It reads
`<prefix>/.desktop-mcp-install` and refuses to touch an install with a different
version or a missing manifest. Older installs are removed by hand.

```sh
./uninstall.sh             # per-user
sudo ./uninstall.sh        # system
```

It removes only the wrapper with the exact two-line form the installer writes
and a venv containing the package's console script. `--dry-run` prints the
actions first.

Host packages, `/etc/udev/rules.d/80-uinput.rules`, group membership, the ydotool
user unit, and credentials are left alone. Remove those by hand only if nothing
else uses them.

## Troubleshooting

- **`no Python can import gi/Atspi`** — install `python3-gi` and
  `gir1.2-atspi-2.0` (Ubuntu) or `python-gobject` and `at-spi2-core` (Arch), or
  pass `--python` for an interpreter with PyGObject.
- **`/dev/uinput` is not writable** — run `sudo ./install.sh` again; it applies
  the rule and group membership. If the group changed, log out and back in.
  Check `stat -c '%A %G' /dev/uinput`.
- **ydotool 0.1.8 on Ubuntu 24.04** — the installer replaces it with the
  bundled 1.0.4 backport. Keyboard and AT-SPI work without it; pointer, scroll,
  and drag do not.
- **`ydotool daemon` has no socket** — `systemctl --user enable --now
  ydotool.service` from the graphical session.
- **Full doctor fails only session checks over SSH** — expected; run
  `desktop-mcp doctor` in the Hyprland session.
- **MCP client sees no tool** — `command -v desktop-mcp`, restart the client,
  then run `desktop-mcp doctor`.

## `pipx` alternative

A prepared machine can use:

```sh
pipx install --system-site-packages desktop-mcp
```

This works only when the chosen Python already sees `gi`/Atspi and the host
packages, udev rule, and user unit exist. `pipx` does not install those, so the
release installer remains the supported path.
