# desktop-mcp

One MCP tool for desktop automation and UI testing on Hyprland.

An agent writes a small Markdown mission once. The server observes the live UI,
offers executable actions to Jev, navigates and acts locally, and returns an
evidence bundle. The calling agent stays outside the action loop and judges
appearance, screen correctness and temporal behavior. Code verifies explicit
measurable assertions; Jev judges execution progress.

```text
App: dev.desktop_mcp.MissionFixture
Purpose: Test scrolling settings
Final state: Restore the original setting

1. Open Preferences and navigate to Scrolling settings.
   Expect: The Smooth scrolling check box is visible in scrolling preferences.
2. Disable Smooth scrolling.
   Assert: {"target":{"role":"check box","name":"Smooth scrolling"},"property":"checked","equals":false}
   Expect: Smooth scrolling is off.
3. Open Document and scroll down.
   Expect: The document moved down after wheel input.
   Record: scrolling-disabled
4. Return to Scrolling settings through Preferences.
   Expect: The Smooth scrolling check box is visible in scrolling preferences.
```

Send this as `desktop({op:"run", mission:"…"})`. Each milestone can require
several actions; callers describe outcomes without specifying AT-SPI roles or
coordinates. `Expect:` can be repeated for separate checks. Optional `Values:`
contains exact JSON input literals; `Launch:` contains explicit GUI argv.

## Architecture

- **Python coordinator:** mission parsing, scoped runs, process supervision,
  observations, Jev judgments, checks and evidence.
- **Rust input helper:** a persistent Wayland virtual-pointer connection for
  movement, clicks, drags and scrolling. It uses the compositor's advertised
  protocol and needs no ydotool daemon or `/dev/uinput` access.
- **Native media:** `wf-recorder` records requested
  segments; FFmpeg tools inspect and extract frames.
- **Accessibility:** AT-SPI supplies direct controls, values, hierarchy and state
  where available; relevant semantic actions take the fast path.
  `wtype` supplies keyboard input. Hyprland supplies window state and lifecycle.
- **Jev:** selects bounded actions and checks local progress using controls and
  before/after images. A complete screenshot/input path handles apps without
  accessibility. TypeSafe labels Images/Box prototype-grade. Exact input values,
  budgets and input delivery stay in code; callers judge Expect results.

See [mixed execution](docs/mixed-execution.md) for routing and verified fixtures.

Terminal capture, terminal command execution, tmux/WezTerm integration and Neovim
RPC have been removed. Browser DOM automation belongs in a browser tool.

## Development setup

Requirements: Python 3.11+, `uv`, Rust/Cargo 1.86+ (use rustup on older
distributions), Wayland development headers,
PyGObject/AT-SPI, Hyprland, `grim`, and `wtype`. Pillow makes contact sheets.
Recording additionally needs `wf-recorder`; `ffmpeg`
provides media inspection. Qt apps need `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1`, set
by the server for its launched apps.

```sh
uv venv --system-site-packages .venv
uv sync --extra dev
cargo build --release --locked --manifest-path native/input/Cargo.toml
uv run desktop-mcp doctor
uv run pytest
```

`scripts/setup.sh` installs host dependencies and builds the helper. Platform
wheels include the helper and install with
`pipx install --python /usr/bin/python3 --system-site-packages ./desktop_mcp-0.1.4-py3-none-linux_x86_64.whl`.
Use an explicit compatible wheel; the PyPI name belongs to a different project.
See [installation](docs/install.md) for host prerequisites and portability limits.

## Register the MCP server

```jsonc
{
  "mcp": {
    "servers": {
      "desktop": {
        "type": "local",
        "command": ["uv", "run", "--directory", "/path/to/desktop-mcp", "desktop-mcp"],
        "environment": {
          "TYPESAFE_API_KEY_COMMAND": "your-provider read typesafe"
        },
        "timeout": {"startup": 60000, "execution": 60000}
      }
    }
  }
}
```

Credentials resolve from `TYPESAFE_API_KEY`, desktop-mcp's config/legacy env file,
or a user-provided `TYPESAFE_API_KEY_COMMAND`. The provider runs without a shell;
its output is used only as the key. Keys never enter evidence or logs.

## Runs and evidence

The initial call waits up to 30 seconds. Longer missions return a `run_id`;
`status`, `cancel`, and `resume` operate on that run. Status requires no UI
decision-making. Resume preserves completed milestones and re-observes current
state. IDs belong to the current server process; evidence survives its exit.

Runs use an exclusive desktop lease and pause when focus leaves the target app.
Task authorization is governed by the calling agent’s instructions.
Requested setting restoration reports failures separately. Existing apps stay
open; apps explicitly launched by the mission are owned and cleaned up by it.

Evidence is stored under `$XDG_STATE_HOME/desktop-mcp/runs/<run_id>` (normally
`~/.local/state/desktop-mcp/runs/`):

```text
run.json             outcomes, checks, timing and restoration
events.jsonl         timestamped observations, decisions and actions
summary.md           reviewable milestone summary
contact-sheet.png    checkpoint overview
frames/              detailed checkpoint and failure images
recordings/          requested motion segments and recorder diagnostics
```

`status`/`ok` describe execution; `verification.status` separately reports
`passed`, `failed`, `needs_agent_verification`, or `not_evaluated`.
`Expect:` requests agent review with a result screenshot and requested temporal
evidence. `Assert:` JSON binds an exact control/property for deterministic code
verification. Jev supplies no UI test verdicts.
For example, a run may return `status: completed` and
`verification.status: needs_agent_verification`. Open
`verification.agent_checks[*].evidence` and report your own UI verdict.
Input delivery is recorded separately from observed effects. A toggled setting
and changed scroll position establish neither frame pacing nor smooth animation;
recordings retain the temporal evidence for review.

Jev receives relevant accessibility data and, when enabled, target screenshots.
Initial development tests use synthetic fixtures. Choose capture targets with
care when automating apps containing private data.

## Testing

```sh
uv run pytest
cargo test --locked --manifest-path native/input/Cargo.toml
uv run python scripts/mission_test.py
```

The live mission test announces itself, launches a synthetic reader through the
MCP, navigates nested settings, exercises scrolling in both modes, records it,
and checks an independent fixture event log. It requires Jev credentials and a
recording backend. All UI actions use the single `desktop` tool.

Markdown missions are the sole multi-step API. Use `Assert:` for measurable
results and `Expect:` for agent review. Primitives support one simple action
or diagnostics. The older `goal`/`plan` APIs and `desktop-plan` CLI are removed.
See [the tool contract](docs/desktop-tool.md).

## Current boundaries

- Native pointer support requires `zwlr_virtual_pointer_manager_v1` version 2.
- Cross-output drags currently return `action_not_supported`.
- Screen capture uses a visible region; overlapping windows can enter captures.
- Accessibility differs across toolkits; unnamed custom controls can use a
  `Target:` description and Jev's image grounding.
- No automatic generative planner runs inside the server.
