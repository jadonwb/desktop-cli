# Repository guidance

- The public surface is one MCP tool: `desktop`. Do not add one tool per
  backend. Add an operation or a target kind instead.
- Backend details belong in `src/desktop_mcp/backends/`. The model should not
  need to know whether AT-SPI, Hyprland, `wtype`, or Jev handled a request.
- Prefer semantic targets (`role`, `name`, `id`) before coordinates or vision.
- Keep `observe` compact and cheap. Never return the whole accessibility tree
  unless `include: ["tree"]` asks for it.
- Screenshots are for visual assertions and missing widgets, not navigation.
- Never add arbitrary shell execution. `launch` takes an argv list.
- Return structured errors: `{"ok": false, "reason": "...", "message": "..."}`.
- Tests: `uv run pytest`.
- Lint: `uv run ruff check src tests` (once configured).
- Docs: `docs/desktop-tool.md` is the contract. Update it before changing the
  schema.
