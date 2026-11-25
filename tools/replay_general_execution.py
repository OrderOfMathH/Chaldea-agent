"""Save explicit offline general-plan/native-step traces. No device entry."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'dev/fgo_automata'))
from test_execution_plan import GeneralHarness,sample_plan
from execution_plan import plan_preflight
from test_execution_plan import scope_for


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    out=p.parse_args().output;out.mkdir(parents=True,exist_ok=False)
    h=GeneralHarness(out/'two-turn-session');trajectory=[]
    for i in range(2):
        for kind in ('skill','attack'):
            op=h.dispatch();effect=h.effect(op);h.runner.confirm_effect(op['operation_id'],effect)
            trajectory.append(dict(operation=op,effect=effect,state=h.b.get_state()))
            if kind=='skill':h.card_snapshot()
        if i==0:h.next_turn()
    (out/'plan.json').write_text(json.dumps(h.plan,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'trajectory.json').write_text(json.dumps(trajectory,ensure_ascii=False,indent=2),encoding='utf-8')
    different=sample_plan(3,4)
    second=GeneralHarness(out/'four-party-session',different)
    for i in range(3):
        second.step();second.card_snapshot();second.step()
        if i<2:second.next_turn()
    special=deepcopy(h.plan);special['turns'][0]['regular_actions'][0]['editor_special_option']='unmapped'
    result=dict(evidence_kind='SYNTHETIC_NO_DEVICE',game_actions=0,
        two_turn=dict(phase=h.state()['phase'],cursor=h.state()['cursor'],touches=len(h.raw.calls)),
        three_turn=dict(phase=second.state()['phase'],cursor=second.state()['cursor'],touches=len(second.raw.calls)),
        unsupported=plan_preflight(special,scope_for(special)),
        production_dispatch=False,real_observations=0)
    assert result['two_turn']['phase']==result['three_turn']['phase']=='succeeded'
    (out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='unsupported'}))


if __name__=='__main__':main()
