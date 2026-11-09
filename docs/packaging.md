# Packaging and setup

`desktop-mcp` ships as one Python package with one MCP tool. The package owns
the Python code and its pure-Python dependencies. The host owns the desktop
session: Hyprland, AT-SPI, Wayland, the input daemon, and the capture tool.

That split is deliberate. A fully static binary would have to bundle
PyGObject/AT-SPI, a D-Bus session, the Hyprland socket, and Wayland client
libraries. Those are ABI- and session-bound; bundling them produces a fragile
artifact. The supported shape is a wheel plus a declared host dependency set,
with `desktop-mcp doctor` proving the install.

## Runtime matrix

| Need | Package | Bundled? |
| --- | --- | --- |
| Python 3.11+ | `python` | host |
| MCP server, Pydantic, HTTP | `mcp`, `pydantic`, `httpx` | wheel |
| Accessibility tree and actions | `python-gobject`, `at-spi2-core` | host (GI ABI) |
| Window list, focus, close, launch | `hyprland` (`hyprctl`) | host |
| Keyboard | `wtype` | host |
| Pointer, wheel, drag | `ydotool` + user daemon | host |
| Screenshots | `grim` | host |
| Jev image resize | `imagemagick` (`magick`/`convert`) | host, optional |
| Terminal text | `wezterm` or `tmux` | host, optional |
| Neovim RPC | `nvim` | host, optional |
| Desktop notifications | `libnotify` (`notify-send`) | host, optional |
| Credential provider | any executable | user's choice |

`desktop-mcp doctor` is the contract: it checks every row it can observe and
prints the exact fix for a missing one. `--json` is for CI and installers.

## Install from the repository

```sh
git clone <repo> desktop-mcp
cd desktop-mcp
scripts/setup.sh
```

`scripts/setup.sh`:

- installs the host packages for pacman, apt, or dnf,
- creates `.venv` with `--system-site-packages` so `gi`/Atspi is importable,
- runs `uv sync`,
- enables the `ydotool` user unit and warns about the `input` group,
- runs the doctor,
- prints the credential options without storing a key.

Use `scripts/setup.sh --check` on a machine that is already installed. Use
`--no-system` when the host packages are managed elsewhere.

## Manual install

```sh
uv venv --system-site-packages .venv
uv sync
.venv/bin/desktop-mcp doctor
.venv/bin/desktop-mcp
```

The `--system-site-packages` flag is required for `gi`. If `uv sync` recreates
the venv, verify with `.venv/bin/python -c 'import gi'`; recreate it with the
flag if that import fails.

## Arch package (recommended for Omarchy)

A package should declare the host dependencies and install the wheel into
`/usr/lib/desktop-mcp`, with wrappers in `/usr/bin`:

```bash
depends=(
  python
  python-gobject
  at-spi2-core
  hyprland
  grim
  wtype
  ydotool
  imagemagick
)
optdepends=(
  'wezterm: terminal text capture'
  'tmux: terminal text capture fallback'
  'neovim: action=rpc'
  'libnotify: test announcements'
)
```

The package must not depend on `secret-tool`, 1Password, or any specific
credential provider. Those are user choices. The wrapper should exec the
installed console script so `desktop-mcp` is on `PATH`; `doctor` is a
subcommand of that one command.

Python dependencies that are not in the distribution repositories can be
vendored into the package's private site directory or declared as AUR
dependencies. Do not install into the system Python's site-packages.

## Other distributions

The same split applies: install the Python package into an isolated environment
with system site packages, then install the host packages from the table. The
doctor is the acceptance test.

## Fully bundled binaries

Not recommended today. PyInstaller and zipapp cannot reliably bundle PyGObject,
the AT-SPI typelib, the D-Bus session, or the Hyprland/Wayland client stack.
A static binary would still need the user's session bus and compositor socket.
Revisit only if AT-SPI gains a self-contained client library.

## Credentials

The tool is provider-agnostic. It resolves a key in this order:

1. `TYPESAFE_API_KEY` environment variable.
2. `typesafe_api_key` in `~/.config/desktop-mcp/config.json` (mode 0600).
3. `TYPESAFE_API_KEY` in the legacy `~/.config/desktop-mcp/env`.
4. `TYPESAFE_API_KEY_COMMAND` / `typesafe_api_key_command`, an argv list run
   without a shell; only stdout is used and stderr is discarded.

Examples:

```jsonc
{"typesafe_api_key_command": ["secret-tool", "lookup", "service", "my-service", "key", "my-account"]}
```

```jsonc
{"typesafe_api_key_command": ["op", "read", "op://vault/item/field"]}
```

```jsonc
{"typesafe_api_key_command": ["pass", "show", "typesafe"]}
```

Keep the provider in the MCP client environment or the user's config. The
repository, tests, and release artifacts must not contain a real key or a
personal secret reference.

## Release checks

- `uv run pytest`
- `uv run desktop-mcp doctor --json`
- `scripts/setup.sh --check`
- `uv run python scripts/workbench_test.py` (deterministic executor contract)
- `uv run python scripts/goal_test.py --chooser heuristic` (offline decider)
- With a key: `uv run python scripts/goal_test.py --chooser jev`

## Open work

- Add a CI matrix for the doctor on Arch, Debian, and Fedora containers.
- Publish the wheel and a signed AUR package.
- Add a `--version` output shared by the server, doctor, and plan CLI.
- Decide whether `desktop-plan` should install as a separate package or stay a
  console script.
