# desktop-cli

Minimal CLI and agent skill for observing and driving native desktop apps on Hyprland.

Zero runtime Python dependencies. Thin wrappers over `hyprctl`, `grim`, `wtype`,
optional AT-SPI (`python-gobject`), a small Rust `zwlr_virtual_pointer_v1`
helper (`native/input`), and an optional isolated headless Hyprland sandbox.

## Commands

Every command prints compact JSON on stdout and exits non-zero on error.

```sh
desktop windows                          # open windows + active window
desktop monitors                         # monitors + logical geometry
desktop shot [SELECTOR] [-r X,Y,W,H]     # PNG at 1:1 logical pixels (-s to override)
desktop tree [SELECTOR] [--apps]         # visible AT-SPI controls with screen centers
desktop click [X Y] [-b right] [--double]
desktop move X Y
desktop drag X1 Y1 X2 Y2 [--ms 250]
desktop scroll up|down|left|right [N] [--at X Y]
desktop type "literal text"
desktop key ctrl+s Return
desktop focus SELECTOR
desktop close SELECTOR
desktop launch -- CMD [ARGS...]          # detached, no shell
desktop wait SELECTOR [--state exists|focused|gone] [--timeout 5]
desktop doctor                           # check tools and session env
```

### Headless sandbox

Run GUI tests on a private headless Hyprland compositor (private D-Bus, AT-SPI,
and empty `HOME`) without touching your windows or dotfiles:

```sh
desktop sandbox start
desktop -i launch -- my-app
desktop -i wait my-app
desktop -i shot
desktop -i click 420 180
desktop sandbox stop
```

Pass `--sandbox NAME` (or `DESKTOP_SANDBOX=NAME`) for named sandboxes.

## Install

Requirements: Python 3.11+, Rust/Cargo, Hyprland, `grim`, `wtype`;
`python-gobject` + `at-spi2-core` for `tree` and `sandbox`.

Install globally as a `uv` tool (builds and installs both `desktop` and `desktop-input` into `~/.local/bin`):

```sh
uv tool install --python /usr/bin/python3 git+https://github.com/jadonwb/desktop-cli.git
desktop doctor
```

Or editable from a local checkout:

```sh
uv tool install --python /usr/bin/python3 -e .
```

Copy or symlink `skills/desktop/SKILL.md` into your agent skills directory (e.g. `~/.agents/skills/desktop/SKILL.md`).

## Testing

```sh
uv run pytest
cargo test --locked --manifest-path native/input/Cargo.toml
```
