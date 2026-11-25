"""02 read-only shared semantic review CLI; no UI, model, or device APIs."""
import argparse
import json
from pathlib import Path
import sys

APP=Path(__file__).resolve().parents[1]/'dev/fgo_automata'
sys.path.insert(0,str(APP))

from turn_plan import migrate_with_report,review_plan,save_reviewed_plan
from execution_handoff import build_request,write_request
from script_input import digest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--handoff-dir',type=Path)
    parser.add_argument('--save-as',type=Path,help='用原保存入口另存/重载/预检；不自动确认或执行')
    parser.add_argument('--first',type=int);parser.add_argument('--last',type=int)
    args=parser.parse_args()
    try:
        raw=json.loads(args.plan.read_text(encoding='utf-8-sig'))
        migrated=migrate_with_report(raw);plan=migrated['plan']
        scope=None
        if args.first is not None or args.last is not None:
            if args.first is None or args.last is None:raise ValueError('first和last必须一起给出')
            scope=dict(first_turn=args.first,last_turn=args.last,plan_sha256=digest(plan))
        receipt=save_reviewed_plan(plan,args.save_as,scope) if args.save_as is not None else None
        report=receipt['plan_review'] if receipt is not None else review_plan(plan,allowed_scope=scope)
        if receipt is not None:
            report['save_receipt']={k:v for k,v in receipt.items() if k not in ('plan_review','handoff')}
        report['migration']={k:v for k,v in migrated.items() if k!='plan'}
        if args.handoff_dir is not None:
            report['handoff_path']=str(write_request(build_request(plan,scope),args.handoff_dir))
    except (ValueError,KeyError,TypeError) as exc:
        report=dict(draft_saveable=False,configuration_complete=False,device_dispatch=False,
                    error=str(exc),diagnostics=getattr(exc,'diagnostics',[]))
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('draft_saveable=%s configuration_complete=%s device_dispatch=false'%(
        report['draft_saveable'],report['configuration_complete']))
    return 0 if report['draft_saveable'] else 2


if __name__=='__main__':sys.exit(main())
