# Goal direction pickup: direct launch and Jev tool calls

Date: 2026-11-09
Status: research only; no implementation yet.

## Why this exists

A zenity goal launched the app twice. The launch objective specified the exact
app and arguments, but the runner still asked Jev to choose the launch
candidate. The first launch's predicate did not hold in time, so Jev chose the
same candidate again. Trace: two `Launch "zenity"` actions (PIDs 63830 and
63865), the first with `objective_done: false`.

## Current behavior

- `surface: "launch"` adds exactly one launch candidate
  (`src/desktop_mcp/policy.py:464-476`), but `run_goal` still calls
  `chooser.choose(...)` for it (`src/desktop_mcp/policy.py:1431`). The server
  does not execute a fully specified launch directly.
- `auto` does not expose launch candidates. The launch candidate is gated on
  `surface == "launch"`, so Jev cannot choose to launch an app as part of a
  broader objective.
- Every objective requires `instruction` and `success`
  (`src/desktop_mcp/schema.py:200`). Omitting `objectives` returns
  `needs_objectives` with an observation (`src/desktop_mcp/ops.py:774-790`).
  The calling agent is the planner; the server does not plan a free-form task
  (`docs/desktop-skill-plan.md:112-116`).
- Jev's output is a `choice` over pre-built `{key,label}` candidates
  (`src/desktop_mcp/backends/jev.py:159-224`). The harness owns the action
  space. Jev cannot return an arbitrary action or text. The repo uses `choice`,
  `noul`, and `box`; there is no tool-call or arbitrary-JSON decision type.
  `docs/desktop-tool.md:251-254` states "Jev ... never calls a tool".

## Desired direction (from discussion)

1. When the goal supplies the exact app and arguments, the server should launch
   it directly, then verify. Jev should not have to choose a launch that is
   already fully specified.
2. Jev may still choose to launch an app when launching is part of a broader
   goal.
3. The goal schema should accept a natural task description and let Jev take
   action on textual data through proper tool calls, for example:
   "Open the app named X and change the notification settings to Y."
   The decision output should be a tool call, not a choice among a pre-built
   list.

## Feasibility

Small, directly addresses the duplicate:

- In `run_goal`, detect a fully specified `surface: "launch"` objective and
  execute `ops.act({"action": "launch", ...})` directly, skipping
  `chooser.choose`.
- Add launch candidates under `auto` when the objective supplies a launch.

Larger, matches the free-form task:

- Add a `task` mode and a structured Jev output: `click`, `type`, `key`,
  `launch`, `wait`, `done` (or similar), with the server executing and
  verifying each step.
- Needs a new decision contract and dispatcher, plus a stopping/verification
  rule. The current `choice`/`noul`/`box` interface cannot express it.
- Check whether TypeSafe can return a structured tool call. If not, keep
  encoding actions as candidates and let Jev choose among them.

## Next steps

1. Decide: minimal launch fix only, or the larger task/tool-call mode.
2. Implement the direct-launch fast path and add a regression test using the
   zenity duplicate.
3. Add launch candidates under `auto`.
4. If going larger: define the tool-call schema, verify the TypeSafe output
   type, add the `task` mode, and test with a small GUI task.

## References

- `src/desktop_mcp/policy.py:464-476`, `:1431`
- `src/desktop_mcp/schema.py:200`
- `src/desktop_mcp/ops.py:774-790`
- `src/desktop_mcp/backends/jev.py:159-224`
- `docs/desktop-tool.md:251-254`
- `docs/desktop-skill-plan.md:112-116`
