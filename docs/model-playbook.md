# Agent playbook

Write one Markdown mission and call `desktop op=run`. The server owns live
navigation, observations, candidate actions, execution and evidence collection.
The calling agent owns UI/behavior verdicts.

1. Identify the target app/window and intended outcome. An initial observation
   can disambiguate the target; it is not required for authoring hidden-page
   predicates.
2. Write ordered milestones with `Expect:` outcomes for your review. Use `Assert:`
   JSON for exact code-owned measurements. Supply exact `Values:`;
   use `Record:` for temporal behavior and `Target:` for unnamed visual controls.
3. Announce visible changes, submit once, and read the result. For long runs,
   status polling reads progress without deciding UI actions.
4. Read execution status separately from `verification.status`. Review pending
   `verification.agent_checks` using their screenshots, motion sheets, timelines
   and source recordings. State your UI verdict explicitly with supporting
   evidence. Check restored settings and recorder errors.
5. Resolve a genuine blocker before resume. Cancel paused runs before unrelated
   automation; they retain the desktop lease.

The tool contract in [desktop-tool.md](desktop-tool.md) defines the grammar.
Missions are the multi-step API. Primitives serve one simple action or diagnostics.
The legacy goal/plan interfaces and terminal APIs are removed.

## Evidence boundaries

Explicit Assert selectors bind exact controls/properties within the scoped
window; numeric, text, toggle, presence and scroll comparisons run in code.
Ambiguous/unavailable measurements fail closed. Expect prose remains pending
until the calling agent reviews it. Jev supplies action/target selection and
execution-progress judgments. Completed execution certifies no visual result.
A successful input acknowledgment alone establishes no UI result.

Video extraction preserves decoded frame timestamps and their mapping to the
recorder's first-frame monotonic clock. Motion sheets sample around action input,
including intermediate frames; contact-sheet overviews select distinct views.
Source recordings remain available. Frame pacing and smoothness require temporal
inspection or app instrumentation.

## Verified synthetic runs (2026-11-14)

The timing observations below predate the execution/adjudication correction.
Current validation and limitations are in [pipeline-verification.md](pipeline-verification.md).

- Nested settings/scrolling: 8 milestones, 14 actions, 2 recordings; independent
  fixture log confirmed both toggle transitions, wheel directions and scroll
  effects. Two complete runs took approximately 47 and 42 seconds including
  media processing. These are development measurements, not a latency target.
- Custom canvas: 2 milestones, 2 actions, approximately 6.2 seconds; Jev
  image/Box grounding clicked an inaccessible canvas control and verified its
  changed visual state. Independent fixture log confirmed activation.
- Final repeat: nested mission completed in 39.1 seconds with restoration and
  media assertions; custom canvas completed in 5.6 seconds. Unit checks:
  131 Python tests, 3 Rust tests, Rust formatting and diff whitespace passed.
  Regression tests cover evidence-finalization failures and paused cancellation.
- Recorder timing and startup behavior: [desktop-tool.md](desktop-tool.md).

Current interruptions cover focus changes. Physical input inside the target app
is not fully detected: cancel before user takeover. Cross-output drags are
unsupported. Private-data policy is deferred; development acceptance uses
synthetic fixtures only.
