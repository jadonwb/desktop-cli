# Desktop skill rewrite plan

The tool provides functionality. The skill teaches the agent how to plan a
desktop task, define a verifiable outcome, and use the tool without putting a
model in the action loop.

Keep the current `desktop` skill until this rewrite is ready.

## Division of responsibility

**Tool (`desktop` MCP server)**
- Observe the desktop, resolve semantic targets, act, wait, capture.
- Run a validated plan or goal locally.
- Return structured results and errors.
- Never decide what the user means.

**Skill**
- Turn a goal into observable objectives.
- Choose success predicates that are page-specific and deterministic.
- Decide when to use `observe`, `plan`, `goal`, Jev, or a visual `Box`.
- Require verification and handle retries.
- Enforce safety for destructive actions.

## Rewrite outline

### 1. The loop

```text
planner (one call)
  goal -> objectives + success predicates + values
        |
        v
local runner
  observe -> offer controls -> choose -> act -> verify -> repair
```

The planner runs once per task or on failure. There is no model call between
two clicks.

### 2. Define the outcome first

Before acting, write the success predicate for each objective:

- page or view: a unique node on that page, not a sidebar label
- field: `kind=value`, `text_equals`
- toggle: `kind=tree`, `checked=true`
- dialog: `kind=window`, `title=...`, `state=exists|gone`
- terminal: `kind=text`, `value=...`

Ambiguous predicates are the most common source of duplicate actions. Prefer a
button or label that exists only on the target page.

### 3. Decompose the goal

One objective should correspond to one observable state change:

- navigate to a page
- set a field
- toggle a control
- open a dialog
- close a dialog

Include navigation as its own objective. Do not ask the decider to open a
dialog from a page that does not contain the dialog's trigger.

### 4. Choose the execution surface

- Known sequence: `desktop op=plan` with `assert` steps.
- Goal with verified subgoals: `desktop op=goal` (planned).
- Ambiguous control: Jev `Choice` over the live control list.
- No AT-SPI node: screenshot + `Noul` presence + `Box` location.
- Terminal or Neovim: text predicates and RPC, not screenshots.

### 5. Wait and verify

- Use `wait`/`assert` conditions, not fixed sleeps.
- After an action, check the objective immediately.
- If the UI did not change, let the decider choose `Wait` or a different
  control. Do not silently retry the same action.
- Keep the objective verification timeout as an upper bound; return as soon as
  the predicate matches.
- Verify the outcome, not the model's confidence.

### 6. Test strategy

- Deterministic tests for the executor: fixed plan, fixed assertions.
- Goal tests for the decider: goal plus predicates, no click positions.
- Measure `choose_ms`, `act_ms`, `verify_ms`, and total task time separately.
- Clean up server-side sessions and fixture windows in `finally` and on signals.

### 7. Safety

- Divert destructive actions (delete, send, pay, close-without-save) to a human.
- Keep the action set bounded to visible, current controls.
- Never source an app-generated `.env`; parse values as data.
- Keep credentials outside the tool and outside tracked files.

## Migration

Status: implemented. The tool exposes `op="goal"` and `op="plan"`; the desktop
skill now teaches goal decomposition, page-specific predicates, verification,
and safety.

1. Rewrite the skill against the tool’s current schema. **Done.**
2. Add the goal op to the tool. **Done.**
3. Replace the old per-click guidance with the goal/plan workflow. **Done.**
4. Keep the deterministic workbench test as the executor contract. **Done.**
5. Keep the Jev goal test as the decider contract. **Done.**

### Who compiles the predicates

The calling agent compiles the goal into objectives and predicates, guided by
the skill. The tool validates the spec before acting and returns a live
`needs_objectives` snapshot when the caller has not written them. This keeps the
server free of a hidden planner model: one planner call in the agent, then local
execution and deterministic verification.
