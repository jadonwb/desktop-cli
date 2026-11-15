# Accessibility and visual execution

The mission runner owns both execution paths. Calling agents submit a mission;
Jev selects bounded actions and judges local progress inside that run.

## Routing

- Accessible controls supply direct activation, exact text/value updates and
  factual Assert measurements. Relevant semantic controls are preferred when
  their relevance, pane scope and choice probability support them.
- Missing/unsupported controls trigger image grounding. Empty accessibility,
  custom canvases and explicit Target hints activate it directly. The runner
  can switch paths within a milestone; callers supply no intermediate clicks.
- Image actions include click, context menu, double click, hover, exact literal
  text replacement, directional scrolling and drag. Navigation keys are bounded.
  Jev chooses text from Values/quoted literals; it generates no command strings.
- Optional accessibility bindings and registry absence leave the visual path
  usable. Doctor reports unavailable accessibility as a capability warning.

## Observation and progress

The next local decision receives named before/current images plus delivered
input, instruction and semantic observations. `action_observed` records yes,
no or uncertain for the immediate visible effect. Readiness judges whether the
requested interaction/view is complete. Nouls use yes >=0.7, no <=0.3 and an
uncertain middle band. Readiness can finish an already-satisfied view even when
the causal action observation is uncertain. Pixel differences carry no verdict.

Ambiguous readiness gets a current-view-only check, separating view recognition
from action-history/candidate context. Uncertain observations wait and recapture
up to three times. Identical visual input with unresolved effects is not replayed;
confirmed scrolling can continue toward a distant target within the action budget.
A compound input failure retains
its completed substeps and terminates with uncertain delivery.

Focus/process identity and window geometry bind the frame. Before coordinate
input, the grounded target region must still match; unrelated screen animation
can continue. Drag freshness covers both source and destination. Rounded-away
small targets and borderline presence predictions get one native-resolution
crop refinement; invalid geometry/absence fails before input. Drag destinations
use a physical control/track box and a separate center/edge Choice. Code computes
the release coordinate; destination boxes are refined at crop scale. Exact
arbitrary intermediate slider values remain less well covered than endpoints.

## Results and limits

Expect remains a pending calling-agent review with screenshots/recordings.
Assert remains code-owned; missing accessibility never turns a visual judgment
into a factual assertion. Visual automatic restoration still needs a semantic
baseline; explicit undo interactions can be authored as subsequent milestones.
Existing exact-window focus scope remains in force, including dialogs opening
another window. Image/Box model behavior is preview functionality.

The synthetic all-canvas fixture disables GTK accessibility before initialization.
Its event oracle independently checks navigation, exact text, scrolling and drag;
the runner sees only rendered images and compositor window metadata.

Run `uv run python scripts/mission_test.py --isolated --no-accessibility` for
that case, `--visual` for mixed semantic/canvas execution, or no extra flag for
the semantic assertions/restoration/recording regression.

## Local verification, 2026-11-15

- Three complete accessibility-free runs: five actions each; the fixture oracle
  confirmed page transitions, literal `Atlas`, positive scroll and position 100%.
  Evidence: isolated sessions `a1edcbdfde174cbcb929f456ebcf078d` /
  `run_818d4090bb80453ca9438396326ebbd7`, and `198e51dc278645ac91e1a71be82a70b3` /
  `run_7985baf41d2c4cf3a23ff1ece3b9eca8` under `~/.local/state/desktop-mcp/isolated/`.
  Final code repeat: `5cef67675fbb47b3b6bef6d3b857c642` /
  `run_ab175d20275e4f6d8af623b5bf96c0b8`.
- An absent Export archive target paused uncertain with zero input:
  `64378a301c9442329ab0bbfd972a8246` / `run_ded7ac2ed0944c67a3b4952e33707dd4`.
- Mixed semantic navigation + canvas click completed in two actions; the local
  before/after effect probability was 0.97 and the fixture confirmed activation.
- Semantic regression completed 14 actions, eight factual assertions and two
  recordings with restoration. Expect checks remain pending agent review.
- Initial probes exposed unrelated animation freshness, rounded-away small
  targets and whole-track versus endpoint ambiguity. Those failures were kept
  as evidence and drove the target-region, crop and typed-anchor changes.
- A held-out `-Atlas` literal was entered exactly and the slider reached 100%,
  but the run paused on uncertain final Home-page recognition after bounded
  observation. This remains a model-reliability limit, not a verified full pass.
