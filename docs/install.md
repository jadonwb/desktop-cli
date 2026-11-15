# Installation

## Requirements

- Hyprland 0.56 or newer. Isolated mode uses its Lua config, `hyprctl eval` and
  the headless `FALLBACK` output; 0.57.1 is tested.
- grim and wtype.
- PyGObject with AT-SPI from the distribution, and `at-spi2-registryd`
  (at-spi2-core). Install Python environments with system site packages so
  PyGObject is visible; it is not installed from PyPI.
- Optional: wf-recorder and FFmpeg for `Record:`.
- Building from source: Rust/Cargo 1.86+ and Wayland development headers.

Arch: `python python-gobject at-spi2-core grim wtype wayland rust pkgconf wf-recorder ffmpeg`.
Debian/Ubuntu: `python3-venv python3-gi gir1.2-atspi-2.0 at-spi2-core grim wtype
libwayland-dev pkg-config wf-recorder ffmpeg`, with Rust from rustup.

`desktop-mcp doctor` checks all of this. Use `--no-session` over SSH, then run
it again from the graphical session.

## Development checkout

```sh
uv venv --system-site-packages .venv
uv sync --extra dev
cargo build --release --locked --manifest-path native/input/Cargo.toml
uv run desktop-mcp doctor
```

`scripts/setup.sh` installs the host packages and does the same steps.

## Wheel

The platform wheel contains the Rust input helper. Install it with the
distribution's Python:

```sh
pipx install --python /usr/bin/python3 --system-site-packages ./desktop_mcp-*-linux_x86_64.whl
desktop-mcp doctor
```

Wheels carry the build machine's glibc requirement; build on the target
distribution. After a Python minor-version upgrade, reinstall so PyGObject
matches again.

## Release installer

`scripts/release.sh` builds a release folder with the wheel, wheelhouse, helper
sources and installer. On the target:

```sh
./install.sh             # per-user, ~/.local
sudo ./install.sh        # system, /opt and /usr/local/bin
./install.sh --dry-run   # show what would change
./uninstall.sh           # remove what install.sh created
```

The installer builds the input helper locally (`--offline` needs cached Cargo
dependencies) and leaves earlier installs in place.

## Credentials

Set `TYPESAFE_API_KEY` or `TYPESAFE_API_KEY_COMMAND` (argv, run without a shell)
in the MCP client's environment, or `typesafe_api_key` /
`typesafe_api_key_command` in `~/.config/desktop-mcp/config.json` (mode 0600).
