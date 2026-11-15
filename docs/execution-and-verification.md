# Execution and test verification

The calling agent designs the test and judges its UI/temporal evidence. Jev
executes the requested interactions and decides when their result is ready to
capture. Code evaluates explicitly bound measurements.

- `status` and `ok`: execution lifecycle only.
- `verification.status`: passed, failed, needs_agent_verification, not_evaluated.
- `Expect:`: prose for the calling agent, returned as an agent/pending check.
  Every completed Expect milestone produces a durable result screenshot.
- `Record:`: source video plus extracted frames, timeline and action-local motion
  sheets linked from the pending check.
- `Assert:`: JSON exact role/name target, property and comparison; code compares
  present/checked/text/value/scroll_delta. Missing or ambiguous evidence fails.
- Completed execution with failed assertions returns a failed verification.
- Satisfied explicit assertions can finish execution directly in code. Otherwise
  Jev judges whether the requested interaction is ready for result capture.
- Pending Expect checks keep verification awaiting the calling agent, even when
  all measurements pass. The server stores no model-generated UI verdict.
- Jev requests contain interaction progress, action/section relevance and visual
  targeting questions. Expect verdict, subject-kind and subject-fit questions
  have been removed. The legacy goal/plan engines and schemas are removed;
  use missions with Expect for UI review and Assert for measurements.

The correction was requested after the previous runner conflated task execution
with test adjudication. Historical benchmark completion counts before this
change include those old model-verdict gates and are not directly comparable.

Validation: 226 Python tests pass; wheel/pipx lifecycle passes. Latest duplicate
development trials: 1/3 completed and returned needs_agent_verification, 2/3
paused on execution uncertainty; zero wrong clicks, two correct activations.
Custom-canvas execution passed two actions and returned two pending screenshot
checks. The full measured mission passed 8 milestones / 14 actions in 43.079s:
8 explicit assertions passed, 8 agent checks remain pending, 2 recordings link
source/timeline/motion sheets. All 16 returned evidence paths exist. This is
completed execution with needs_agent_verification, not a server UI verdict.
Run: `run_384d9a0196e940fea6647019a10bb0ab` in isolated session
`fc563c372d7347dcaafd25f2197ecf15`. The latest rebuilt wheel passed pipx
install/reinstall/uninstall. Independent review `art_c25f94e0` confirmed the core
contract and inspected the full evidence bundle. The public schema/docs explain
assertion-based completion. Authorization policy is owned by the calling agent;
the executor runs supplied missions without a token protocol.
