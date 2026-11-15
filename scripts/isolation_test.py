#!/usr/bin/env python3
"""Exercise input, AT-SPI and capture against the owned headless test session."""
import json
from pathlib import Path
import sys
import shutil

from desktop_mcp.isolation import IsolatedSession


def main():
    with IsolatedSession() as session:
        events = session.evidence/'fixture.jsonl'
        fixture = session.launch([sys.executable, str(Path(__file__).with_name('mission_fixture.py')),
                                  '--events', str(events), '--title', 'desktop-mcp-isolated-fixture'])
        session.wait_for(lambda: any(w.get('pid') == fixture.pid for w in
                         json.loads(session.command(['hyprctl', '-j', 'clients']))), 'fixture did not open')
        result = session.command([sys.executable, '-c', '''
import json,time
from desktop_mcp import ops
from desktop_mcp.backends import atspi
for _ in range(40):
    apps=atspi.apps()
    if 'python' in apps: break
    time.sleep(0.05)
assert apps == ['python'], apps
title='desktop-mcp-isolated-fixture'
state=ops.observe({'app':'python','include':['tree'],'max_depth':14,'rich_tree':True})
assert any(n.get('name')=='Preferences' for n in state['tree'])
clicked=ops.act({'app':'python','window':title,'action':'click',
                'target':{'role':'button','name':'Document'},'force_pointer':True})
time.sleep(0.2)
state=ops.observe({'app':'python','include':['tree'],'max_depth':14,'rich_tree':True})
panes=[n for n in state['tree'] if n['role']=='scroll pane']
assert len(panes)==1, panes
scrolled=ops.act({'app':'python','window':title,'action':'scroll',
                 'target':{'id':panes[0]['id'],'role':'scroll pane'},'direction':'down','amount':3})
time.sleep(0.4)
shot=ops.screenshot({'window':title})
print(json.dumps({'apps':apps,'click':clicked.get('method'),'scroll':scrolled.get('method'),'screenshot':shot['path']}))
'''])
        log = [json.loads(line) for line in events.read_text().splitlines()]
        assert any(e['kind']=='page' and e['name']=='document' for e in log)
        assert any(e['kind']=='wheel' and e['dy']>0 for e in log)
        assert any(e['kind']=='scroll' and e['position']>0 for e in log)
        assert session.headless()
        private_result = json.loads(result)
        screenshot = session.evidence/'fixture.png'
        shutil.copyfile(private_result['screenshot'], screenshot)
        private_result['screenshot'] = str(screenshot)
        print(json.dumps({'status':'passed','evidence':str(session.evidence),'private_result':private_result},indent=2))
    assert session.root is None
    assert all(p.poll() is not None for p in session.processes)


if __name__ == '__main__':
    from desktop_mcp.errors import ToolError
    try:
        main()
    except ToolError as exc:
        print(json.dumps(exc.envelope(), indent=2), file=sys.stderr)
        raise
