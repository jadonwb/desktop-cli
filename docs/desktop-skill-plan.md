# Desktop skill migration

The primary workflow is now one Markdown mission through `op=run`. The caller
supplies ordered intent and observable outcomes; the local runtime discovers
controls and uses Jev to select actions. Each milestone may span several UI
actions or pages. The caller no longer needs exact hidden-page predicates or
backend-specific surfaces for ordinary tasks.

Updated after live synthetic navigation, toggling, scrolling, recording/frame
extraction and image-grounding tests:

- Server tool description and instructions.
- Project `AGENTS.md`, `opencode.jsonc` tester prompt and model playbook.
- User's `~/.config/opencode/skills/desktop/SKILL.md` and desktop section in
  `~/.config/opencode/AGENTS.md`.

Advanced `goal` retains explicit-predicate tests; `plan` retains fixed replay.
Terminal capture/commands and Neovim RPC are removed. The schema and
`docs/desktop-tool.md` are the contract. Keep instructions focused on mission
authoring, evidence inspection and lifecycle.
