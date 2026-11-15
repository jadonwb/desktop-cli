# Repository guidance

- The public surface is one MCP tool: `desktop`. Do not add one tool per
  backend. Add an operation or a target kind instead.
- Backend details belong in `src/desktop_mcp/backends/`. The model should not
  need to know whether AT-SPI, Hyprland, `wtype`, or Jev handled a request.
- Prefer semantic targets (`role`, `name`, `id`) before coordinates or vision.
- Keep `observe` compact and cheap. Never return the whole accessibility tree
  unless `include: ["tree"]` asks for it.
- Use accessibility for direct control/state access where available. Use the
  local screenshot loop for navigation and input where accessibility is absent.
- Never add arbitrary shell execution. `launch` takes an argv list.
- Return structured errors: `{"ok": false, "reason": "...", "message": "..."}`.
- Tests: `uv run pytest`.
- Lint: `uv run ruff check src tests` (once configured).
- Docs: `docs/desktop-tool.md` is the contract. Update it before changing the
  schema.

## Model workflow

- `desktop` is the only action surface. Do not add tools for individual
  backends or apps.
- For multi-step automation, write one Markdown mission and call `op=run`.
  Jev selects bounded actions locally. Use status/cancel/resume for lifecycle.
  Keep the calling model outside the action loop.
- Prefer `role` + `name` or a tree `id` when it identifies the relevant control.
  Ground visual input against fresh screenshots when semantic access is absent.
- Use `set_value` for sliders and scroll bars. Use `wait` conditions instead of
  sleeps. Use `force_pointer` for custom QML controls whose AT-SPI action does
  nothing.
- Hidden pages and invisible widgets are excluded from `observe` output; use
  navigation actions to reveal a page instead of asking for a full tree.
