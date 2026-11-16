# Repository guidance

- The public surface is one MCP tool, `desktop`. Add an operation or field,
  never a second tool. Backend details stay in `src/desktop_mcp/backends/`.
- `docs/desktop-tool.md` is the contract. Update it with any schema change.
- Jev chooses among options code builds; it never produces text, keys or
  commands. Exact inputs come from the mission (`Values:`, quoted literals,
  `Press:`).
- Decision thresholds live only in `src/desktop_mcp/decide.py`. Record every
  tuning value or design decision change, with its evidence, in
  `docs/decisions.md`.
- Never run commands through a shell. `Launch:` and `launch` take an argv list;
  a terminal running a program is a valid app under test.
- Errors are `{"ok": false, "reason": "...", "message": "..."}`.
- When a feature is removed, remove it completely: code, tests, docs, scripts.
  No "X was removed" notes, rejection shims or tests that assert absence.

## Checking changes

- `uv run pytest` for unit tests.
- A change to questions or decision rules: run `scripts/replay.py` on saved
  runs first, then `scripts/eval.py -n 3` and compare with the last results.
- Open the produced `summary.md` and `contact-sheet.png` after a change; noisy
  summaries and unhelpful frames are bugs.
