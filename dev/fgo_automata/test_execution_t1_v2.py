"""Current-owner simulated pixels/fields. No device, model or real acceptance."""
from copy import deepcopy
import json
import shutil
from types import SimpleNamespace
from pathlib import Path
import unittest
from unittest.mock import patch
import test_device_session as devices
from test_execution_owned_runtime import LifecycleFake
from test_execution_plan import scope_for
from execution_plan import PlanBridge
from execution_owned_runtime import OwnedRuntime
from execution_native import SCENES,route_for,binding_for
from execution_pages import digest
from device_session import DeviceError

T1=Path(__file__).parent/'plans/alice-max-t1-test-1.0.json'
EVIDENCE_DIRECTORY=None


def preserve(case):
    names={'test_original_ten_actions_qab_three_critical_extra_stop':'qab',
           'test_baa_uses_two_distinct_a_instances':'baa',
           'test_initial_support_team_entry_no_fake_retreat_and_new_attempt':'entry',
           'test_one_normal_card_not_critical_enters_D_without_sl_input':'crit-fail'}
    if EVIDENCE_DIRECTORY and case._testMethodName in names and hasattr(case,'r'):
        dest=Path(EVIDENCE_DIRECTORY)/names[case._testMethodName];dest.mkdir(parents=True,exist_ok=False)
        (dest/'state.json').write_text(json.dumps(case.h.state(),ensure_ascii=False,indent=2),encoding='utf-8')
        shutil.copytree(case.h.b.store.directory,dest/'task')
        shutil.copytree(case.s.directory,dest/'injected-owner')


