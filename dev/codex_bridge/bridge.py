"""CLI and checkpoint entrypoint over the exact same core as MCP."""
import argparse
import json
from pathlib import Path
import sys
import time
from core import Bridge
from fake import FakeExecutor,fixture,make_decision


def output(value):
    print(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False))


def demo(directory):
    b=Bridge(directory); b.initialize()
    with b.store.connect() as db: state=b.store.state(db)
    b.ingest_fake_observation(fixture(state))
    executor=FakeExecutor(); decisions=[]
    for _ in range(20):
        preview=b.preview_next_step()
        if not preview['allowed_actions']: break
        decision=make_decision(preview); decisions.append(decision)
        op=b.submit_decision(decision); result=b.run_pending(executor)
        if result['status']!='effect_confirmed': raise RuntimeError(result)
    final=b.get_state()
    if final['phase']!='succeeded' or final['cursor']!=10 or final['fake_dispatches']!=11:
        raise RuntimeError('synthetic T1 did not complete')
    Path(directory,'decisions.json').write_text(json.dumps(decisions,ensure_ascii=False,indent=2),encoding='utf-8')
    Path(directory,'events.json').write_text(json.dumps(b.get_events(0,100),ensure_ascii=False,indent=2),encoding='utf-8')
    Path(directory,'final-state.json').write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding='utf-8')
    return dict(status='synthetic_T1_passed',fake_dispatches=11,game_actions=0,
                cursor=10,phase=final['phase'],session=str(Path(directory).resolve()))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session',default=str(Path(__file__).parent/'runs/default'))
    p.add_argument('--monitor-directory')
    p.add_argument('--candidate-file',help='Existing 03 offline packet; never creates a capture receipt')
    sub=p.add_subparsers(dest='command',required=True)
    for name in ('init','state','observe','preview','plan','capabilities','stop','model-timeout','seed-fake','demo','schemas','monitor','candidates'):
        sub.add_parser(name)
    d=sub.add_parser('decide'); d.add_argument('file',type=Path)
    binding=sub.add_parser('bind-monitor'); binding.add_argument('file',type=Path)
    o=sub.add_parser('operation'); o.add_argument('id')
    e=sub.add_parser('events'); e.add_argument('--after',type=int,default=0); e.add_argument('--limit',type=int,default=50)
    ev=sub.add_parser('evidence'); ev.add_argument('id')
    worker=sub.add_parser('worker'); worker.add_argument('--once',action='store_true'); worker.add_argument('--seconds',type=float,default=30)
    args=p.parse_args()
    if args.command=='stop':
        from stop import signal_stop
        output(signal_stop(args.session));return
    b=Bridge(args.session,monitor_directory=args.monitor_directory,candidate_file=args.candidate_file)
    if args.command=='init': result=b.initialize()
    elif args.command in ('state','observe'): result=b.get_state()
    elif args.command=='preview': result=b.preview_next_step()
    elif args.command=='plan': result=b.load_plan_snapshot()
    elif args.command=='capabilities': result=b.get_capabilities()
    elif args.command=='monitor': result=b.read_monitor()
    elif args.command=='candidates': result=b.read_candidates()
    elif args.command=='bind-monitor': result=b.bind_monitor(json.loads(args.file.read_text(encoding='utf-8-sig')))
    elif args.command=='stop': result=b.stop_session()
    elif args.command=='model-timeout': result=b.model_timeout()
    elif args.command=='decide': result=b.submit_decision(json.loads(args.file.read_text(encoding='utf-8-sig')))
    elif args.command=='operation': result=b.get_operation(args.id)
    elif args.command=='events': result=b.get_events(args.after,args.limit)
    elif args.command=='evidence': result=b.get_evidence(args.id)
    elif args.command=='seed-fake':
        with b.store.connect() as db: state=b.store.state(db)
        result=b.ingest_fake_observation(fixture(state) if state['observation'] is None else
               __import__('fake').stamp_observation(state,state['observation']))
    elif args.command=='demo': result=demo(args.session)
    elif args.command=='schemas':
        __import__('schemas').export(); result={'status':'exported'}
    elif args.command=='worker':
        if not 0<args.seconds<=300: p.error('seconds must be in (0,300]')
        end=time.monotonic()+args.seconds; executor=FakeExecutor(); result=None
        while time.monotonic()<end:
            result=b.run_pending(executor)
            if args.once or b.store.stop_file.exists(): break
            time.sleep(.05)
        result=dict(last_operation=result,worker_finished=True,game_actions=0)
    output(result)


if __name__=='__main__':
    try: main()
    except Exception as exc:
        output(dict(error=type(exc).__name__,message=str(exc),device_dispatch=False)); sys.exit(1)
