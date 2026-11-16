# The `desktop` tool

One MCP tool for automated UI testing on Hyprland. The calling agent plans a
test as a Markdown mission; the server executes it locally with Jev and returns
an evidence bundle. The agent judges what it sees; code checks what it can
measure.

## Missions

```text
App: dev.desktop_mcp.MissionFixture
Purpose: Smooth scrolling off and on
Launch: ["python", "/abs/path/mission_fixture.py"]
Values: {"Workspace": "atlas"}

1. Open Preferences and navigate to Scrolling settings.
   Expect: The Smooth scrolling check box is visible.
2. Disable Smooth scrolling.
   Assert: {"target":{"role":"check box","name":"Smooth scrolling"},"property":"checked","equals":false}
3. Open Document and scroll down.
   Expect: The document has moved down.
   Record: scrolling-off
4. Re-enable Smooth scrolling.
   Press: ctrl+comma
   Assert: {"target":{"role":"check box","name":"Smooth scrolling"},"property":"checked","equals":true}
```

Call `desktop({op: "run", mission})`.

| Field | Meaning |
| --- | --- |
| `App:` | Required. Window class or title naming exactly one window. |
| `Purpose:` | Report title. |
| `Launch:` | JSON argv of the app the run starts and closes, run without a shell. A terminal running a program works: `["foot", "nvim", "--clean"]`. |
| `Values:` | JSON object of exact inputs. A key equal to a field's accessible name targets that field. |
| `1. …` | Milestones, numbered from 1, up to 50. |
| `Expect:` | Outcome the agent judges from the returned frame. Repeatable. |
| `Assert:` | JSON measurement code checks: `target` {role, name}, `property` (`present`, `checked`, `text`, `value`, `scroll_delta`), and `equals` or numeric `min`/`max`. Repeatable. |
| `Press:` | One key in wtype syntax (`Escape`, `ctrl+comma`), pressed in order before Jev acts. Repeatable. |
| `Type:` | A JSON string typed exactly (`":Files"`). `Press:` and `Type:` lines run in the order written, before Jev acts. Repeatable. |
| `Record:` | Records the milestone as video, with frame sheets around each action. |
| `Target:` | Describes a custom-drawn control for image grounding. |

Each milestone needs an `Expect:` or `Assert:`. Quoted text in an instruction is
an exact input, like a Value. Leave the app as you found it by writing the undo
steps as milestones.

## How a milestone runs

1. Code delivers the `Press:` and `Type:` input in order.
2. Code observes the window's accessible controls. If every `Assert:` already
   passes, the milestone completes.
3. Code builds options from the controls' roles (activate a button, toggle a
   check box, type a Value into a field, set a slider, scroll a pane). When
   accessibility is missing or sparse, a `Target:` is given, or no accessible
   option fits, it also offers image-grounded click, type and scroll; drag,
   double-click, right-click and hover are offered when the instruction asks.
4. Jev answers one batch of concrete yes/no questions: is the milestone done
   (judged against its Expect/Assert text), and, separately for each option,
   does doing it now carry out part of the milestone. For image-grounded
   options it also locates the target. `src/desktop_mcp/decide.py` turns the
   answers into act, done or pause: done at 0.7; otherwise the best option at
   0.7 or above, accessible controls before image-grounded ones; otherwise
   pause.
5. Code acts, waits for the UI to settle and loops, up to 20 steps.

Jev chooses among options; it never writes text, keys or commands. Repeating an
action on an unchanged UI, or the same image-grounded action too many times in
a row, pauses the run as `stalled`.

## Results

`status` describes execution: `running`, `completed`, `paused`, `failed`,
`cancelled`. `verification.status` describes the test:

- `failed`: an Assert failed.
- `needs_agent_verification`: Asserts passed and Expect checks await you.
- `passed`: only Asserts, all passed.
- `not_evaluated`: execution did not complete.

The evidence folder (`~/.local/state/desktop-mcp/runs/<run_id>/`) follows
Scrawl's bundle layout:

```text
summary.md          one line per action and check, citing frames as #N
contact-sheet.png   every numbered frame
frames/             after each action, each Expect result, and the stopping point
recordings/         Record: video and per-action frame sheets
decisions/          the images Jev saw, for scripts/replay.py
events.jsonl        every decision request, answer and action
run.json            the full report
```

Runs longer than `wait_ms` (default 30 s) return `status: running`; poll with
`op: status`. A paused run keeps the desktop lease: read its failure and frames,
then `resume` or `cancel`. On a live desktop, focus leaving the app pauses the
run; in an isolated session the run follows whatever window has focus, so app
dialogs and portal file pickers work without a special mission.

| Run parameter | Default | Range |
| --- | --- | --- |
| `images` | `auto` | `auto`, `always`, `never` |
| `max_actions` | 80 | 1–500 |
| `timeout_ms` | 120000 | 1000–600000 |
| `wait_ms` | 30000 | 0–30000 |

## Isolation

`desktop-mcp --isolated` runs the server on a private headless Hyprland with its
own D-Bus and accessibility buses. Tests there never touch your windows or
input. Missions in isolation need `Launch:`.
The private session starts with empty config folders: a test brings the config
its app needs, for example `nvim -u test/init.lua`. If the private session cannot
start or its boundary cannot be verified, the call fails with
`isolation_unavailable` or `isolation_lost`; it never falls back to your desktop.

## Primitives

For one action or diagnostics:

| Op | Main fields |
| --- | --- |
| `observe` | `app`, `window`, `include` (`windows`, `layers`, `tree`, `screenshot`) |
| `act` | `action` (click, type, key, scroll, hover, focus, close, launch, touch, drag, resize, move, set_value), `target` ({id} or {role, name}, {description}, or {x, y}) |
| `find` | `target` |
| `wait` | `condition` (`window`, `tree`, `idle`) |
| `screenshot` | `window` or `region` |

## Errors

Errors return `{ok: false, reason, message}`. Common reasons: `invalid_request`,
`desktop_busy`, `window_not_found`, `ambiguous_app`, `launch_failed`,
`uncertain`, `stalled`, `target_not_found`, `user_interrupted`, `timeout`,
`action_budget`, `recording_failed`, `backend_unavailable`.

## Tuning

The four decision thresholds (`done_at`, `act_at`, `visible_at`, `anchor_at` in
`~/.config/desktop-mcp/config.json`, or `DESKTOP_MCP_DONE_AT` and friends) default
to TypeSafe's suggested values. They apply to every mission; each run records the
effective values in `run.json`. See `docs/decisions.md` before changing them.

## Credentials

Set `TYPESAFE_API_KEY` or `TYPESAFE_API_KEY_COMMAND` (argv, run without a shell)
in the MCP environment, or `typesafe_api_key`/`typesafe_api_key_command` in
`~/.config/desktop-mcp/config.json`. Keys never enter logs or evidence.
