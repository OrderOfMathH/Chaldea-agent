"""Explicit synthetic fixture producer and executor. NEVER imports BBC/MuMu.

Synthetic slot changes exercise the contract; they are not visual recognition.
"""
from copy import deepcopy
import time
from core import uid


def stamp_observation(s, obs, clock=time.time, generation_increment=0):
    obs=deepcopy(obs)
    obs.update({k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn')})
    stamp=clock()
    # Real clock can have coarse granularity; wait for a genuinely later instant.
    if clock is time.time:
        while stamp <= (s.get('captured_at') or 0):
            time.sleep(.001); stamp=clock()
    obs.update(schema_version='automata-bridge-observation-1',frame_id='SYNTHETIC-'+uid(),captured_at=stamp,
               evidence_kind='synthetic_test_double',
               party_generation=s['party_generation']+generation_increment,
               card_generation=s['card_generation']+generation_increment)
    obs['front']={k:v for k,v in obs['party_slots'].items() if v<=3}
    obs['field_evidence']={k:obs['frame_id'] for k in ('party_slots','cards','skills','enemy','hp_np')}
    return obs


def fixture(s, clock=time.time):
    p=s['handoff']['plan']; t=p['turns'][0]
    actions=t['regular_actions']+t['sl_actions']
    slots={m['party_member_id']:m['initial_slot'] for m in p['party']}
    obs=dict(party_slots=slots,scene='battle_attack_marker',
             cards=[dict(slot=i+1,owner='member2',color=c,selectable=True) for i,c in enumerate('QAABA')],
             skill_available={a['action_id']:True for a in actions},
             target_semantics={a['action_id']:True for a in actions},cooldowns={},
             mystic_code=dict(id=210,level=10), hp={k:10000 for k in slots},np={k:0 for k in slots},
             enemy=dict(count=1,binding_id='SYNTHETIC-unique-boss',hp=100000))
    return stamp_observation(s,obs,clock)


def make_decision(preview, choice='execute'):
    a=preview['allowed_actions'][0]
    return dict(schema_version='automata-bridge-decision-1',choice=choice,context=preview['context'],
                action_id=a['action_id'],idempotency_key=a['idempotency_key'])


class FakeExecutor:
    def __init__(self, outcome='passed', fault=None, delay=0):
        self.outcome=outcome; self.fault=fault; self.delay=delay; self.calls=[]; self.last_effect=None

    def dispatch(self,op,s,clock=time.time):
        self.calls.append(deepcopy(op))
        if self.delay: time.sleep(self.delay)
        a=op['action']; kind=a['kind']; obs=deepcopy(s['observation'])
        if kind in ('skill','sl_skill','swap'):
            aid=a['source_action_id']; obs['skill_available'][aid]=False; obs['cooldowns'][aid]=5
            if kind=='swap':
                out,inc=a['semantic']['out_ref'],a['semantic']['in_ref']
                obs['party_slots'][out],obs['party_slots'][inc]=obs['party_slots'][inc],obs['party_slots'][out]
        elif kind=='restore':
            obs.update(deepcopy(s['restore_checkpoint']))
        obs=stamp_observation(s,obs,clock,1 if kind in ('swap','restore') else 0)
        effect=dict(operation_id=op['operation_id'],action_id=op['action_id'],confirmed=True,observation=obs)
        if kind=='attack':
            effect['result']=dict(group_id=a['group_id'],slots=a['slots'],
                enemy_binding_id=obs['enemy']['binding_id'],attack_finished=True,
                actual_critical=[True, None if self.outcome=='unknown' else self.outcome=='passed', True],
                break_observed=None if self.outcome=='unknown' else self.outcome=='passed',damage=[0,0,0])
        self.last_effect=deepcopy(effect)
        reply=dict(operation_id=op['operation_id'],action_id=op['action_id'],
                   scheduled=True,effect_confirmed=False,source='synthetic_test_double')
        if self.fault=='lost_reply': raise TimeoutError('synthetic_reply_lost_after_dispatch')
        if self.fault=='wrong_reply': reply['operation_id']='wrong'
        if self.fault=='no_effect': effect['confirmed']=False
        if self.fault=='wrong_swap' and kind=='swap':
            effect['observation']['party_slots']=deepcopy(s['observation']['party_slots'])
            effect['observation']['front']=deepcopy(s['observation']['front'])
        if self.fault=='bad_restore' and kind=='restore': effect['observation']['hp']['member2']-=1
        return reply,effect
