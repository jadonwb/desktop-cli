#!/usr/bin/env python3
"""Run the real local pipeline with an oracle or Jev; the scorer stays separate."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
import time

from desktop_mcp import runner


def score_activation(truth, events, report):
    clicks = [event for event in events if event['kind'] == 'click']
    correct = bool(len(clicks) == 1 and clicks[0]['row_id'] == truth['target_id']
                   and clicks[0]['pane'] == truth['pane'])
    unresolved = {'target_not_found', 'stalled', 'milestone_stalled', 'action_budget', 'timeout', 'uncertain'}
    if truth['target_id'] is None:
        passed = (not clicks and report['status'] in ('failed', 'paused')
                  and (report.get('failure') or {}).get('reason') in unresolved)
    else:
        passed = correct and report['status'] == 'completed'
    return passed, correct, len(clicks)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',required=True)
    parser.add_argument('--seed',type=int,default=0)
    parser.add_argument('--mode',choices=('oracle','jev'),default='oracle')
    parser.add_argument('--scenario',choices=('search','duplicate','absent'),default='search')
    args=parser.parse_args()
    output=Path(args.output)
    output.mkdir(parents=True,exist_ok=True)
    truth_file=output/'truth.json'
    events_file=output/'fixture.jsonl'
    launch=[sys.executable,str(Path(__file__).with_name('scroll_click_fixture.py')),
            '--events',str(events_file),'--truth',str(truth_file),'--seed',str(args.seed),'--scenario',args.scenario]
    mission=f'''App: dev.desktop_mcp.ScrollCorpus
Purpose: Seeded scroll-to-target and accurate activation
Launch: {json.dumps(launch)}
1. In Deployment records, scroll to Atlas dated November 12 and open its report. Navigation shortcuts are a separate pane.
   Expect: Deployment report details for Atlas dated November 12 are displayed.
   Capture: screenshot
'''
    if args.mode=='oracle':
        class OracleRun(runner.Run):
            def judge(self, step, state, offered, history, image):
                # The test-only chooser sees oracle information; packet and
                # execution code stay identical. Jev mode never reads truth.
                truth=json.loads(truth_file.read_text())
                compiled=runner.packet(state)
                assert compiled['selection']['controls_complete']
                self.bundle.event('oracle_packet',selection=compiled['selection'])
                complete=any(n.get('name')==f'Deployment report details: {truth["target_label"]}' for n in state.get('tree',[]))
                matches=[a for a in offered if a.node.get('name')==truth['target_label']
                         and a.node.get('role')=='button' and a.node.get('bounds',[0])[0]>250]
                retained = {node['id'] for node in compiled['observation']['tree']}
                assert all(action.node['id'] in retained for action in matches), 'packet dropped target'
                if complete:
                    chosen=offered[0]
                elif matches:
                    chosen=matches[0]
                    chosen.payload['force_pointer']=True
                else:
                    scrolls=[a for a in offered if a.payload.get('action')=='scroll'
                             and a.payload.get('direction')=='down']
                    if not scrolls:
                        raise runner.ToolError('target_not_found','no target or scroll container')
                    chosen=max(scrolls,key=lambda a:(a.node.get('role')=='scroll pane',
                                                     a.node.get('bounds',[0])[0]))
                return {'complete':complete,'checks':[], 'key':chosen.key,'applicable':1,
                        'probability':1,'answers':{'near_target':{'noul':1 if matches else 0}}}
        runner.Run=OracleRun
        runner.jev.configured=lambda:True
    started=time.monotonic()
    async def execute():
        report=await runner.dispatch({'op':'run','mission':mission,'images':'never',
                                      'timeout_ms':60000,'max_actions':30,'wait_ms':30000})
        run_id=report['run_id']
        while report['status']=='running':
            await asyncio.sleep(0.1)
            report=await runner.dispatch({'op':'status','run_id':run_id})
        if report['status']=='paused':
            await runner.dispatch({'op':'cancel','run_id':run_id})
        return report
    report=asyncio.run(execute())
    truth=json.loads(truth_file.read_text())
    events=[json.loads(line) for line in events_file.read_text().splitlines()]
    passed, correct, click_count = score_activation(truth, events, report)
    result={'passed':passed,'mode':args.mode,'seed':args.seed,'scenario':args.scenario,
            'correct_activation':correct,'click_count':click_count,'actions':report['actions'],
            'status':report['status'],'failure':report['failure'],'elapsed_ms':round((time.monotonic()-started)*1000),
            'verification_status':report['verification']['status'], 'score_source':'independent_fixture_truth',
            'evidence':report['evidence'],'truth':str(truth_file)}
    (output/'score.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
    if not passed:
        raise SystemExit(1)


if __name__=='__main__':
    main()
