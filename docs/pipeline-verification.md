# Pipeline verification — 2026-11-14

## Current execution/adjudication contract

The calling agent owns UI/temporal verdicts. Jev supplies execution progress;
code owns explicit Assert measurements. Expect checks return pending with
evidence. See [execution-and-verification.md](execution-and-verification.md).
Latest correction validation: 226 tests; full mission 14 actions, 8 measurements
passed, 8 agent checks pending and 2 recordings; canvas 2 actions and 2 pending
checks. These execution results replace the old model-adjudicated completion
contract used by the historical runs below.

## Verified on this machine

- Isolated Hyprland 0.57.1: private runtime, session and accessibility buses;
  nested host surface removed before input; FALLBACK headless capture works.
- Full synthetic Jev mission: 8 milestones, 14 actions, original toggle restored;
  both scroll directions, two recordings with 48 and 50 extracted frames.
- Local wf-recorder 0.6.0 extracted from an Arch-signature-verified package;
  `DESKTOP_MCP_WF_RECORDER_BINARY` selects it without system installation.
- Recording clock alignment is estimated; frame extraction retains source PTS.
- Platform wheel: bundled helper, disposable pipx install/reinstall/uninstall,
  system PyGObject import; doctor 15 pass, 0 fail, 1 warning.
- Rust: 3 tests pass; formatting check passes. Python: 210 tests pass.
- Seeded oracle search: 3/3 correct, exactly one activation, 1–3 actions,
  2.239–3.378 seconds including startup/finalization. Duplicate-pane oracle: 3/3.
- Absent-target oracle: zero clicks, bounded milestone_stalled after 20 actions.

## Open findings and limits

- Safety re-review `art_cbe59f9d` identified finalization, pause monitoring,
  frame/scroll scope and runtime-isolation gaps. Corrections and
  focused negative tests are implemented. Targeted independent re-review cleared
  seven of eight findings; the remaining frame-title-only binding was corrected
  to require one active frame with matching process ID, title and dimensions.
   Four additional frame-binding cases pass; its full isolated mission passed
   (`run_14c65b30bfe94b6c89b1563eaac27cb7`, 14 actions with restoration/video).
  The full isolated mission passed again after the earlier fixes, 14 actions
  with restoration (`run_f3cc9e84627e445a9313315e2d032337`). The wheel was rebuilt
  and its pipx lifecycle smoke passed again.
- Initial Jev duplicate-pane trials: 0/3 correct; navigation shortcut activated
  in every trial. No false completion. This blocks a production-readiness claim.
   Both pane controls received only window-title context. Integrated `context.py`
   derives pane headings without fixture keywords. Atomic section judgments gate
   actions; one bounded retry can narrow the packet/candidates to accepted
   sections. Global navigation remains unrestricted by section. Nested list/bar
   scroll candidates use the enclosing scroll pane to avoid duplicate choices.
   Latest scoped live trials: zero wrong clicks, 2/3 correct activations, 0/3
   completions (all uncertain). Fixture result labels explicitly identify
   deployment-report details. One correct-result judgment was 0.76 and its
   subject-fit judgment 0.84, below the unchanged 0.85 completion threshold.
   Further prompt/threshold fitting to these three seeds is deferred.
   The main mission passed again with integrated scoping: 14 actions,
   restoration and video (`run_bb026416e3514cc5ad0fe4ae952c80a7`).
   The latest bundled wheel passed pipx install/reinstall/uninstall.
- These are development seeds, not an accuracy estimate or held-out corpus.
- Physical input monitor tested with synthetic events only; real input devices
  remain unopened. Isolation is a display/input boundary, not a file sandbox.
- Cross-output drags, ws205 wheel/glibc compatibility, scale/race/canvas corpus,
   broad frozen-packet replay and latency distributions remain unverified.
- Evidence: full mission run_8eb2fe8ee80641c0bcf829900601a181 under
  `~/.local/state/desktop-mcp/isolated/ee9cb3fdade747a994be451a00a3e208/state/desktop-mcp/runs/`.
- Trial logs: `/tmp/opencode/desktop-mcp-{oracle,jev}-benchmark.log`,
  `/tmp/opencode/desktop-mcp-oracle-{duplicate,absent}.log`.
- Latest scoped results: `/tmp/opencode/desktop-mcp-jev-scoped-benchmark-v2.log`
  and `/tmp/opencode/desktop-mcp-isolated-mission-scoped-v2.log`.
- Frozen synthetic packets can be rerun with `scripts/replay_packet.py`;
  `--pane-context` evaluates the heading-context variant without desktop input.
- Source distribution successfully rebuilt a bundled platform wheel in a fresh
  build directory; Cargo sources and lockfile are included.
