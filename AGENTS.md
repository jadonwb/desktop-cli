# Repository guidance

- Keep this repo tiny: pure stdlib Python CLI (`src/desktop/`), small Rust
  Wayland virtual-pointer helper (`native/input/`), and concise agent skill
  (`skills/desktop/SKILL.md`).
- Zero third-party Python runtime dependencies.
- Never run user-supplied commands through a shell; `launch` takes argv.
- All CLI commands print compact JSON (`{"ok": true, ...}` on stdout,
  `{"ok": false, "reason": "...", "message": "..."}` on stderr).
- When a feature is removed, remove it completely: code, tests, docs, scripts.

## Checking changes

- `uv run pytest`
- `cargo test --locked --manifest-path native/input/Cargo.toml`
