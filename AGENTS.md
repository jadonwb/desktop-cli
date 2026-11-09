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

## Model workflow

- `desktop` is the only action surface. Do not add tools for individual
  backends or apps.
- The intended loop is: one `observe`, then one Code Mode `execute` block
  calling `desktop` several times for the act, wait, and final observe steps.
  Avoid one model round trip per click.
- Prefer `role` + `name` or a tree `id` over coordinates. Use `description`
  only when the tree has no match.
- Use `set_value` for sliders and scroll bars. Use `wait` conditions instead of
  sleeps. Use `force_pointer` for custom QML controls whose AT-SPI action does
  nothing.
- Hidden pages and invisible widgets are excluded from `observe` output; use
  navigation actions to reveal a page instead of asking for a full tree.
