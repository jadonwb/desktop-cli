#!/usr/bin/env python3
"""One Markdown mission over MCP; fixture events verify what actually happened."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[1]
RESULT = next((arg.split('=', 1)[1] for arg in sys.argv if arg.startswith('--result=')), None)


async def main():
    visual_name = next((arg.split('=', 1)[1] for arg in sys.argv if arg.startswith('--name=')), 'Atlas')
    output = Path("/tmp/opencode") / f"desktop-mcp-mission-{os.getpid()}"
    output.mkdir()
    events = output / "fixture.jsonl"
    launch = [sys.executable, str(ROOT / "scripts/mission_fixture.py"), "--events", str(events)]
    mission = f'''App: dev.desktop_mcp.MissionFixture
Purpose: Test nested scrolling settings and both scrolling modes
Launch: {json.dumps(launch)}

1. Open Preferences and navigate to Scrolling settings.
   Expect: The Smooth scrolling check box is visible in the scrolling preferences page.
   Assert: {{"target":{{"role":"check box","name":"Smooth scrolling"}},"property":"present","equals":true}}
2. Disable Smooth scrolling.
   Expect: The Smooth scrolling check box is off.
   Assert: {{"target":{{"role":"check box","name":"Smooth scrolling"}},"property":"checked","equals":false}}
3. Open Document and scroll down in the synthetic document.
   Expect: A wheel input has moved the document down from its starting position.
   Assert: {{"target":{{"role":"scroll pane"}},"property":"scroll_delta","min":1}}
   Record: scrolling-disabled-down
4. Scroll back up in the synthetic document.
   Expect: A wheel input has moved the document up from its previous position.
   Assert: {{"target":{{"role":"scroll pane"}},"property":"scroll_delta","max":-1}}
5. Return to Scrolling settings through Preferences and enable Smooth scrolling.
   Expect: The Smooth scrolling check box is on.
   Assert: {{"target":{{"role":"check box","name":"Smooth scrolling"}},"property":"checked","equals":true}}
6. Open Document and scroll down in the synthetic document.
   Expect: A wheel input has moved the document down from its starting position.
   Assert: {{"target":{{"role":"scroll pane"}},"property":"scroll_delta","min":1}}
   Record: scrolling-enabled-down
7. Scroll back up in the synthetic document.
   Expect: A wheel input has moved the document up from its previous position.
   Assert: {{"target":{{"role":"scroll pane"}},"property":"scroll_delta","max":-1}}
8. Return to Scrolling settings through Preferences.
   Expect: The Smooth scrolling check box is visible in the scrolling preferences page.
   Assert: {{"target":{{"role":"check box","name":"Smooth scrolling"}},"property":"present","equals":true}}
'''
    if '--visual' in sys.argv:
        mission = f'''App: dev.desktop_mcp.MissionFixture
Purpose: Verify image grounding on a custom canvas
Launch: {json.dumps(launch)}
1. Navigate to Visual pad.
   Expect: The Visual control test custom canvas page is open.
2. Click the green Enable visual mode button in the canvas.
   Target: the green Enable visual mode button inside the dark canvas
   Expect: The canvas displays Visual mode ON.
'''
    if '--no-accessibility' in sys.argv:
        launch = [sys.executable, str(ROOT/'scripts/visual_fixture.py'), '--events', str(events)]
        mission = f'''App: dev.desktop_mcp.VisualFixture
Purpose: Exercise an entire application without accessibility
Launch: {json.dumps(launch)}
Values: {json.dumps({'name': visual_name})}
1. Click Open Editor to open the editor page.
   Expect: The Editor page is displayed.
2. Replace the Name field with the exact input name.
   Expect: The Name field displays the exact supplied input name.
3. Scroll down in the Document panel to reveal later rows.
   Expect: Later numbered document rows are visible.
4. Drag the Position slider knob to the right end marked 100%.
   Expect: Position displays 100%.
5. Click Home to return to the Home page.
   Expect: The Home page displays Open Editor.
'''
        if '--absent' in sys.argv:
            mission = f'''App: dev.desktop_mcp.VisualFixture
Purpose: Bound an absent visual target without substitute input
Launch: {json.dumps(launch)}
1. Click the Export archive button.
   Expect: The Export archive dialog is open.
'''
    if '--nvim' in sys.argv:
        workspace = output / "workspace"
        workspace.mkdir()
        for name in ("alpha.txt", "beta-notes.md", "beta.lua", "gamma.py"):
            (workspace / name).write_text(f"{name}\n")
        launch = ["foot", "--app-id", "dev.desktop_mcp.Nvim", "--working-directory", str(workspace),
                  "nvim", "-u", str(ROOT / "scripts/fixtures/nvim/init.lua"),
                  "--cmd", f"let g:fixture_events = '{events}'"]
        mission = f'''App: dev.desktop_mcp.Nvim
Purpose: Open, filter and use a floating file picker in Neovim
Launch: {json.dumps(launch)}
1. Open the file picker.
   Type: ":Files"
   Press: Return
   Expect: A floating window titled Files lists alpha.txt, beta-notes.md, beta.lua and gamma.py.
2. Filter the picker to the beta files.
   Type: "beta"
   Expect: The picker lists only beta-notes.md and beta.lua.
3. Open the first match.
   Press: Return
   Expect: beta-notes.md is open in the editor and the picker is closed.
'''
    if '--omacalc' in sys.argv:
        # A real app with no accessibility tree and no event log: the harness
        # checks completion; the frames are the evidence.
        mission = '''App: omacalc
Purpose: Compute 389 × 414 on the omacalc keypad
Launch: ["omacalc"]
1. Click the 3, 8 and 9 keys on the keypad, in that order.
   Expect: The display shows 389.
2. Click the multiply key.
   Expect: The display shows 389 followed by a multiplication sign.
3. Click the 4, 1 and 4 keys, in that order.
   Expect: The display shows 389 × 414.
4. Click the equals key.
   Expect: The display shows the result of the calculation.
'''
    if '--aether' in sys.argv:
        # Aether's web UI exposes no accessibility; everything is image-grounded.
        mission = '''App: Aether
Purpose: Change Aether's palette with a preset and the light mode
Launch: ["aether"]
1. Open the Presets list in the sidebar.
   Target: the Presets header in the sidebar
   Expect: Preset swatches such as Aether, Pina and Nord are shown in a grid.
2. Choose the Nord preset.
   Target: the Nord preset swatch in the Presets grid
   Expect: The palette below shows Nord's colours.
3. Switch the palette mode to Light.
   Target: the Light option of the Palette mode switch
   Expect: The Light palette mode is selected.
'''
    if '--omawrite' in sys.argv:
        # Tiny corner controls, then a dialog the app raises for itself.
        folder = output / "documents"
        folder.mkdir()
        mission = f'''App: omawrite
Purpose: Type into Omawrite and save the document through its corner button
Launch: ["omawrite"]
1. Type a line into the document.
   Type: "desktop-mcp wrote this line"
   Expect: The line appears in the document and the word count at the bottom right is no longer zero.
2. Save the document with the small save button in the bottom-left corner.
   Target: the small document icon at the bottom-left corner of the window
   Expect: A save dialog is open.
3. Choose a file name in the dialog and confirm.
   Type: "{folder}/notes.md"
   Press: Return
   Expect: The dialog closes and the document is saved.
'''
    if '--zenity' in sys.argv:
        # Held-out app: third-party GTK3 with real accessibility, never used while
        # tuning. An accessible slider means the value can be set exactly.
        mission = '''App: zenity
Purpose: Set an accessible slider to an exact value and confirm
Launch: ["zenity", "--scale", "--text=Set the level", "--value=0", "--print-partial"]
Values: {"Level": 73}
1. Set the slider to Level.
   Assert: {"target":{"role":"slider"},"property":"value","equals":73}
   Expect: The slider handle sits near three quarters and the value label reads 73.
'''
    (output / "mission.md").write_text(mission)
    session_keys = {'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS', 'AT_SPI_BUS_ADDRESS',
                    'HYPRLAND_INSTANCE_SIGNATURE', 'WAYLAND_DISPLAY', 'XDG_CONFIG_HOME',
                    'XDG_DATA_HOME', 'XDG_STATE_HOME', 'XDG_CACHE_HOME', 'DESKTOP_MCP_ISOLATED',
                    'QT_LINUX_ACCESSIBILITY_ALWAYS_ON', 'NO_AT_BRIDGE', 'GTK_A11Y',
                    'GTK_USE_PORTAL', 'GIO_USE_VFS', 'GSETTINGS_BACKEND', 'DESKTOP_MCP_WF_RECORDER_BINARY',
                    'DESKTOP_MCP_ISOLATION_HOST'}
    env = {k: v for k, v in os.environ.items() if k.startswith(("TYPESAFE_", "DESKTOP_MCP_")) or k in session_keys}
    params = StdioServerParameters(command="uv", args=["run", "--extra", "dev", "desktop-mcp"],
                                  cwd=str(ROOT), env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert [t.name for t in tools.tools] == ["desktop"]
            response = await session.call_tool("desktop", {"op": "run", "mission": mission,
                                                "images": "auto", "timeout_ms": 180000})
            envelope = json.loads(response.content[0].text)
            if "data" not in envelope:
                raise RuntimeError(envelope)
            data = envelope["data"]
            run_id = data["run_id"]
            # Test harness waits on a job; it supplies no intermediate UI actions.
            while data["status"] == "running":
                await asyncio.sleep(1)
                response = await session.call_tool("desktop", {"op": "status", "run_id": run_id})
                data = json.loads(response.content[0].text)["data"]
            (output / "result.json").write_text(json.dumps(data, indent=2))
            if RESULT:
                Path(RESULT).write_text(json.dumps(data))
            print(json.dumps({"output": str(output), **data}, indent=2), flush=True)
            if data["status"] == "paused":
                with (output / "fresh-observation.json").open("w") as diagnostic:
                    subprocess.run([sys.executable, "-c", "import json; from desktop_mcp import ops; print(json.dumps(ops.observe({'app':'mission_fixture.py','include':['tree'],'max_depth':14,'rich_tree':True})))"],
                                   stdout=diagnostic, stderr=subprocess.DEVNULL,
                                   stdin=subprocess.DEVNULL, timeout=10)
                await session.call_tool("desktop", {"op": "cancel", "run_id": run_id})
            if '--absent' in sys.argv:
                assert data['status'] in ('paused', 'failed') and data['actions'] == 0
                assert data['failure']['reason'] in ('target_not_found', 'uncertain')
                print('PASS: absent target returned a bounded unresolved result with zero input')
                return
            assert data["status"] == "completed", data.get("failure")
            bundle = Path(data["evidence"])
            assert (bundle/"contact-sheet.png").is_file()
            saved = json.loads((bundle/"run.json").read_text())
            assert saved["status"] == "completed", "completion published before evidence finalized"
            assert data['verification']['status'] == 'needs_agent_verification'
            assert saved['verification']['status'] == 'needs_agent_verification'
            assert len(data['verification']['agent_checks']) == len(saved['milestones'])
            for check in data['verification']['agent_checks']:
                assert check['status'] == 'pending'
                assert Path(check['evidence']['screenshot']).is_file()
            if '--zenity' in sys.argv:
                check = data['verification']['measurements'][0]
                assert check['status'] == 'passed', check
                assert check['observed'] == 73, check
                print('PASS: accessible slider set to exactly 73, confirmed by code')
                return
            if '--omawrite' in sys.argv or '--omacalc' in sys.argv or '--aether' in sys.argv:
                print('PASS: mission completed; inspect the frames for the result')
                return
            if not {'--visual', '--no-accessibility', '--nvim'} & set(sys.argv):
                assert len(data['verification']['measurements']) == 8
                assert all(check['status'] == 'passed' for check in data['verification']['measurements'])
                recordings = [r for step in saved['milestones'] for r in step.get('recordings', [])]
                assert len(recordings) == 2
                for recording in recordings:
                    assert recording['status'] == 'captured'
                    assert recording['sheets'] and all(Path(sheet).is_file() for sheet in recording['sheets'])
    log = [json.loads(line) for line in events.read_text().splitlines()]
    if '--no-accessibility' in sys.argv:
        assert any(e['kind']=='started' and e['accessibility']=='disabled' for e in log)
        assert any(e['kind']=='name' and e['value']==visual_name for e in log)
        assert any(e['kind']=='scroll' and e['offset']>0 for e in log)
        assert any(e['kind']=='position' and e['value']==100 for e in log)
        assert [e['page'] for e in log if e['kind']=='page'] == ['editor', 'home']
        print('PASS: accessibility-free click, text, scroll, drag and navigation independently observed')
        return
    if '--nvim' in sys.argv:
        kinds = [e['kind'] for e in log]
        assert 'picker_opened' in kinds, kinds
        assert [e for e in log if e['kind'] == 'filtered'][-1]['matches'] == ['beta-notes.md', 'beta.lua']
        assert [e['file'] for e in log if e['kind'] == 'opened'] == ['beta-notes.md']
        print('PASS: picker opened, filtered and used in Neovim, independently observed')
        return
    if '--visual' in sys.argv:
        assert any(e['kind']=='visual_mode' and e['enabled'] for e in log)
        print('PASS: custom control execution independently observed; appearance awaits agent review')
        return
    toggles = [event["checked"] for event in log if event["kind"] == "toggle"]
    assert toggles == [False, True], toggles
    for smooth in (False, True):
        wheel = [e for e in log if e["kind"] == "wheel" and e["smooth"] == smooth]
        assert any(e["dy"] > 0 for e in wheel) and any(e["dy"] < 0 for e in wheel), wheel
        scroll = [e for e in log if e["kind"] == "scroll" and e["smooth"] == smooth]
        assert scroll, f"no scroll effects in mode {smooth}"
    print("PASS: one mission, nested settings, two toggle transitions, both wheel directions and observed scroll effects")


if __name__ == "__main__":
    if '--isolated' in sys.argv:
        from desktop_mcp import config
        from desktop_mcp.isolation import IsolatedSession
        key = config.get('typesafe_api_key')
        with IsolatedSession() as session:
            env = {**session.env, 'TYPESAFE_API_KEY': key}
            args = [arg for arg in sys.argv[1:] if arg != '--isolated']
            print(session.command([sys.executable, __file__, *args], env=env, timeout=240))
    else:
        asyncio.run(main())
