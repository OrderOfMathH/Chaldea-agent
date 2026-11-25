"""Actual read-only preflight calls for the editor; never initializes fake execution."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parent


def review(saved, first, last, directory, intent='preflight',budget=None,launch_scope=None,run_generation=0,previous_task_id=None):
    sys.path.insert(0,str(ROOT.parent/'codex_bridge'))
    from editor_gateway import review as task_review
    return task_review(saved,first,last,directory,intent,budget=budget,launch_scope=launch_scope,
        run_generation=run_generation,previous_task_id=previous_task_id)



def main():
    p=argparse.ArgumentParser();p.add_argument('--saved',required=True);p.add_argument('--first',type=int,required=True)
    p.add_argument('--last',type=int,required=True);p.add_argument('--directory',required=True)
    p.add_argument('--intent',choices=['preflight','request_start','review_task','trial'],default='preflight');p.add_argument('--stop',action='store_true')
    p.add_argument('--budget')
    p.add_argument('--launch-scope');p.add_argument('--run-generation',type=int,default=0);p.add_argument('--previous-task-id')
    args=p.parse_args();folder=Path(args.directory);folder.mkdir(parents=True,exist_ok=True)
    try:
        if args.stop:
            sys.path.insert(0,str(ROOT.parent/'codex_bridge'));from stop import signal_stop
            report=json.loads((folder/'preflight.json').read_text(encoding='utf-8'))
            from task_service import independent_stop
            result=independent_stop(report['task_root'],report['task_id']) if report.get('task_id') else dict(status='no_task_bound',task_created=False)
        else:result=review(args.saved,args.first,args.last,folder,args.intent,
            json.loads(Path(args.budget).read_text(encoding='utf-8-sig')) if args.budget else None,
            args.launch_scope,args.run_generation,args.previous_task_id)
    except Exception as exc:result=dict(status='service_error',error=str(exc),device_dispatch=False,task_created=False)
    (folder/('stop-result.json' if args.stop else 'preflight.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
