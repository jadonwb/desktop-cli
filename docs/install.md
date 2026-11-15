# Installation

## Bundled wheel (recommended)

Install a wheel built for your Linux machine with the distro Python so its
PyGObject packages remain available:

```sh
pipx install --python /usr/bin/python3 --system-site-packages ./desktop_mcp-0.1.4-py3-none-linux_x86_64.whl
desktop-mcp doctor
```

The wheel includes the Rust input helper. Runtime installation needs pipx,
Hyprland, grim and wtype. System PyGObject/AT-SPI enables direct semantic controls
and measurements; the visual path can run without it. Video needs FFmpeg and
wf-recorder. A local recorder can be selected
with `DESKTOP_MCP_WF_RECORDER_BINARY=/absolute/path/to/wf-recorder`.
`desktop-mcp --isolated` starts a private headless test session.

These generic Linux wheels are local/release assets with build-host glibc
requirements. Cross-distribution compatibility remains unverified; public PyPI
distribution needs manylinux wheels and a unique project name. The current
`desktop-mcp` PyPI name belongs to another project. Install the explicit wheel.

## Development checkout

Install Python, uv, Rust/Cargo 1.86+, Wayland development headers, PyGObject/AT-SPI,
Hyprland, grim and wtype. Pillow creates contact sheets. A recorder
(`wf-recorder`) and FFmpeg support motion evidence.

Arch package names: `python python-gobject at-spi2-core grim wtype wayland rust
pkgconf wf-recorder ffmpeg`. Debian/Ubuntu equivalents include
`python3-venv python3-gi gir1.2-atspi-2.0 libwayland-dev pkg-config`;
install Rust/Cargo 1.86+ through rustup on older distributions.
Use the distro-supported Hyprland package. No uinput group or privileged input
daemon is required.

Older distributions (including Ubuntu 24.04) need a newer Rust toolchain through
rustup; their default Cargo cannot build the locked dependency set. Installers
check the toolchain and offline cache before changing the venv or launcher.
Install rustup as the desktop user before setup on these distributions. System
installs use that user's `~/.cargo/bin`, Cargo cache and Rustup home, with a
temporary user-owned native build directory. Release sources must be readable
by that user. Direct root installs use root's toolchain.
Native builds clear inherited toolchain/flag overrides and use `/tmp` for
target-user temporary output. Preflight checks source readability as that user.

Installer regression tests use synthetic tools to cover dry-run, legacy
manifests, target Rust selection, inherited build settings and early source
access failures. Actual `runuser` identity switching and root-owned binary
installation have not been exercised by this suite; Ubuntu system installation
remains an integration-test gap.

```sh
uv venv --system-site-packages .venv
uv sync --extra dev
cargo build --release --locked --manifest-path native/input/Cargo.toml
uv run desktop-mcp doctor
```

`scripts/setup.sh` automates dependency installation and the build. `--no-system`
skips package installation; `--with-optional` includes recording tools;
`--with-dev` installs tests; `--check` runs the doctor without changes.

## Release installer

`scripts/release.sh` builds the Python wheel, wheelhouses, native helper sources,
installer and checksums. It recreates the repository's generated `dist/` and
`build/release/` directories. Copy the release directory to the target:

```sh
./install.sh            # per-user
sudo ./install.sh       # system installation
./install.sh --dry-run  # inspect changes
```

The installer creates a venv with system site packages, installs the wheel,
builds the input companion locally and places it in the venv's `bin/`, writes
the launcher, and runs the doctor. Native sources need Cargo registry access
unless the target already has the locked dependencies cached. `--offline`
requires both a Python wheelhouse and cached Rust dependencies. `--skip-packages`
leaves host packages untouched. Source-only wheels require the helper to be
installed separately or selected with `DESKTOP_MCP_INPUT_BINARY`.

The installer preserves earlier installations. The separate uninstaller removes
only recognized installed content; legacy uinput rules are handled only when
their manifest records ownership and their content is unchanged. It leaves host
packages, credentials and group membership unchanged.

## Session and credentials

The server discovers Wayland, Hyprland and the user D-Bus session. For remote
installation checks, use `desktop-mcp doctor --no-session`; run the full doctor
from the graphical session afterward.

Supply `TYPESAFE_API_KEY` or `TYPESAFE_API_KEY_COMMAND` through the MCP client's
environment. The latter is a credential-provider argv string, executed without a
shell. `~/.config/desktop-mcp/config.json` also supports `typesafe_api_key` and
`typesafe_api_key_command` (an argv list). Keep secret-bearing files mode 0600.
The server reads credentials without printing them.
