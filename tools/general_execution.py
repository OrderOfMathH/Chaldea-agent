"""05/06 JSON entry for saved-plan preflight and explicit offline tasks."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'dev/fgo_automata'))
from execution_service import GeneralPlanService
from script_input import digest
from turn_plan import load_plan


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['capabilities','preflight','start','status','pause','stop'])
    p.add_argument('--directory',type=Path,required=True)
    p.add_argument('--saved',type=Path);p.add_argument('--first',type=int);p.add_argument('--last',type=int)
    p.add_argument('--expected',type=Path,help='Previous preflight JSON including binding')
    p.add_argument('--task-id');p.add_argument('--mode',choices=['production','offline'],default='production')
    p.add_argument('--output',type=Path)
    args=p.parse_args();api=GeneralPlanService(args.directory)
    try:
        if args.command=='capabilities':result=api.capabilities()
        elif args.command in ('preflight','start'):
            if not args.saved or args.first is None or args.last is None:raise ValueError('saved_and_explicit_scope_required')
            plan=load_plan(args.saved);scope=dict(first_turn=args.first,last_turn=args.last,plan_sha256=digest(plan))
            expected=json.loads(args.expected.read_text(encoding='utf-8-sig'))['binding'] if args.expected else None
            result=(api.preflight(args.saved,scope,expected) if args.command=='preflight' else
                    api.start_task(args.saved,scope,expected,mode=args.mode))
        else:
            fn={'status':api.task_status,'pause':api.pause_at_boundary,'stop':api.stop_task}[args.command]
            result=fn(args.task_id)
    except (ValueError,KeyError,TypeError,OSError) as exc:
        result=dict(status='blocked',errors=getattr(exc,'diagnostics',[dict(code='request_error',message=str(exc))]),
                    task_created=False,device_dispatch=False,game_actions=0)
    text=json.dumps(result,ensure_ascii=False,indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(text+'\n',encoding='utf-8')
    print(text)


if __name__=='__main__':main()
