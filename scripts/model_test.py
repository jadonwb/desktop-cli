#!/usr/bin/env python3
"""Model-in-the-loop desktop test.

This starts a real OpenCode session with the unrestricted `desktop-tester`
agent and gives it a goal, not a click-by-click script. The goal is open-ended:
configure the workbench, filter logs, open and close a dialog. The test prints
each tool call as it happens, stops if the fixture disappears, and cleans up.

Run: uv run python scripts/model_test.py
"""

from __future__ import annotations

import atexit
import json
import os
import re
import selectors
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TITLE = f"desktop-mcp-workbench-{os.getpid()}"
EVENTS = Path(f"/tmp/opencode/desktop-mcp-workbench-{os.getpid()}.jsonl")
RAW = Path(f"/tmp/opencode/desktop-mcp-model-{os.getpid()}.jsonl")
ERR = Path(f"/tmp/opencode/desktop-mcp-model-{os.getpid()}.err")
MODEL = "deepseek/deepseek-flash"
TIMEOUT = 240
PASSED = 0
FAILED = 0
FIXTURE: subprocess.Popen | None = None
MODEL_PROCESS: subprocess.Popen | None = None
SESSION_ID: str | None = None
_SESSION_STOPPED = False
SESSION_TITLE_PREFIX = "desktop-mcp model"


def announce(what: str, detail: str) -> None:
    if shutil.which("opencode-announce"):
        subprocess.run(["opencode-announce", what, detail], check=False)


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"  PASS  {name}" + (f"  ({detail})" if detail else ""), flush=True)
    else:
        FAILED += 1
        print(f"  FAIL  {name}" + (f"  ({detail})" if detail else ""), flush=True)


def clients() -> list[dict]:
    try:
        return json.loads(subprocess.check_output(["hyprctl", "-j", "clients"], text=True))
    except Exception:
        return []


