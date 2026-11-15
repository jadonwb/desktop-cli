# Core and optional pieces

The retained public surface is one desktop tool: run/status/cancel/resume plus
observe/act/wait/find/screenshot. Markdown missions are the multi-step engine;
goal/plan and desktop-plan are removed, including their exclusive code/tests.

## Current core

- Python coordinator, MCP, Jev HTTP client and bounded mission execution.
- Hyprland window/session identity and owned Wayland pointer helper.
- AT-SPI/PyGObject for exact control state, direct text/value entry and explicit
  measurements; visual targeting covers inaccessible controls.
- grim for immediate screenshots and Pillow for local image processing.
- Explicit measurement and agent-owned UI verdict separation.

## Capability-specific

- Video: wf-recorder + FFmpeg/FFprobe for live and headless recording.
- Isolated session: private compositor, runtime and buses. Current startup needs
  a host Wayland session to bootstrap on a hidden, no-focus workspace, then
  removes its nested surface. Per-launch rules leave host configuration unchanged.
- Live interference detection: opt-in device monitoring; isolated synthetic
  tests do not need physical-device access.
- Source builds: Cargo/development libraries. Compatible wheel installs contain
  the helper and require no native build toolchain.

## Execution policy and remaining work

- Task authorization belongs in calling-agent instructions. The tool executes
  supplied missions without action-name authorization heuristics or tokens.
- Pillow supplies image processing and contact sheets.
- Pydantic has no direct application imports; MCP may still require it
  transitively. Removing its direct declaration would not necessarily remove it.
- The local recorder is installed at ~/.local/bin/wf-recorder.
- Fully independent headless startup, broad compositor compatibility and
  portable Linux wheel builds remain deployment work.
- Accessibility-independent execution uses bounded image-grounded input and
  before/after progress observations. See [mixed-execution.md](mixed-execution.md)
  for routing, measurements, restoration limits and the synthetic test fixture.
