"""Reproduce 01 native-leaf contracts with explicit SYNTHETIC handles only.

No execute/live option. Imports test fixture producers, never BBC/MuMu runtimes.
Persists original 06 SQLite journal, input/effect trace and final summary.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from test_execution_native import Harness, enriched
from test_execution_recovery import Lifecycle, checkpoint
from execution_recovery import RecoveryStepRunner
from fake import FakeExecutor


def save(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def native_step(h, trace, outcome='passed'):
    op=h.intent();trace.append(dict(event='decision_intent',operation=deepcopy(op)))
    while op['status']!='returned':
        f=h.frame(op);trace.append(dict(event='synthetic_native_frame',frame=deepcopy(f)))
        op=h.runner.advance(f);trace.append(dict(event='native_result',operation=deepcopy(op)))
        if op['status']=='uncertain':return op
    effect=h.effect(op,outcome);trace.append(dict(event='synthetic_effect',effect=effect))
    result=h.runner.confirm_effect(op['operation_id'],effect)
    if op['action']['kind'] in ('skill','sl_skill','swap'):
        h.reobserve_cards()
        trace.append(dict(event='synthetic_separate_card_page',snapshot=h.state()['card_snapshot']))
    return result


def restore_step(h, trace):
    before=checkpoint(h);op=h.intent();life=Lifecycle(h)
    runner=RecoveryStepRunner(h.b,life,lambda:True,lambda:h.clock()*1000)
    returned=runner.launch_pending(before)
    trace.append(dict(event='synthetic_launch_return_only',operation=returned,checkpoint=before))
    h.clock.tick();_,effect=FakeExecutor().dispatch(op,h.state(),h.clock)
    obs=enriched(effect['observation']);effect['observation']=obs;after=deepcopy(before)
    after.update({k:obs[k] for k in ('frame_id','party_generation','card_generation','hp','np','cooldowns','party_slots')})
    after['captured_ms']=h.clock()*1000
    trace.append(dict(event='synthetic_restore_observation',checkpoint=after,effect=effect))
    result=runner.confirm_recovered(op['operation_id'],after,effect)
    h.reobserve_cards()
    trace.append(dict(event='synthetic_recovery_card_page',snapshot=h.state()['card_snapshot']))
    return result


def replay(output):
    output.mkdir(parents=True,exist_ok=False)
    summaries=[]
    for case in ('success','lost_native_reply','stop_before_target','groups_sl_exhausted'):
        directory=output/case;h=Harness(directory);trace=[]
        if case=='success':
            for _ in range(11):native_step(h,trace)
            assert h.state()['phase']=='succeeded' and h.state()['cursor']==10
        elif case=='lost_native_reply':
            h.raw.fault=True;native_step(h,trace)
            assert h.state()['phase']=='uncertain' and len(h.raw.calls)==1
        elif case=='stop_before_target':
            op=h.intent();f=h.frame(op);h.runner.advance(f);trace.append(dict(event='input',frame=f))
            h.b.stop_session();assert h.b.get_state()['phase']=='stopped' and len(h.raw.calls)==1
        else:
            for _ in range(10):native_step(h,trace)
            for _ in range(30):
                view=h.runner.preview_next_step()
                if not view['allowed_actions']:break
                kind=view['allowed_actions'][0]['action']['kind']
                if kind=='restore':restore_step(h,trace)
                else:native_step(h,trace,'failed')
            s=h.state()
            assert s['phase']=='reentry_required' and s['retry']['attempt_count']==6
            assert s['retry']['sl_count']==2 and s['retry']['restart_count']==5 and s['cursor']==10
        state=h.b.get_state();assert state['game_actions']==0
        save(directory/'trace.json',trace);save(directory/'state.json',state)
        events=[];cursor=0
        while True:
            page=h.b.get_events(cursor,100);events+=page['events']
            if len(page['events'])<100:break
            cursor=page['next_cursor']
        save(directory/'events.json',events)
        summaries.append(dict(case=case,phase=state['phase'],cursor=state['cursor'],
            retry=state['retry'],synthetic_touch_calls=len(h.raw.calls),game_actions=0))
    report=dict(evidence_kind='SYNTHETIC_NO_DEVICE',source='explicit offline fixtures, not recognition output',
        timing='synthetic clock only; no game latency claim',cases=summaries,game_actions=0)
    save(output/'summary.json',report)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();print(json.dumps(replay(args.output),ensure_ascii=False))
