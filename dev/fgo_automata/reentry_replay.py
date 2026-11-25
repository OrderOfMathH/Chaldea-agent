"""Repeatable synthetic no-device retreat/reentry acceptance examples.

Fixtures come from local tests, not game observations or user-approved plans.
There is deliberately no --execute switch or device transport import.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from quest_reentry import ReentrySession
from test_quest_reentry import fixture_plan,row,FakeAdapter


def scenario(root,name,strict=True,mode='complete'):
    plan=fixture_plan(strict)
    context=dict(run_id='SYNTHETIC-'+name,quest_attempt_id='SYNTHETIC-OLD',identity_generation=0)
    session=ReentrySession.create(plan,context,root/name,1000);adapter=FakeAdapter();trace=[]
    party=[dict(party_member_id=m['party_member_id'],slot=m['initial_slot'],svt_id=m['data_ref']['svt_id']) for m in plan['party']]
    scenes=['battle_cards','battle_command','battle_menu','retreat_confirmation','quest_list',
            'support_list','team_confirmation','battle_command']
    for index,scene in enumerate(scenes):
        stamp=1100+index*100
        frame=dict(session.state['context'],source='manual_annotation',frame_id='SYNTHETIC-f%d'%index,
            captured_ms=stamp,plan_sha256=session.state['contract']['plan_sha256'],
            quest_identity=plan['quest_reentry']['quest_identity'],region='JP',scene=scene,
            wave=1,turn=1,dialog_kind='active_quest_retreat',list_generation='SYNTHETIC-list',
            support_rows=[row('low-skill',skill2=1),row('good')],selected_support=row('good'),party=party,
            cards=[dict(slot=i+1,owner='member1',color=c) for i,c in enumerate('QAAAA')])
        if mode=='no_match':frame['support_rows']=[row('non-mlb',mlb=False)]
        if mode=='unknown_card':frame['cards'][0]['owner']=None
        result=session.observe(frame,stamp)
        trace.append(dict(frame=deepcopy(frame),result=result))
        if result['phase']=='paused':break
        if result['action']:
            session.dispatch_once(result['action']['action_id'],adapter,stamp+1)
    final=dict(scenario=name,kind='SYNTHETIC_NO_DEVICE',phase=session.state['phase'],
        reentry_count=session.state['reentry_count'],retreat_count=session.state['retreat_count'],
        game_dispatch_count=session.state['game_dispatch_count'],
        selected_row=next((a['target']['row_id'] for a in adapter.calls if a['kind']=='select_support'),None),
        support_before=plan['support_conditions'],
        support_after=session.state['contract']['support_snapshot']['conditions'],
        policy_unchanged=plan['support_conditions']==session.state['contract']['support_snapshot']['conditions'],
        ordered_actions=[a['kind'] for a in adapter.calls],trace=trace)
    (root/name/'replay.json').write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding='utf-8')
    return {key:value for key,value in final.items() if key not in ('trace','support_before','support_after')}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    results=[scenario(args.output,'any',False),scenario(args.output,'strict'),
             scenario(args.output,'no-match',mode='no_match'),scenario(args.output,'unknown-card',mode='unknown_card')]
    (args.output/'summary.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(results,ensure_ascii=False))


if __name__=='__main__':main()
