# desktop-mcp

Automated UI testing on Hyprland, as one MCP tool.

An agent plans a test as a short Markdown mission. The server runs it locally:
code builds the possible actions from the UI, Jev (TypeSafe's fast decision
model) picks the next one, and code acts, measures and records. The agent gets
back a Scrawl-style evidence bundle and judges what it sees.

```text
App: dev.desktop_mcp.MissionFixture
Purpose: Smooth scrolling setting

1. Open Preferences and navigate to Scrolling settings.
   Expect: The Smooth scrolling check box is visible.
2. Disable Smooth scrolling.
   Assert: {"target":{"role":"check box","name":"Smooth scrolling"},"property":"checked","equals":false}
3. Open Document and scroll down.
   Expect: The document has moved down.
   Record: scrolling-off
```

Send it as `desktop({op: "run", mission: "…"})`. The contract, grammar and
result format are in [docs/desktop-tool.md](docs/desktop-tool.md).

## Pieces

- **Python server**: mission parsing, the run loop, AT-SPI observation, evidence.
- **Jev**: one question batch per step (`src/desktop_mcp/decide.py`).
- **Rust input helper** (`native/input`): a Wayland virtual pointer for clicks,
  drags and scrolling. `wtype` types keys and text.
- **grim** for screenshots; **wf-recorder** and **FFmpeg** for `Record:`.
- **Isolation**: `desktop-mcp --isolated` runs everything on a private headless
  Hyprland session.

## Setup

Requirements: Python 3.11+, uv, Rust/Cargo, Wayland headers, PyGObject with
AT-SPI, Hyprland, grim, wtype; wf-recorder and FFmpeg for recordings. The venv
needs system site packages so PyGObject is visible.

```sh
uv venv --system-site-packages .venv
uv sync --extra dev
cargo build --release --locked --manifest-path native/input/Cargo.toml
uv run desktop-mcp doctor
```

Register it with your MCP client:

```jsonc
"desktop": {
  "type": "local",
  "command": ["uv", "run", "--directory", "/path/to/desktop-mcp", "desktop-mcp"],
  "environment": {"TYPESAFE_API_KEY_COMMAND": "your-secret-tool lookup typesafe"}
}
```

Installed packages are covered in [docs/install.md](docs/install.md).

## Testing

```sh
uv run pytest                                   # unit tests, no desktop needed
uv run python scripts/eval.py -n 3              # fixture missions in isolated sessions
uv run python scripts/replay.py RUN_DIR         # re-ask a run's saved decisions
```

`eval.py` reports pass rate, run time, actions and Jev calls per fixture
variant (accessible app, custom canvas, no accessibility, absent target, and
Neovim in foot with `scripts/fixtures/nvim/init.lua`); each pass is confirmed by the fixture's own event log. Use `replay.py`
to try a question change against real captures before a live eval.
