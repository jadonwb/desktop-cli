# What desktop-mcp is for

This is the product definition. Design changes are judged against it and its
acceptance scenarios, not against the code as it happens to be. Tuning values
and past decisions are recorded in [decisions.md](decisions.md).

## Purpose

One fast tool an agent uses to test and drive desktop UI apps. The agent writes
a script; the tool runs it on the live UI without the agent in the loop; the
agent judges the results.

- **The agent writes the script.** A Markdown mission states what to do and
  what should be true or visible afterwards. Each test is new: the app under
  development changes between runs, so a script is written for the current
  state of the app and is not expected to run twice.
- **The tool runs it, fast.** Steps the agent can state exactly (a key, a typed
  string, a named control, an app to launch) are done by code. Steps that need
  judgment because the UI isn't fully known in advance (find the setting,
  scroll until a section appears, decide a step is finished) are judged by Jev
  in milliseconds. No LLM sits between actions.
- **Results go back as evidence.** Anything measurable is checked by code and
  reported pass/fail. How the UI looks or behaves is returned to the agent as
  frames, frame sequences and timelines for it to judge. Jev never decides
  whether a test passed.

## Principles

1. One MCP tool, `desktop`, for everything on the desktop outside the browser.
2. First-run reliability on an unfamiliar UI matters more than anything else.
3. Code does what is exact; Jev answers concrete judgments; code turns those
   answers into actions (TypeSafe's "judgments from Jev, decisions in code").
4. The visual path is first-class. Accessibility is used when present because
   it is faster and factual; a fully inaccessible app must still work.
5. Tests run isolated from the user's session by default and never fight the
   user for input.
6. Simple and production grade: few dependencies, one install, no leftover
   compatibility code.

## Out of scope

- Browser DOM automation (a separate browser tool covers it).
- Shell command execution. A terminal may be launched as the app under test;
  scripted TUI work belongs in tmux.
- Record-and-replay of previous runs.
- Human-in-the-loop capture and annotation (Scrawl covers that half).

## Acceptance scenarios

Each scenario is a mission against an app the tuning did not see. A run
passes when the app's own event log or state confirms the outcome. Runs are
repeated to measure reliability, not to tune against.

1. **Settings change.** Navigate nested settings, toggle a setting, confirm
   it with an Assert, restore it with explicit steps.
2. **Scroll and transition.** Scroll a page without accessibility until a
   named section is visible. Report when it appeared and how long the
   transition took, with frames for the agent to judge.
3. **Inaccessible app.** Click, type an exact value, scroll and drag on a
   custom-drawn UI with accessibility disabled.
4. **Terminal app.** Launch foot running nvim with the prepared config
   `scripts/fixtures/nvim/init.lua`: open a floating file picker with a
   command, filter it by typing, open the match, and return frames of each
   state. `scripts/eval.py nvim`.
5. **Absent target.** A step whose target doesn't exist pauses without
   delivering any input.
6. **Real apps**, checked by their visible state. Neither exposes controls to
   accessibility, so both run on the image-grounded path.
   - omacalc (click-heavy): compute 389 × 414 on its keypad. `scripts/eval.py
     omacalc`; the final frame shows 161046.
   - Aether: open the Presets list, choose Nord, switch the palette mode to
     Light. `scripts/eval.py aether`.
   - omawrite (tiny corner controls and an app dialog): type a line, press the
     small save icon, and complete the app's own Save File dialog.
     `scripts/eval.py omawrite`.

7. **Held-out app, never used while tuning:** zenity, third-party GTK3 with
   real accessibility. `zenity --scale` exposes a slider, so the value is set
   exactly and confirmed by code (`scripts/eval.py zenity`, 1 action, 1 Jev
   call). It guards against tuning everything to the apps above.

## Measures

- Pass rate per scenario over repeated isolated runs.
- Wrong inputs delivered (should be zero).
- Run time, Jev calls and actions per milestone.
