# The `desktop` tool

One MCP tool for desktop automation and UI tests on Hyprland. Backend details
stay internal. Browser DOM automation belongs in a browser tool.

## Markdown missions (primary API)

Call `desktop(op="run", mission="…")` once. The caller writes intent and expected
outcomes; the server discovers controls, navigates, acts and captures evidence
locally with Jev. A milestone can require several actions. Jev judges execution
progress. The calling agent judges screen correctness, appearance and temporal
behavior from returned evidence. Code evaluates explicit measurable assertions.

```text
App: dev.desktop_mcp.MissionFixture
Purpose: Test smooth scrolling
Launch: ["python", "/absolute/path/mission_fixture.py", "--events", "/tmp/fixture.jsonl"]
Final state: Restore the original setting

1. Open Preferences and navigate to Scrolling settings.
   Expect: The Smooth scrolling check box is visible in scrolling preferences.
2. Disable Smooth scrolling.
   Expect: Smooth scrolling is off.
3. Open Document and scroll down.
   Expect: The document moved down after wheel input.
   Record: scrolling-disabled
4. Return to Scrolling settings through Preferences.
   Expect: The Smooth scrolling check box is visible in scrolling preferences.
```

### Grammar

Blank lines and Markdown headings are allowed. Fields occupy one line.

| Field | Meaning |
| --- | --- |
| `App:` | Required window class/title identifying exactly one app window. |
| `Purpose:` | Human-readable report title. |
| `Launch:` | Optional JSON argv for an explicitly owned GUI process. Shell/terminal commands are rejected. |
| `Values:` | Optional JSON object of exact scalar input literals, e.g. `{"Workspace":"atlas","Threshold":75}`. |
| `Final state:` | `Restore …` or `Leave requested state` (default). |
| `1. …` | Consecutively numbered natural-language milestones, 1–50. |
| `Expect:` | UI/behavior expectation for the calling agent to verify from evidence; repeatable. |
| `Assert:` | Explicit deterministic JSON assertion; repeatable. Each milestone needs Expect or Assert. |
| `Record:` | Optional segment label; record this milestone. |
| `Capture: screenshot` | Explicit checkpoint request. |
| `Target:` | Optional description of a custom/unnamed visual control. |

The entire mission is parsed before input. Exact strings/numbers come from
`Values` or quoted instruction literals; Jev selects bounded actions and never
generates arbitrary input strings. Application text is untrusted observation.

Example: `Assert: {"target":{"role":"check box","name":"Smooth scrolling"},"property":"checked","equals":false}`.
Targets use exact role/name within the bound window and must resolve uniquely.
Properties: `present`, `checked`, `text`, `value`, `scroll_delta`. Use `equals`
for exact checks, or numeric `min`/`max` bounds for values/displacement.
`scroll_delta` measures the latest delivered scroll's target-scoped scrollbar
change. Ambiguous or unavailable measurements fail closed. All-pass explicit
assertions can finish a milestone directly, including an already-satisfied
condition, without a Jev progress call. Execution progress then has
`method: deterministic_assertions` and `probability: null`. Otherwise Jev judges
interaction readiness; code evaluates assertions again on the result. A failed
assertion is a test failure with completed execution. Expect remains pending in
both paths.

Run `status`/`ok` describe execution. `verification.status` is `passed`, `failed`,
`needs_agent_verification`, or `not_evaluated`. Any failed measurement makes
verification failed. Pending Expect checks prevent a passed verdict. Each Expect
returns a final screenshot and requested recording/frame links for agent review.

### Run parameters and lifecycle

| Parameter | Default | Meaning |
| --- | --- | --- |
| `images` | `auto` | `auto`, `always`, `never`; auto enables images for sparse accessibility/custom targets. |
| `max_actions` | `80` | Whole-run input action budget, 1–500. |
| `timeout_ms` | `120000` | Execution budget, 1000–600000 ms. |
| `wait_ms` | `30000` | Initial response wait, 0–30000 ms. |

Short runs finish in the initial response. Longer runs return `run_id` with
`status=running`. Use `op=status`, `op=cancel`, or `op=resume` with that ID.
Status performs no UI actions. IDs belong to the current server process;
evidence survives exit. Resume re-observes the current milestone and preserves
completed milestones.

Launch `desktop-mcp --isolated` to run the entire server on an owned private
headless Hyprland session with private session/accessibility buses and app
profiles. Startup places its bootstrap window on a hidden special workspace
with a per-launch no-focus rule, then removes its host input
surface. Capability failures return `isolation_unavailable` and never fall back
to the live desktop. This isolates input/session state, not filesystem or
network access. Isolated missions need fresh app instances through `Launch:`.
Recording requires `wf-recorder`. The recorder retains variable-rate source PTS;
its own Wayland protocol log supplies the first compositor capture timestamp.
An anchor is used when its epoch falls within recorder startup and the decoded
PTS timeline agrees within 2ms. Otherwise metadata explicitly marks the mapping
estimated. This measures compositor capture time, with media timestamp rounding;
it does not measure physical display latency or the exact moment input took effect.
Execution rechecks private headless outputs and the compositor's host surface;
an unverifiable boundary fails with `isolation_lost`. Local recording binaries
can be selected with `DESKTOP_MCP_WF_RECORDER_BINARY`.

For opt-in live interference detection, start the server with `--live-test`
and repeat `--input-device /dev/input/eventN` for the keyboard/pointer devices
the user explicitly authorizes. Monitoring reads input events transiently and
discards keycodes; this requires sensitive device-read access. Coverage is only
the selected devices, including user remappers as applicable. Permissions and
group membership are never changed automatically. Activity or lost monitoring
fails the test with `interrupted_by_user`/`input_monitor_lost`, releases owned
pointer input and skips restoration. Re-arm by submitting a new run.
This mode restricts mutations to missions; wtype keyboard actions are disabled
because held-key release under interruption is not guaranteed. Semantic text
and value updates remain available. Detection/delivery have a residual race;
this mode provides measured interference detection, not input isolation.
The monitor stays armed across a pause; input during that pause invalidates the
run on its next execution or cancellation. Kernel event loss also invalidates it.

