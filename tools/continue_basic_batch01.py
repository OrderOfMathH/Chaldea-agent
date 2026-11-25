"""Continue completed basic battles through the existing same-family batch runner.

Default writes a command draft only. --execute requires a committed settlement
and a released owner; existing APIs create the next generation and run rounds.
"""
from pathlib import Path
import argparse,json,sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'dev/fgo_automata'),str(ROOT/'dev/codex_bridge')]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--completed-task',required=True)
    p.add_argument('--rounds',type=int,required=True,choices=range(1,11))
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--root',default=str(ROOT/'dev/codex_bridge/runs/tasks'))
    p.add_argument('--request-id');p.add_argument('--authorization-ref')
    p.add_argument('--install');p.add_argument('--instance',type=int)
    p.add_argument('--execute',action='store_true')
    args=p.parse_args()
    if args.execute and any(v is None or v=='' for v in
            (args.request_id,args.authorization_ref,args.install,args.instance)):
        p.error('--execute requires request-id, authorization-ref, install and instance')
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    draft=dict(status='draft_no_task_or_owner_created',completed_task=args.completed_task,
        additional_rounds=args.rounds,initial_scene='battle_result',same_family_only=True,
        resources='existing shared budget; only blue item104, cumulative maximum3',
        calls=['run_basic_batch01.next_generation','run_basic_batch01.run'])
    (out/'draft.json').write_text(json.dumps(draft,ensure_ascii=False,indent=2),encoding='utf8')
    if not args.execute:
        print(json.dumps(draft,ensure_ascii=False));return
    from task_service import TaskService
    from task_bootstrap import write
    from run_basic_batch01 import next_generation,run
    service=TaskService(args.root);stage='next_generation';next_task=None
    try:
        task=next_generation(service,args.completed_task,args.request_id+'-first')
        next_task=task['task_id'];write(out/'first-next-task.json',task)
        stage='run'
        result=run(service,next_task,args.rounds,args.request_id,args.authorization_ref,
            args.install,args.instance,out,initial_scene='battle_result')
        write(out/'result.json',result)
    except Exception as exc:
        write(out/'failure.json',dict(status='failed',stage=stage,completed_task=args.completed_task,
            next_task=next_task,error_type=type(exc).__name__,error=str(exc)))
        raise
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
