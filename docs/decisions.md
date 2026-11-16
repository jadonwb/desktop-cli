# Decisions and tuning values

Every hand-picked number and design choice, with where it came from. Status:

- **default**: a reasonable starting value, not yet measured on real apps.
- **measured**: chosen from eval or replay data, cited.
- **limit**: a safety bound, not a quality setting.

Change a value only with evidence from `scripts/replay.py` and
`scripts/eval.py`, and record the change and its numbers here.

## Jev thresholds (`src/desktop_mcp/decide.py`)

| Name | Value | Status | Meaning |
| --- | --- | --- | --- |
| `DONE_AT` | 0.7 | default (TypeSafe's suggested Noul threshold) | `done` probability that completes a milestone |
| `ACT_AT` | 0.7 | default (TypeSafe's suggested Noul threshold) | an option's probability of carrying out the milestone, required to act |
| `VISIBLE_AT` | 0.7 | default | target presence required before image-grounded input |
| `ANCHOR_AT` | 0.5 | default | top drag-anchor probability required to release there |

Calibrating these needs replayed decisions with known right/wrong labels from
varied apps (the acceptance scenarios in `spec.md`). Fitting them to the
synthetic fixtures alone would overfit.

## Loop limits

| Name | Value | Status | Meaning |
| --- | --- | --- | --- |
| `STEPS_PER_MILESTONE` | 20 | limit | decisions per milestone before `stalled` |
| `REPEAT_STREAK` | 2 | default | same option at the same place chosen more times in a row than this stalls |
| `SCROLL_STREAK` | 6 | default | the same for scrolls, which legitimately repeat |
| `FOLLOW_LIMIT` | 5 | limit | windows one milestone may move through before it pauses |
| `SPOT` | 0.03 | default | targets whose centers fall in the same 3%-of-window cell count as the same place for the streaks |
| `max_actions` | 80 | limit | input actions per run (caller can set 1–500) |
| `timeout_ms` | 120000 | limit | run time (caller can set 1000–600000) |
| recent actions | last 3 | default | actions Jev sees in `recent_actions` |

## Timing (`src/desktop_mcp/runner.py`)

| Name | Value | Status | Meaning |
| --- | --- | --- | --- |
| `SETTLE_S` | 0.8 s | default | longest wait for the UI to change after an action |
| `STABLE_S` | 0.12 s | default | how long a changed UI must hold still to count as settled |
| poll interval | 0.04 s / 0.25 s | default | accessible / image-grounded settle polling |
| launch wait | 10 s | limit | time for a launched app to open its window |
| double-click gap | 0.08 s | default | between the two clicks |
| drag duration | 0.25 s | default | pointer travel time |

## Observation size

| Name | Value | Status | Meaning |
| --- | --- | --- | --- |
| tree walk | 300 nodes, depth 14 | limit | accessibility nodes read per observation |
| packet | 100 nodes, 24 labels | limit | nodes kept for Jev; all controls are always kept |
| options | 250 | limit | more pauses with `context_budget` |
| auto images | no accessible option | rule | `images=auto` adds a screenshot when the tree yields no option, a `Target:` is given, a canvas is present, or an accessible attempt failed |

## Input and recording

| Name | Value | Status | Meaning |
| --- | --- | --- | --- |
| scroll amount | 3 steps | default | per scroll action |
| frame sheets | last 8 actions, 7 frames at 10 fps, −0.1 s to +0.5 s | default | per-action frames from a `Record:` video |
| recorder start | stream over 1000 bytes within 10 s | limit | readiness before input is delivered |

## Open issues

- **Visual-only sliders have no exact path, measured three ways.** On Aether:
  clicking the track moves the knob but leaves the value at 0; ten Right presses
  after focusing change nothing; the readout beside the slider is not an
  editable field (typing 40 leaves 0). Only a drag commits a value, and Jev's
  release box is the knob's own box. Accessible sliders are exact through
  `set_value`, which is the supported precise path.

- **Slider precision is not solved, only retried.** A drag is re-attempted from
  the freshly located knob up to `DRAG_TRIES` times at `DRAG_AT` (`continue` in
  `decide`), which is app-agnostic and bounded. But Jev's release box is the
  knob's own box, so "center" of it barely moves: three Aether retries moved the
  Vibrance knob 167 → 161 → 152, backwards. A pixel-measured track was tried and
  withdrawn: on Aether the row contained a full-width line whose knob position
  did not match the displayed value, so the geometry was a guess. Sliders need a
  model of the widget that isn't app-specific (e.g. arrow-key stepping, or a
  readout the tool can verify), and until then no slider assertion is claimed.
- **Thin sliders can't be dragged to an end.** Jev's box for Aether's Vibrance
  track lands within a few percent of the true track, and a drag from the knob
  to the box edge moved the value from 0 to 40, not its maximum. Full-frame and
  cropped questions about the track were tried; both stay imprecise at this
  width (the crop centred on the knob cannot see the track's far end). Precise
  slider values need a different mechanism, e.g. a per-toolkit hint or
  drag-until-value-changes.
- **A click that lands but doesn't complete repeats.** After a click on a
  segment of a small switch, `done` can stay below 0.7 while the click option
  scores high again; the second identical click then stalls on
  `REPEAT_STREAK`. Seen once in two Aether runs at the Light/Dark switch.

- **Generic visual clicks look like repeats (blocks the Aether test).** On
  the screenshot path every click has the same label ("Click the control the
  milestone needs next"), and the per-option question's false criterion says
  "repeats an action in `recent_actions`". After one click Jev scores the next,
  different click 0.60 (below `ACT_AT`), so the run pauses. Replayed on the
  saved Aether decision, 3 trials each: current wording 0.60–0.62; without the
  repeat clause 0.70–0.77; without `recent_actions` 0.75–0.80. Candidate fix:
  drop the repeat clause for image-grounded options (same-place repeats are
  already bounded by `REPEAT_STREAK`). Check with replay on the
  no-accessibility runs, then eval, before landing.

- **Scroll milestone borderline.** After one scroll on the no-accessibility
  fixture, `done` lands near 0.68 and the scroll option near 0.32 in about 1 of
  5 runs, which pauses as uncertain. A truth-table row "done ≥ 0.5 and every
  option ≤ 0.3 counts as done" changed 0 of 155 recorded decisions (the paused
  case scored 0.32), so it was not added. Lowering a cut to catch this one case
  would be fitting to a fixture; revisit with real-app data.

## Design decisions

Newest first. Each records what was decided, why, and the evidence.

- **2026-11-16: Transition timing is measured, with Jev naming the result.**
  Each recorded action is decoded at 30 fps around the action (`decode`), code
  measures motion (`timeline.motion`: span, duration including the frames it
  occupies, grouped stalls), and Jev answers per frame whether the milestone's
  expected result is visible, only for frames inside the moving span. On the
  fixture, smooth scrolling off gives a one-frame jump (33 ms); smooth scrolling
  on gives +100…+400 ms with a 33 ms stall and the result readable at +233 ms.
  Cost: 36 frames per action decoded, ~10 Jev calls per action.
- **2026-11-16: Focus guarding only applies on a live desktop.** In an isolated
  session nobody else can touch the session, so a focus change is the app's own
  doing: the guard returns early and the run follows any focused window,
  including a portal dialog in another process, up to `FOLLOW_LIMIT` per
  milestone. On the live desktop the process check and same-process following
  stay, because there the user really can take over.
- **2026-11-16: A run follows its own app's dialogs.** omawrite raises a Save
  File window; the guard now compares the process, not the window address, and
  `observe` follows the focused window when it belongs to the same process,
  logging `follow_window` so the evidence shows the switch. omawrite: 2/2, 5
  actions, its Save button reachable through accessibility.
- **2026-11-16: Small click targets are re-located on a native crop.** At
  full-frame scale Jev's box for Aether's Dark/Light switch straddled both
  segments and every click hit Dark; a 400 px crop put it on Light three times
  out of three. Aimed by `REFINE_BELOW` and `REFINE_CROP`.
- **2026-11-15: `done` sees a crop of the last action.** The selected segment
  of a small switch is invisible after downscaling; with a native crop around
  the last click, `done` went from 0.43–0.55 to 0.78–0.85 (3 trials each). The
  crop goes only into `done`; per-option questions see the full frame, because
  a cut-off region made scrolling look like the right next step.
- **2026-11-15: The private cursor is hidden.** The pointer covered the Light
  label in each captured frame; the private compositor sets
  `cursor:invisible`.
- **2026-11-15: Isolated sessions get a private, empty HOME.** Aether's Apply
  and Live write theme files under `$HOME` and run Omarchy scripts; with the
  real HOME a stray click in a test could re-theme the user's desktop. Every
  fixture still passes with the private home.
- **2026-11-15: Screenshots whenever no accessible option exists.** "Tree under
  4 nodes" missed Aether: 5 nodes, none of them controls, so `no_candidates`.
- **2026-11-15: Stalls count repeats in a row, at the same place.** "Same
  option on an unchanged screen" stalled omacalc's 4-1-4: its display is not in
  the accessibility tree, so the tree looked unchanged. Repeats are legitimate
  (calculator keys, double presses); now only the same option at the same
  target more than `REPEAT_STREAK` times in a row stalls, and the 20-step limit
  bounds alternating loops.

- **2026-11-15: `Type:` sends exact text.** Keyboard-driven apps need typed
  strings, not one key per line. `Press:` and `Type:` run in the order written,
  before Jev acts. Neovim eval: 3/3, 4 inputs and 3 Jev calls per run, 6.4 s.
- **2026-11-15: `changed` is unknown without accessibility.** An app with no
  tree (a terminal) reported every action as "no accessible change", which
  reads as a failed action to both Jev and the agent.
- **2026-11-15: Tests never use the user's personal config.** The private
  session starts with empty config folders and a test brings a minimal
  prepared config (`scripts/fixtures/nvim/init.lua`), so results don't depend
  on, or write to, anyone's own setup.
- **2026-11-15: No Hyprland warning banner in isolation.** The private
  compositor sets `misc:disable_watchdog_warning`; the banner covered the
  top-right of every captured frame.
- **2026-11-15: No announcements.** Tests run headless in isolation, so they
  no longer announce themselves.
- **2026-11-15: One Noul per option.** Following TypeSafe's guidance
  ("judgments from Jev, decisions in code"), the "which option is next" Choice
  became a yes/no question per option, and `decide()` picks the best at
  `ACT_AT`, accessible controls first. This removes Choice order bias and the
  weak "none" option. Replay: 105/117 decisions matched passing runs, and the
  differences were skipped wasted clicks or resolved pauses. Eval: 12/12.
- **2026-11-15: Jev sees one line per control.** `decide.screen` replaces JSON
  nodes with ids and bounds, per TypeSafe's "send only what the question
  needs".
- **2026-11-15: `changed` covers the whole visible tree.** Comparing only
  controls reported a new page heading as no change, which dropped `done` from
  0.83 to 0.33 on the same screen.
- **2026-11-15: Terminals allowed in `Launch:`.** Launch still runs an argv
  without a shell; a terminal running a program is a valid app under test.
- **2026-11-15: Scroll grounding uses its own box.** A shared target box put
  13/18 replayed scroll points on a neighbouring control; a dedicated
  scrollable-area box put 18/18 inside it.
- **2026-11-15: `done` sees the expected result and the starting frame.** Jev
  gets the milestone's Expect/Assert text to know when to stop acting (not to
  judge correctness), and the milestone's first frame for relative outcomes
  ("later rows are visible"). Replay: "Visual pad" done rose from 0.55 to 0.80;
  scrolled view 0.11 to 0.74–0.92.
- **2026-11-15: Drag releases use a box plus an anchor choice.** Boxing the
  release point alone landed at 97% instead of the track's end.
- **2026-11-15: Removed** the live input monitor, automatic restoration,
  `Capture:` and recording clock alignment, and replay of earlier runs.
  Isolation replaces input monitoring; undo steps are written as milestones;
  every action and Expect gets a frame.
- **2026-11-15: Frame-level transitions (experiment, not built yet).** On a
  60 fps recording, per-frame Jev Nouls about visible content flipped exactly
  at the frame where motion began; consecutive-frame "did it move" Nouls missed
  slow easing. Pixel differences measured the transition (about 270 ms) and two
  stalled frames. Plan: code measures motion, Jev answers per-frame visibility
  questions.