def _run_quiet(argv: list[str], timeout: int = 15) -> None:
    try:
        subprocess.run(
            argv,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def list_sessions() -> list[dict]:
    try:
        output = subprocess.check_output(
            ["opencode", "session", "list", "--format", "json"],
            text=True,
            timeout=15,
        )
        data = json.loads(output)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    if isinstance(data, dict):
        data = data.get("data", [])
    return data if isinstance(data, list) else []


def cleanup_orphan_sessions() -> int:
    """Interrupt and delete every prior model-test session.

    Server-side sessions outlive `opencode run`, so a killed client can leave a
    session running. This runs before every model test and is also available as
    `python scripts/model_test.py --cleanup`.
    """
    removed = 0
    for session in list_sessions():
        session_id = str(session.get("id") or "")
        title = str(session.get("title") or "")
        if not session_id or not title.startswith(SESSION_TITLE_PREFIX):
            continue
        _run_quiet(["opencode", "api", "post", f"/api/session/{session_id}/interrupt"])
        _run_quiet(["opencode", "session", "delete", session_id])
        print(f"  [cleanup] removed orphan session {session_id} ({title})", flush=True)
        removed += 1
    return removed


def interrupt_session() -> None:
    """Interrupt and delete the server-side session, not just the client."""
    global _SESSION_STOPPED
    if not SESSION_ID or _SESSION_STOPPED:
        return
    _SESSION_STOPPED = True
    _run_quiet(["opencode", "api", "post", f"/api/session/{SESSION_ID}/interrupt"])
    _run_quiet(["opencode", "session", "delete", SESSION_ID])
    print(f"  [cleanup] interrupted and deleted session {SESSION_ID}", flush=True)


def fixture_pids() -> list[int]:
    """Real fixture processes only; never a shell that mentions the script."""
    pids: list[int] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            argv = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        args = [part.decode(errors="ignore") for part in argv if part]
        if len(args) < 2 or "python" not in Path(args[0]).name:
            continue
        if any(arg.endswith("/ui_workbench.py") or arg == "ui_workbench.py" for arg in args):
            pid = int(entry.name)
            if pid not in (os.getpid(), os.getppid()):
                pids.append(pid)
    return pids


def cleanup() -> None:
    global FIXTURE, MODEL_PROCESS
    interrupt_session()
    model = MODEL_PROCESS
    MODEL_PROCESS = None
    if model is not None and model.poll() is None:
        model.kill()
        try:
            model.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
    for window in clients():
        if window.get("class") == "ui_workbench.py" and str(window.get("title", "")).startswith("desktop-mcp"):
            subprocess.run(
                ["hyprctl", "dispatch", f'hl.dsp.window.close({{window="address:{window["address"]}"}})'],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    process = FIXTURE
    FIXTURE = None
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
    for pid in fixture_pids():
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def _signal(signum: int, _frame) -> None:
    cleanup()
    raise SystemExit(128 + signum)


atexit.register(cleanup)
signal.signal(signal.SIGINT, _signal)
signal.signal(signal.SIGTERM, _signal)


def wait_for_window(timeout: float = 8.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(window.get("title") == TITLE for window in clients()):
            return True
        time.sleep(0.1)
    return False


def read_events() -> list[dict]:
    if not EVENTS.exists():
        return []
    rows = []
    for line in EVENTS.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def stream_model(goal: str) -> tuple[list[dict], list[dict], list[dict], str]:
    """Run the model, print a compact live trace, return calls/raw/events/text."""
    global SESSION_ID
    prompt = (
        f"A multi-page GTK workbench is open with the title {TITLE!r}. "
        "The AT-SPI app name is ui_workbench.py. "
        "Prefer the desktop MCP tool. In Code Mode call "
        "`tools.desktop.desktop(...)`. Shell is available for diagnostics, but "
        "do not use shell, files, or other tools to perform the task itself. "
        "Do not ask questions. "
        f"{goal} Report the exact observed values."
    )
    command = [
        "opencode",
        "run",
        "--format",
        "json",
        "--archived",
        "--auto",
        "--agent",
        "desktop-tester",
        "--model",
        MODEL,
        "--title",
        f"desktop-mcp model {TITLE}",
        prompt,
    ]
    process = subprocess.Popen(
        command,
        cwd=str(ROOT),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=1,
    )
    global MODEL_PROCESS
    MODEL_PROCESS = process
    selector = selectors.DefaultSelector()
    assert process.stdout is not None
    selector.register(process.stdout, selectors.EVENT_READ)

    events: list[dict] = []
    calls: list[dict] = []
    raw_tools: list[dict] = []
    texts: list[str] = []
    started = time.monotonic()
    last_output = started
    fixture_alive = True

    while process.poll() is None:
        if time.monotonic() - started > TIMEOUT:
            print("  [watchdog] model timeout", flush=True)
            process.kill()
            break
        if not any(window.get("title") == TITLE for window in clients()):
            print("  [watchdog] fixture window disappeared", flush=True)
            fixture_alive = False
            process.kill()
            break
        if time.monotonic() - last_output > 45:
            print("  [watchdog] no model output for 45s", flush=True)
            process.kill()
            break
        for _key, _mask in selector.select(timeout=1.0):
            line = process.stdout.readline()
            if not line:
                break
            last_output = time.monotonic()
            try:
                event = json.loads(line)
            except ValueError:
                print(f"  [log] {line.strip()[:180]}", flush=True)
                continue
            events.append(event)
            session_id = event.get("sessionID")
            if session_id and not SESSION_ID:
                SESSION_ID = str(session_id)
                print(f"  [session] {SESSION_ID}", flush=True)
            if event.get("type") == "text":
                text = event.get("part", {}).get("text")
                if text:
                    texts.append(text)
                    print(f"  [text] {text.strip()[:180]}", flush=True)
            elif event.get("type") == "tool_use":
                part = event.get("part", {})
                raw_tools.append({"tool": part.get("tool"), "input": part.get("input")})
                nested = (part.get("metadata", {}).get("metadata") or {}).get("toolCalls", [])
                for call in nested:
                    calls.append(call)
                    tool_input = call.get("input") or {}
                    summary = {
                        key: tool_input[key]
                        for key in ("op", "action", "app", "target", "text", "value")
                        if key in tool_input
                    }
                    print(f"  [tool] {call.get('tool')} {json.dumps(summary)[:220]}", flush=True)
                if not nested:
                    print(f"  [tool] {part.get('tool')} (no nested desktop call)", flush=True)

    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
    selector.close()
    if not fixture_alive:
        print("  fixture was closed during the run", flush=True)
    MODEL_PROCESS = None
    return calls, raw_tools, events, "\n".join(texts)


def main() -> int:
    global FIXTURE
    if "--cleanup" in sys.argv[1:]:
        removed = cleanup_orphan_sessions()
        print(f"removed {removed} orphan session(s)")
        return 0
    cleanup_orphan_sessions()
    cleanup()
    EVENTS.unlink(missing_ok=True)
    RAW.unlink(missing_ok=True)
    ERR.unlink(missing_ok=True)
    announce(
        "Testing model control",
        "A multi-page workbench will open and the agent will drive it. You can watch the trace.",
    )
    FIXTURE = subprocess.Popen(
        [
            "python3",
            str(ROOT / "scripts" / "ui_workbench.py"),
            "--events",
            str(EVENTS),
            "--title",
            TITLE,
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=ERR.open("wb"),
    )
    try:
        if not wait_for_window():
            check("fixture opens", False, f"no window titled {TITLE}")
            return 1
        check("fixture opens", True, TITLE)

        goal = (
            "Configure the workbench: set Workspace to 'atlas', enable sync, set "
            "Threshold to 75, choose Mode Beta, and Save. Then go to Logs, filter "
            "for 'error', and report Matches. Then open the Details dialog and close "
            "it. Use the controls you discover from observe. Report the saved "
            "settings line, the Matches count, and that the dialog closed."
        )
        calls, raw_tools, events, text = stream_model(goal)
        RAW.write_text("\n".join(json.dumps(event) for event in events))

        nested = [call.get("tool") for call in calls]
        check("desktop calls present", bool(calls), f"{len(calls)} nested calls")
        check(
            "only desktop nested",
            bool(nested) and all(name == "desktop.desktop" for name in nested),
            ",".join(sorted(set(map(str, nested)))),
        )
        executions = [item for item in raw_tools if item.get("tool") == "execute"]
        direct = [item for item in raw_tools if item.get("tool") in ("desktop", "desktop_desktop")]
        other = [
            item["tool"]
            for item in raw_tools
            if item.get("tool") not in ("execute", "desktop", "desktop_desktop")
        ]
        check("no shell or other tool", not other, ",".join(map(str, other)))
        check("few model round trips", len(executions) + len(direct) <= 3, f"{len(executions)} execute calls")

        actions = []
        for call in calls:
            tool_input = call.get("input") or {}
            actions.append(tool_input.get("op") or tool_input.get("action") or "")
        check(
            "observe and act steps",
            "observe" in actions and "click" in actions and "type" in actions,
            " -> ".join(actions),
        )

        events = read_events()
        saved = next((event for event in events if event.get("event") == "save"), None)
        check(
            "settings saved",
            saved is not None
            and saved.get("workspace") == "atlas"
            and saved.get("sync") is True
            and saved.get("mode") == "Beta"
            and abs(float(saved.get("threshold", -1)) - 75) < 0.1,
            str(saved),
        )
        filtered = next((event for event in events if event.get("event") == "filter" and event.get("text") == "error"), None)
        check("logs filtered", filtered is not None and filtered.get("matches") == 8, str(filtered))
        check(
            "threshold set",
            any(event.get("event") == "threshold" and abs(float(event.get("value", -1)) - 75) < 0.1 for event in events),
        )
        check(
            "dialog opened and closed",
            any(event.get("event") == "dialog_open" for event in events)
            and any(event.get("event") == "dialog_close" for event in events),
        )
        check(
            "final text reports result",
            bool(re.search(r"Matches:\s*8", text))
            and bool(re.search(r"Settings saved:.*atlas", text)),
            text.strip().splitlines()[-1][:180] if text.strip() else "",
        )
    finally:
        cleanup()
    print(f"\n{PASSED} passed, {FAILED} failed")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
