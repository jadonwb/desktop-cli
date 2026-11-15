#!/usr/bin/env python3
"""One seeded fixture/harness, with isolated oracle and live-model modes."""
import argparse
import json
from pathlib import Path
import sys

from desktop_mcp import config
from desktop_mcp.isolation import IsolatedSession


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--mode',choices=('oracle','jev'),default='oracle')
    parser.add_argument('--seeds',type=int,default=3)
    parser.add_argument('--scenario',choices=('search','duplicate','absent'),default='search')
    args=parser.parse_args()
    key=config.get('typesafe_api_key') if args.mode=='jev' else ''
    results=[]
    for seed in range(args.seeds):
        with IsolatedSession() as session:
            output=session.evidence/'benchmark'
            try:
                session.command([sys.executable,str(Path(__file__).with_name('benchmark_worker.py')),
                                 '--output',str(output),'--seed',str(seed),'--mode',args.mode,
                                 '--scenario',args.scenario],env={**session.env,'TYPESAFE_API_KEY':key},timeout=120)
            except Exception:
                if not (output/'score.json').is_file():
                    raise
            results.append(json.loads((output/'score.json').read_text()))
    print(json.dumps({'passed':all(r['passed'] for r in results),'trials':results},indent=2))
    if not all(r['passed'] for r in results):
        raise SystemExit(1)


if __name__=='__main__':
    main()
