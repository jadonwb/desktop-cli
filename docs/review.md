# Review: numbers, evidence, and complexity

Date: 2026-11-16. Question: are the tuning values and the mechanisms built this
week grounded, or tuned to the fixtures we happened to use?

## What the numbers are

There are three kinds, and they should not be treated the same.

1. **Model thresholds (4).** `DONE_AT`, `ACT_AT`, `VISIBLE_AT` = 0.7 and
   `ANCHOR_AT` = 0.5. These are TypeSafe's suggested defaults, not measured. They
   decide whether Jev acts or the run pauses, so they are the values where
   evidence matters most and exists least.
2. **Heuristics (13).** Settle time, stability window, streak limits, spot
   grid, refine size, motion/stall pixel differences, frame rate. Each is a
   round number chosen to make a specific behaviour work; none was fitted to a
   probability, so the risk is over-complication, not over-fitting.
3. **Safety limits (8).** 20 steps per milestone, 80 actions, 120 s, 300 nodes,
   100 nodes per packet, 250 options, 5 window follows, 8 actions per decode.
   These bound cost; they are not quality settings.

`docs/decisions.md` currently presents all three in one table with the same
weight. That is a documentation problem: it makes 25 values look like they need
tuning when only 4 matter.

## What the recent mechanisms rest on

| Mechanism | Why it exists | Evidence | Verdict |
| --- | --- | --- | --- |
| Per-option Noul + truth table | TypeSafe guidance: judgments from Jev, decisions in code | Replay of 105/117 passing decisions; eval 12/12 | Keep |
| `done` sees the expected result + start frame | Jev could not tell when a milestone ended | Replay: 0.55 → 0.80 and 0.11 → 0.74–0.92 | Keep |
| Small-target relocation (`REFINE_*`) | The Dark/Light switch box straddled both segments; every click hit Dark | 130 calls in 250 runs; Aether step 3 passed 3/3 after, 0/3 before | Keep, but it is the mechanism most in need of a second app to confirm |
| Detail crop for `done` | A selected segment is invisible at full-frame scale | 3 trials: 0.43–0.55 → 0.78–0.85 | Keep |
| Drag retry (`DRAG_AT`, `DRAG_TRIES`, `continue`) | A drag lands short, so try again | Fired 4 times in 250 runs; the retried drags moved the knob backwards and never completed a milestone | **Remove.** It acts on weak evidence (0.4) and has no success to show |
| Window following | App dialogs and portal pickers are normal | omawrite 2/2, 10 follows | Keep |
| Transition timeline | Requested feature; measured effect | 33 ms jump vs +100…+400 ms with a 33 ms stall | Keep |
| Focus guard off in isolation | Nobody else can touch the private session | 2 unit tests; suite unchanged | Keep |

## Where over-fitting is still plausible

The fixtures were written by us, and every mechanism above was motivated by a
run we watched. Two specific risks:

- **`REFINE_BELOW = 0.1`.** Chosen because Aether's switch falls below it. If
  most real targets are also below it, it is doing nothing except cost; if few
  are, it is a narrow fix. Unknown without another app.
- **`REPEAT_STREAK`/`SPOT`.** Chosen from omacalc's 4-1-4. Plausible, but only
  one app has exercised it.

Both are cheap and fail safe (a pause, not a wrong action), which is the right
kind of heuristic to be wrong about.

## What to do

1. **Split `docs/decisions.md`**: four model thresholds with what evidence would
   change them; one compact table for heuristics and limits. No per-value prose.
   *Done 2026-11-16.*
2. **Delete the drag retry** (`DRAG_AT`, `DRAG_TRIES`, the `again` parameter and
   the `continue` reason). One fewer way to act on a weak signal; the plain 0.7
   threshold pauses instead. Slider precision stays an open issue.
   *Done 2026-11-16.*
3. **Hold out one app** that none of this work has used, and add it as an
   acceptance scenario before changing any threshold. Without it, "it passes"
   keeps meaning "it passes on the apps we tuned on".
   *Done 2026-11-16: zenity, third-party GTK3. Its accessible slider is set to
   exactly 73 in one action and confirmed by code, which is the precise path
   Aether's visual-only slider cannot offer.*
4. **Calibrate the four thresholds** from recorded decisions once (3) exists:
   each saved decision has a probability and a known outcome, so the separating
   threshold is readable rather than guessed.
   *Done 2026-11-16: `scripts/calibrate.py` over 261 runs puts `done` in
   (0.58, 0.70] and an action in (0.26, 0.78]; both defaults are inside the
   separable band, so nothing changed. `VISIBLE_AT` remains unmeasured.*
