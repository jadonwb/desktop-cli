# Decisions and tuning values

Three kinds of number live in this codebase, and they are kept apart on purpose:

- **model thresholds** decide whether Jev acts; only these need calibration;
- **heuristics** make a behaviour work; they fail safe, so a wrong value costs a pause;
- **safety limits** bound cost.

Every change is recorded with its evidence at the end of this file.

## Model thresholds (`src/desktop_mcp/decide.py`)

The effective values come from configuration (`DESKTOP_MCP_DONE_AT` and friends,
or `~/.config/desktop-mcp/config.json`), and every run records them in
`run.json` so the evidence shows which numbers decided its actions.

| Name | Value | Basis | What would change it |
| --- | --- | --- | --- |
| `DONE_AT` | 0.7 | TypeSafe's suggested Noul threshold | recorded decisions labelled by outcome |
| `ACT_AT` | 0.7 | TypeSafe's suggested Noul threshold | recorded decisions labelled by outcome |
| `VISIBLE_AT` | 0.7 | TypeSafe's suggested Noul threshold | image-grounded candidates that failed presence |
| `ANCHOR_AT` | 0.5 | top of a five-way choice | mis-released drags |

**Calibrated 2026-11-16** from 261 recorded runs (`scripts/calibrate.py`). A bar
is defensible when every answer that led somewhere is above it and every answer
that did not is below it:

| Question | Accept / reject samples | Defensible bar | Current |
| --- | --- | --- | --- |
| `done` | 265 / 518 | > 0.58 and ≤ 0.70 | **0.70** — inside, at the cautious end |
| an action | 399 / 29 | > 0.26 and ≤ 0.78 | **0.70** — inside, at the cautious end |

The answers are strongly bimodal (`done` medians 0.97 accepted vs 0.03 rejected),
so both bars sit on a wide empty band rather than a fitted edge. Lowering them to
the midpoints (0.64 and 0.52) would act on weaker evidence; nothing in the corpus
asks for that. Small samples pull the low ends: the `done` upper bound is one
sample at 0.70, and the action rejects are 29 uncertain pauses.

Alternatives were deliberately excluded as reject samples: in an action
decision several options can be valid, so "not taken" does not mean "wrong".
`ACT_AT` and `VISIBLE_AT` therefore rest on weaker evidence than `DONE_AT`, and
`VISIBLE_AT` is not measured at all yet (image-grounded presence is only
recorded as an answer, not as a labelled outcome).

**Not per app.** A profile keyed by window class would be invisible,
untestable and would drift, and TypeSafe's guidance treats thresholds fitted to
particular cases as a warning sign. When an app seems to need a different bar,
the usual cause is the state or the question: a missing `Target:`, a milestone
that should be split, or an ambiguous label. The legitimate per-app concern is
risk, and that belongs in the mission as an explicit confirm step.

## Heuristics

| Name | Value | Job |
| --- | --- | --- |
| `SETTLE_S` / `STABLE_S` | 0.8 s / 0.12 s | how long to wait for a change to appear and hold still |
| `REPEAT_STREAK` / `SCROLL_STREAK` | 2 / 6 | same action at the same place in a row before `stalled` |
| `SPOT` | 0.03 | how close two targets must be to count as the same place |
| `REFINE_BELOW` / `REFINE_CROP` | 0.1 / 400 px | when a click target is small enough for a closer look |
| `MOTION_DIFF` / `STALL_DIFF` | 1.0 / 0.35 | pixel difference for motion and for a stall, on 0–255 grey |
| transition frames | 30 fps, −0.2…+1.0 s | decode window per recorded action |

## Safety limits

| Limit | Value |
| --- | --- |
| steps per milestone | 20 |
| actions per run | 80 (caller: 1–500) |
| run time | 120 s (caller: 1–600 s) |
| accessibility nodes read / sent | 300 / 100 |
| options offered | 250 |
| windows followed per milestone | 5 |
| actions decoded per recording | 8 |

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
- **2026-11-16: zenity is the held-out app.** Third-party GTK3, never used
  while tuning. `zenity --scale` exposes a slider through accessibility, so
  "set the level to 73" is one `set_value` action, one Jev call, 1.7 s, and the
  Assert confirms 73.0. It makes the slider split explicit: exact where
  accessibility exists, unsolved where it does not.
- **2026-11-16: The drag retry was removed.** It acted above `DRAG_AT` 0.4
  when a drag had not finished. It fired four times in 250 recorded runs, moved
  the knob backwards each time, and never completed a milestone, so it was one
  more way to act on weak evidence with nothing to show for it. Slider precision
  stays an open issue and the plain threshold pauses instead.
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
