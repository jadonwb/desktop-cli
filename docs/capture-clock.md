# Recording clock and hidden startup

Verified locally on 2026-11-14.

## Recording clock

- wf-recorder 0.6.0 receives compositor timestamps in `frame_handle_ready`.
  Its `write_loop` sets the first video frame to PTS zero and subsequent frames
  to the difference from that capture timestamp (audio is disabled here).
- Hyprland's screencopy implementation supplies `Time::steadyNow()` timestamps.
- The owned recorder enables `WAYLAND_DEBUG=client`; its log records screencopy
  `ready(seconds_hi, seconds_lo, nanoseconds)` events. This adds log IO, with
  no extra runtime dependency. Logs stay in the private evidence bundle.
- Capture timestamps must fall in the run's startup interval. Decoded video
  PTS must match relative capture timestamps within 2ms before the capture-clock
  anchor is used. Foreign epochs, missing logs or incompatible timelines retain
  an explicitly estimated mapping.
- Fixed `-r 60` invokes the recorder's FPS filter and resamples the capture
  timeline. Recording now preserves variable-rate source timestamps.
- The 2ms tolerance checks media timestamp correspondence. It is not an
  end-to-end latency guarantee, photon timestamp or measured input-effect time.

Sources: [wf-recorder main.cpp](https://github.com/ammen99/wf-recorder/blob/v0.6.0/src/main.cpp),
[frame-writer.cpp](https://github.com/ammen99/wf-recorder/blob/v0.6.0/src/frame-writer.cpp),
[Hyprland Screencopy.cpp](https://github.com/hyprwm/Hyprland/blob/main/src/protocols/Screencopy.cpp).

## Startup

The host launches the private compositor with a per-launch `no_focus` rule and
a unique hidden special workspace. Its wrapper creates a process group and a
PID file; a pidfd tracks this owned compositor for cleanup. Private environment
bindings remain separate from the host. The bootstrap output is removed and
its host surface must disappear before execution starts. No persistent host
configuration changes are needed. A running host Wayland session is still needed.

Three startup trials sampled host state 426 times, including 33 observations of
bootstrap windows. Focus, active workspace and existing geometry stayed intact;
every observed bootstrap window occupied its hidden special workspace.

Full isolated execution: 14 actions, 8 passed assertions, 8 pending agent checks,
2 recordings with validated capture-clock anchors. Evidence:
`~/.local/state/desktop-mcp/isolated/2043aaa70bac4331bd87a42938fc4443/state/desktop-mcp/runs/run_2aae5cdf65be40c0890bfa68c12c56c3`.
Appearance and animation verdicts remain agent-owned.

The custom-canvas check exposed a separate progress-tracking gap: its click
enabled the control, while unchanged accessibility state was reported as no
change. Visual actions now retain before/after pixel evidence and distinguish
image change from semantic change. A synthetic regression covers unchanged
accessibility with changed pixels. Subsequent mixed and accessibility-free live
missions passed; see [mixed-execution.md](mixed-execution.md). Pixel change itself
is not a correctness verdict.
