"""Original runner/Store with explicit synthetic fields; no real device."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from step_preflight import check_step
from turn_plan import load_plan
import test_basic_demo01 as basic

APP=Path(basic.__file__).parent
PLAN=load_plan(basic.PLAN)
ACTIONS=PLAN['turns'][0]['regular_actions']
MASTER=next(a for a in ACTIONS if a.get('actor_ref')=='master')


def marker():
    slots={m['party_member_id']:m['initial_slot'] for m in PLAN['party']}
    return dict(scene='battle_attack_marker',party_slots=slots,front={k:v for k,v in slots.items() if v<=3},
        mystic_code={k:PLAN['mystic_code'][k] for k in ('id','level')})


class PreflightTests(unittest.TestCase):
    def test_plan_target_semantics_need_no_invisible_pixel_boolean(self):
        for action in ACTIONS:
            f=marker();f['skill_available']={action['action_id']:True}
            for unavailable_flag in (None,False):
                f['target_semantics']={action['action_id']:unavailable_flag}
                result=check_step(PLAN,action,f)
                self.assertEqual(result['blockers'],[],(action['action_id'],result))
                self.assertEqual(result['action'].get('target_ref'),action.get('target_ref'))
                if action.get('target_ref'):
                    self.assertEqual(result['action']['observed_target_slot'],f['party_slots'][action['target_ref']])

    def test_servant_still_requires_actual_ready_and_identity(self):
        a=ACTIONS[0];f=marker()
        self.assertIn('skill_availability_unknown_or_unavailable',check_step(PLAN,a,f)['blockers'])
        f['skill_available']={a['action_id']:False}
        self.assertIn('skill_availability_unknown_or_unavailable',check_step(PLAN,a,f)['blockers'])
        f['skill_available'][a['action_id']]=True;f['party_slots']={}
        self.assertIn('party_identity_unknown',check_step(PLAN,a,f)['blockers'])

    def test_master_menu_opens_without_invisible_ready_but_needs_identity_and_MC(self):
        f=marker();result=check_step(PLAN,MASTER,f)
        self.assertEqual(result['blockers'],[])
        self.assertNotIn('skill_available',f)
        f['mystic_code']['id']=999
        self.assertIn('master_skill_or_equipment_unverified',check_step(PLAN,MASTER,f)['blockers'])
        f=marker();f.pop('party_slots')
        self.assertIn('party_identity_unknown',check_step(PLAN,MASTER,f)['blockers'])

    def test_master_actual_skill_requires_current_menu_ready_and_MC_not_hidden_party(self):
        a=check_step(PLAN,MASTER,marker())['action']
        f=dict(scene='master_menu',mystic_code=marker()['mystic_code'],skill_available={a['action_id']:True})
        self.assertEqual(check_step(PLAN,a,f,master_skill=True),dict(blockers=[],action=a))
        for bad in (None,False):
            f['skill_available'][a['action_id']]=bad
            self.assertIn('skill_availability_unknown_or_unavailable',check_step(PLAN,a,f,master_skill=True)['blockers'])
        f['skill_available'][a['action_id']]=True;f['scene']='battle_attack_marker'
        self.assertIn('skill_scene_unknown',check_step(PLAN,a,f,master_skill=True)['blockers'])
        f['scene']='master_menu';f['mystic_code']['level']=9
        self.assertIn('master_skill_or_equipment_unverified',check_step(PLAN,a,f,master_skill=True)['blockers'])
        self.assertEqual(check_step(PLAN,ACTIONS[0],f,master_skill=True)['blockers'],['master_skill_stage_mismatch'])


class RuntimeTests(unittest.TestCase):
    now=basic.BasicTests.now
    session=basic.BasicTests.session
    build=basic.BasicTests.build
    bind=basic.BasicTests.bind
    request=basic.BasicTests.request
    dispatch=basic.BasicTests.dispatch
    gate=basic.BasicTests.gate
    effect=basic.BasicTests.effect

    def setUp(self):
        folder=APP/'evidence/battleprepare01/tmp';folder.mkdir(parents=True,exist_ok=True)
        setting=patch.object(tempfile,'tempdir',str(folder.resolve()));setting.start();self.addCleanup(setting.stop)
        basic.BasicTests.setUp(self)

    def frame(self,*args,**kwargs):
        f=basic.BasicTests.frame(self,*args,**kwargs)
        f.pop('target_semantics',None)
        return f

    def test_original_operation_menu_then_observed_ready_only_one_skill_click(self):
        self.build();self.gate()
        for i in range(6):
            op=self.dispatch(self.request());self.r.check_effect(op['operation_id'],self.effect(op))
        self.assertEqual(self.h.state()['cursor'],6)
        f=self.frame();f.pop('skill_available');f.pop('cooldowns');f['field_evidence'].pop('skills')
        op=self.r.request_native('synthetic-master-menu-intent',f)
        fid=op['operation_id'];self.assertEqual(op['action']['source_action_id'],MASTER['action_id'])
        f=self.frame(op);f.pop('skill_available');f.pop('cooldowns');f['field_evidence'].pop('skills')
        n=self.h.state()['native_v2_dispatches']
        for mutate in ('missing-control','wrong-MC'):
            bad=deepcopy(f)
            if mutate=='missing-control':bad['controls']=[]
            else:bad['mystic_code']['id']=999
            with self.assertRaises(ValueError):self.r.native_step(bad)
            self.assertEqual(self.h.state()['native_v2_dispatches'],n)
        op=self.r.native_step(f)
        self.assertEqual([s['role'] for s in op['native_steps']],['master_menu'])
        self.assertEqual(op['status'],'dispatched');self.assertEqual(self.h.state()['cursor'],6)
        f=self.frame(op)
        for key in ('party_slots','front','battle_context'):f.pop(key,None);f['field_evidence'].pop(key,None)
        for mutate in ('not-ready','unknown-ready','wrong-MC','stale-skills','wrong-control','missing-ack'):
            bad=deepcopy(f)
            if mutate=='not-ready':bad['skill_available'][MASTER['action_id']]=False
            elif mutate=='unknown-ready':bad['skill_available'].pop(MASTER['action_id'])
            elif mutate=='wrong-MC':bad['mystic_code']['level']=9
            elif mutate=='stale-skills':bad['field_evidence']['skills']='another-frame'
            elif mutate=='wrong-control':bad['controls'][0]['binding']['skill']=2
            else:bad.pop('previous_step_effect')
            with self.assertRaises(ValueError):self.r.native_step(bad)
            self.assertEqual(self.h.state()['native_v2_dispatches'],n+1)
            self.assertEqual(len(self.h.b.get_operation(fid)['native_steps']),1)
        op=self.r.native_step(f)
        self.assertEqual(op['operation_id'],fid)
        self.assertEqual([s['role'] for s in op['native_steps']],['master_menu','skill'])
        self.assertEqual(self.h.state()['native_v2_dispatches'],n+2)
        self.assertEqual(self.h.state()['cursor'],6)
        self.assertEqual(self.r.check_effect(fid,self.effect(op))['cursor'],7)


if __name__=='__main__':unittest.main()