class T1V2Tests(unittest.TestCase):
    setUp=devices.DeviceTests.setUp
    now=devices.DeviceTests.now
    session=devices.DeviceTests.session
    tearDown=preserve

    def build(self):
        self.fake=LifecycleFake();self.fake.size=(320,180);self.s=self.session();self.s.connect()
        self.plan=json.loads(T1.read_text(encoding='utf-8'))
        bridge=PlanBridge(self.root/'bridge',clock=lambda:0)
        bridge.initialize_plan(self.plan,scope_for(self.plan))
        def state():
            with bridge.store.connect() as db:return bridge.store.state(db)
        self.h=SimpleNamespace(b=bridge,state=state,plan=self.plan)
        self.r=OwnedRuntime(self.h.b,self.s,scope_for(self.plan),mode='offline')
        self.sequence=0;self.colors='QABAA';self.bind()
        return self.r

    def bind(self):
        s=self.h.state();t=self.plan['turns'][0]
        self.event=dict(event_id='synthetic-t1-'+str(s['party_generation']),kind='t1',
            action_refs=[a['action_id'] for a in t['regular_actions']+t['sl_actions']]+[g['group_id'] for g in t['groups']],
            turn_id=t['turn_id'],layout_id='alice-t1-jp-16x9-v1',scene='battle_attack_marker',
            entities={m['party_member_id']:'synthetic-'+m['party_member_id'] for m in self.plan['party']},
            identity_generation=s['party_generation'],party_generation=s['party_generation'],
            card_generation=s['card_generation'],collector_generation=self.r.generation)
        self.r.bind_event(self.event)

    def frame(self,op=None,scene='battle_attack_marker',changes=None):
        self.sequence+=1;owned=self.r.capture('test-'+str(self.sequence));s=self.h.state()
        prior=s.get('native_v2_observation') or {}
        slots=deepcopy(prior.get('party_slots') or {m['party_member_id']:m['initial_slot'] for m in self.plan['party']})
        actions=self.plan['turns'][0]['regular_actions']+self.plan['turns'][0]['sl_actions']
        fid=owned['frame_id']
        fields=dict(scene=scene,battle_context=dict(wave=s['wave'],turn=s['turn']),party_slots=slots,
            selected_entities=[],
            front={k:v for k,v in slots.items() if v<=3},
            cards=[dict(slot=i+1,owner='member2',color=c,selectable=True,
                        entity_id='synthetic-card-'+str(s['card_generation'])+'-'+str(getattr(self,'card_epoch',0))+'-'+str(i+1)) for i,c in enumerate(self.colors)],
            card_evidence_frame=fid,np_evidence_frame=fid,np={k:100 for k in slots if slots[k]<=3},
            skill_available={a['action_id']:a['action_id'] not in s['used_actions'] for a in actions},
            cooldowns={k:5 for k in s['used_actions']},target_semantics={a['action_id']:True for a in actions},
            mystic_code={k:self.plan['mystic_code'][k] for k in ('id','level')},
            enemy=dict(count=1,binding_id='synthetic-boss'),input_profile=dict(skill_confirmation=False,special_option=False),
            field_evidence={k:fid for k in ('party_slots','skills','cards','np','battle_context','enemy','attack_result')})
        if changes:fields.update(deepcopy(changes))
        f=self.r.native_frame(owned,op['operation_id'] if op else None,fields)
        if op:
            steps=op.get('native_steps',[]);route=op.get('native_route') or route_for(op['action'],f['input_profile'])
            if len(steps)<len(route):
                role=route[len(steps)];f['scene']=SCENES[role]
                f['selected_entities']=[x['binding']['entity_id'] for x in steps if x['role'].startswith('card_')]
                if role=='swap_confirm':f['selected_members']=[op['action']['semantic'][k] for k in ('out_ref','in_ref')]
                control_op=deepcopy(op)
                if role=='card_1':control_op['attack_entities']={}
                f['controls']=[dict(role=role,binding=binding_for(control_op,role,f),frame_id=fid,
                    enabled=True,evidence_id='synthetic-control',rect=[10,20,30,40])]
            if steps:f['previous_step_effect']=dict(step_id=steps[-1]['step_id'],frame_id=fid,confirmed=True,evidence_id='synthetic-ack')
        return f

    def request(self,purpose='next',scene='battle_attack_marker'):
        f=self.frame(scene=scene)
        return self.r.request_native('intent-'+str(self.sequence),f,purpose)

    def dispatch(self,op):
        while op['status']!='returned':op=self.r.native_step(self.frame(op))
        return op

    def effect(self,op,critical=None,extra=True):
        a=op['action'];kind=a['kind'];f=self.frame(op,scene='battle_cards' if kind=='inspect_cards' else 'battle_attack_marker')
        if kind in ('skill','swap','sl_skill'):
            aid=a['source_action_id'];f['skill_available'][aid]=False;f['cooldowns'][aid]=5
            if kind=='swap':
                slots=f['party_slots'];x,y=a['semantic']['out_ref'],a['semantic']['in_ref'];slots[x],slots[y]=slots[y],slots[x]
                f['front']={k:v for k,v in slots.items() if v<=3}
            target=a['semantic'].get('target_ref')
            if target:f['target_effects']={aid:dict(member=target,frame_id=f['frame_id'],evidence_id='synthetic-effect')}
        if kind=='attack':
            f['attack_result']=dict(operation_id=op['operation_id'],group_id=a['group_id'],slots=a['slots'],
                card_entities=[x['binding']['entity_id'] for x in op['native_steps'] if x['role'].startswith('card_')],
                enemy_binding_id='synthetic-boss',actual_critical=critical or [True]*3,
                break_observed=True,attack_finished=True,extra_finished=extra)
        return f

    def gate(self):
        for purpose,scene in [('inspect_cards','battle_attack_marker'),('back_from_cards','battle_cards')]:
            op=self.dispatch(self.request(purpose,scene));self.r.check_effect(op['operation_id'],self.effect(op))

    def regular(self):
        for i in range(10):
            self.gate();op=self.dispatch(self.request());self.r.check_effect(op['operation_id'],self.effect(op))
            self.assertEqual(self.h.state()['cursor'],i+1)
            if op['action']['kind']=='swap':self.bind()

    def test_original_ten_actions_qab_three_critical_extra_stop(self):
        self.build();self.regular();self.gate();op=self.dispatch(self.request())
        self.assertEqual(op['action']['group_id'],self.plan['turns'][0]['groups'][0]['group_id'])
        f=self.effect(op);r=self.r.check_effect(op['operation_id'],f)
        self.assertEqual(r['phase'],'succeeded');self.assertEqual(self.h.state()['cursor'],10)
        self.assertEqual(self.h.state()['used_actions'],[a['action_id'] for a in self.plan['turns'][0]['regular_actions']])
        self.assertEqual(self.h.state()['native_v2_observation']['party_slots']['member6'],1)
        self.assertEqual(self.r.check_effect(op['operation_id'],f),r)
        self.bind()
        final=self.frame();slots=final['party_slots'];slots['member4'],slots['member6']=1,4
        final['front']={k:v for k,v in slots.items() if v<=3}
        self.assertTrue(self.r.observe_success_front(final)['matches'])
        self.assertEqual(self.h.state()['phase'],'succeeded')
        with self.assertRaisesRegex(ValueError,'not_actionable'):self.request()
        self.assertEqual(self.h.state()['retry']['attempt_count'],1)

    def test_baa_uses_two_distinct_a_instances(self):
        self.build();self.colors='BAABB';self.regular();self.gate();op=self.request()
        old_entities=deepcopy(op['attack_entities']);self.card_epoch=1;op=self.dispatch(op)
        self.assertNotEqual(op['attack_entities'],old_entities)
        self.assertEqual(op['action']['slots'],[1,2,3])
        self.assertEqual(op['action']['group_id'],self.plan['turns'][0]['groups'][1]['group_id'])
        bad=self.effect(op);bad['attack_result']['card_entities'][2]=bad['attack_result']['card_entities'][1]
        with self.assertRaisesRegex(ValueError,'card_binding'):self.r.check_effect(op['operation_id'],bad)
        self.assertIsNotNone(self.h.state()['pending_operation'])
        good=self.effect(op);result=self.r.check_effect(op['operation_id'],good)
        self.assertEqual(result['phase'],'succeeded')
        self.assertEqual(self.r.check_effect(op['operation_id'],good),result)
        self.assertEqual(self.h.state()['retry']['attempt_count'],1)

    def test_wrong_target_does_not_commit_then_correct_effect_once(self):
        self.build();self.gate();op=self.dispatch(self.request());bad=self.effect(op)
        aid=op['action']['source_action_id'];bad['target_effects'][aid]['member']='member3'
        with self.assertRaisesRegex(ValueError,'target_effect'):self.r.check_effect(op['operation_id'],bad)
        self.assertEqual(self.h.state()['cursor'],0)
        good=self.effect(op);r=self.r.check_effect(op['operation_id'],good)
        self.assertTrue(r['cursor_advanced']);self.assertEqual(self.r.check_effect(op['operation_id'],good),r)
        self.assertEqual(self.h.state()['cursor'],1)
        # The initial gate is a turn fact, not a reusable hand. A confirmed
        # skill clears the actual card snapshot but permits the next ordinary
        # skill using its own fresh page. It must never replay the first skill.
        self.assertIsNone(self.h.state()['native_v2_snapshot'])
        following=self.request()
        self.assertEqual(following['action']['source_action_id'],self.plan['turns'][0]['regular_actions'][1]['action_id'])
        self.assertNotEqual(following['action']['source_action_id'],aid)
        self.assertEqual(self.h.state()['used_actions'].count(aid),1)
        self.assertEqual(self.h.state()['cursor'],1)

    def test_missing_cards_before_skill_goes_original_reentry(self):
        self.build();self.colors='QQQQQ';self.gate();result=self.request()
        self.assertEqual(result['status'],'reentry_required');self.assertEqual(self.h.state()['used_actions'],[])

    def test_duplicate_intent_expiry_stop_and_timeout_no_retry(self):
        self.build();self.gate();f=self.frame();op=self.r.request_native('one',f)
        self.assertEqual(self.r.request_native('one',f),op)
        with self.assertRaisesRegex(ValueError,'conflict'):self.r.request_native('one',dict(f,scene='other'))
        frame=self.frame(op);self.ms+=1501
        with self.assertRaisesRegex(DeviceError,'expired'):self.r.native_step(frame)
        frame=self.frame(op)
        def timeout():raise TimeoutError('injected after native input')
        self.fake.on_tap=timeout
        result=self.r.native_step(frame);self.assertEqual(result['status'],'uncertain')
        n=sum('tap' in c for c in self.fake.calls)
        with self.assertRaises(DeviceError):self.r.native_step(frame)
        self.assertEqual(sum('tap' in c for c in self.fake.calls),n)
        self.r.stop()
        with self.assertRaises(DeviceError):self.r.capture('after-stop')

    def test_unaccepted_real_fields_and_caller_flags_rejected(self):
        self.build();self.r.mode='production'
        with self.assertRaises(DeviceError):self.r.native_frame(self.r.capture('fake-real'),None,{'accepted':True})
        with self.assertRaises(DeviceError):self.r.verified_native_frame(next(iter(self.r.frames.values())))

    def test_extra_unknown_never_success_and_critical_failure_waits_D(self):
        self.build();self.regular();self.gate();op=self.dispatch(self.request())
        r=self.r.check_effect(op['operation_id'],self.effect(op,extra=False))
        self.assertEqual(r['outcome'],'unknown');self.assertEqual(r['phase'],'paused')

    def test_one_normal_card_not_critical_enters_D_without_sl_input(self):
        self.build();self.regular();self.gate();op=self.dispatch(self.request())
        inputs=sum('tap' in c for c in self.fake.calls)
        r=self.r.check_effect(op['operation_id'],self.effect(op,critical=[True,False,True]))
        self.assertEqual(r['outcome'],'failed');self.assertEqual(r['phase'],'paused')
        self.assertEqual(self.h.state()['retry']['phase'],'restore')
        self.assertEqual(self.h.state()['retry']['restart_count'],0)
        self.assertEqual(sum('tap' in c for c in self.fake.calls),inputs)

    def test_stop_between_return_and_effect_does_not_commit(self):
        self.build();self.gate();op=self.dispatch(self.request());f=self.effect(op);self.r.stop()
        with self.assertRaises(DeviceError):self.r.check_effect(op['operation_id'],f)
        self.assertEqual(self.h.state()['cursor'],0)

    def test_verified_v2_mapping_does_not_invent_break_or_selected_entities(self):
        from execution_native_v2 import adapt_verified_projection
        op=dict(operation_id='op',status='returned',action=dict(group_id='g',slots=[1,2,3]),
            native_steps=[dict(role='card_'+str(i),status='returned',binding=dict(entity_id='e'+str(i))) for i in (1,2,3)])
        f=dict(frame_id='f',field_evidence=dict(mystic_code='f',attack_result='f',enemy='f'),
            mystic_code=dict(id=210,level=10,order_change_ready=True),
            enemy=dict(binding_id='boss',break_observed=True),attack_result=dict(operation_id='op',group_id='g',
                slots=[1,2,3],enemy_binding_id='boss',actual_critical=[True]*3))
        r=adapt_verified_projection(f,op)
        self.assertEqual(r['mystic_code'],dict(id=210,level=10))
        self.assertEqual(r['attack_result']['card_entities'],['e1','e2','e3']);self.assertTrue(r['attack_result']['break_observed'])
        f['enemy']['binding_id']='wrong-boss';f['attack_result']['operation_id']='other'
        r=adapt_verified_projection(f,op)
        self.assertNotIn('card_entities',r['attack_result']);self.assertIsNone(r['attack_result']['break_observed'])


if __name__=='__main__':unittest.main()
