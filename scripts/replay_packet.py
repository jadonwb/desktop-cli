#!/usr/bin/env python3
"""Replay a captured synthetic pre-action state through the current judge."""
import argparse
import json
from pathlib import Path
import tempfile

from desktop_mcp import mission, runner
from desktop_mcp.context import pane_context
from desktop_mcp.evidence import Bundle


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--events', type=Path, required=True)
    parser.add_argument('--instruction', required=True)
    parser.add_argument('--expect', required=True)
    parser.add_argument('--pane-context', action='store_true')
    args = parser.parse_args()
    events = (json.loads(line) for line in args.events.read_text().splitlines())
    state = next(event['before'] for event in events if event['kind'] == 'action')
    if args.pane_context:
        state['tree'] = pane_context(state['tree'])
    spec = mission.parse(f'App: synthetic-replay\n1. {args.instruction}\nExpect: {args.expect}\n')
    root = Path(tempfile.mkdtemp(prefix='replay-', dir='/tmp/opencode'))
    run = runner.Run('replay', spec, Bundle('replay', root), images='never')
    offered = runner.candidates(state, spec)
    decision = run.judge(spec.milestones[0], state, offered, [], None)
    selected = next((action.label for action in offered if action.key == decision['key']), None)
    print(json.dumps({'selected': selected, 'probability': decision['probability'],
                      'applicable': decision['applicable'], 'complete': decision['complete'],
                      'pane_context': args.pane_context, 'evidence': str(run.bundle.path)}, indent=2))


if __name__ == '__main__':
    main()