Runs hold an exclusive cross-process desktop lease. Focus leaving the exact
target window pauses input, including a same-process dialog. Cross-window dialog
automation requires a separately scoped mission. Cancellation releases held pointer buttons and stops owned
recorders. Task authorization belongs to the calling agent's instructions.
Semantic frame binding requires one active accessibility frame with the target
title, process ID and dimensions. Missing identity evidence clears the semantic
tree; image-disabled missions fail closed.
Visual mutations with requested restoration are rejected until an
observable baseline and restoration route are supported.

`Final state: Restore …` records initial toggle, editable-text and numeric
values before mutation and restores changed settings at terminal finalization.
Restoration is bounded;
unavailable controls and user takeover are reported. Existing apps stay open.
Explicitly launched apps are run-owned and cleaned up at completion/cancellation.

### Evidence and checks

Results link to `run.json`, `events.jsonl`, `summary.md`, a contact sheet,
checkpoint/failure frames and requested recordings. Checks use `deterministic`
for explicit Assert measurements or `agent`/`pending` for Expect requests.
Jev's execution readiness is labelled separately as execution progress. It
certifies no appearance, screen-correctness or temporal result. Restoration uses
deterministic comparisons. API and observation failures remain execution errors.

`Capture: screenshot` requests before/after checkpoints for that milestone.
Every Expect gets a final result screenshot, including with images=never.
Image decisions, requested video frames and failure diagnostics are additional
explicitly labelled captures. `images=never` disables remote images; local
checkpoints and diagnostics still follow this capture policy.

Delivery acknowledgments establish input delivery. Fresh accessibility states
or images establish observed effects. A toggle change and displaced content do
not establish animation smoothness: retain video/temporal evidence for review.
Media timing estimates are labelled as estimates when capture-clock metadata is
unavailable. Protocol timestamps alone establish no rendered outcome.

## One multi-step API

### Mixed accessibility and visual execution

The local mission loop prefers relevant accessible controls and exact text/value
updates. Missing controls and unavailable accessibility use image-grounded click,
right/double click, exact-literal text replacement, hover, scroll and drag actions,
plus bounded navigation keys. Target: is an optional grounding hint; a screenshot
mission can navigate without it. Images: never disables visual fallback explicitly.

Jev sees the delivered action, milestone instruction and named before/current
screenshots to judge local execution progress. These observations include yes/no/
uncertain probabilities and stay distinct from Assert measurements and pending
Expect review. Pixel change alone supplies no success verdict. A bounded wait
recaptures delayed effects; an unresolved or repeated interaction pauses with
evidence. Compound input with uncertain delivery fails with its delivered steps
and is not replayed automatically. Window identity, geometry, focus and frame
freshness are checked before image-grounded input.

Visual text uses exact Values/quoted literals; Jev selects a literal and field.
The executor clicks the field, selects its existing text and types that literal.
Restoration still requires observable semantic baselines; visual mutations with
requested automatic restoration fail before input. An unavailable semantic Assert
stays unavailable/failed even when visual execution succeeds.

Markdown `run` missions are the multi-step API. The older `goal`, `plan`, and
`desktop-plan` CLI have been removed. Their parameters are rejected; migrate
interactions to numbered mission instructions and explicit measurements to Assert.

## Primitives

Use primitives for one simple action or diagnostics. Semantic targets use `id`
or `role`/`name`; visual targets use `description`; coordinates are a fallback.

| Operation | Main fields |
| --- | --- |
| `observe` | `app`, `window`, `include=[windows,layers,tree,screenshot]`, tree caps |
| `act` | `action`, target, action-specific data |
| `find` | app/window, target description or semantic selector |
| `wait` | window/tree/idle condition, timeout |
| `screenshot` | window selector or explicit region |

Actions: click, type, key, scroll, hover, focus, close, launch, touch, drag,
resize, move and set_value. Type supports GUI fields; keys use `wtype` syntax
such as `ctrl+shift+t`. Pointer input uses the persistent Rust Wayland helper.
Cross-output drags currently return `action_not_supported`.

Screenshots use grim region capture and need a visible window. Overlapping
windows can enter the image. Qt requires accessibility enabled; custom QML
controls may require pointer activation. Quickshell layers may expose no AT-SPI
children; use layer observation and visual targeting.

Terminal text capture, terminal predicates, shell commands, tmux/WezTerm APIs and
Neovim RPC are outside this desktop-only tool.

## Errors

Errors have `ok=false`, a machine-readable `reason`, and `message`; optional
fields include candidates, failed milestone, evidence.
Examples include invalid_request, desktop_busy, window_not_found, stale_target,
target_not_found, uncertain, stalled, user_interrupted,
cancelled, timeout, recording_failed and restoration_failed. A paused run needs
review or explicit resume, not an unbounded retry loop.

## Jev and credentials

Jev receives relevant accessibility state, task context and configured images.
Image/Box features are prototype-grade. Box always produces a location, so
presence is checked in the same batch before using it. Images are normalized to
280–1568 pixels per side while original captures remain intact.

Supply `TYPESAFE_API_KEY` or `TYPESAFE_API_KEY_COMMAND` through the MCP environment,
or desktop-mcp's config. `typesafe_api_key_command` accepts JSON argv. The provider
runs without a shell; keys are excluded from logs and evidence. Doctor reports
only the generic credential source.
