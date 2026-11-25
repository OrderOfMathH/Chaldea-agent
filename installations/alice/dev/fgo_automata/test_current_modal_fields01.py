"""Focused source/operation joins on explicit synthetic fields, no device access."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from contract_v2 import ENVELOPE_V2
from current_t1_fields03 import CurrentT1Fields03,put
from current_t1_native03 import calibrated_projection
from current_t1_events01 import _pixel
from t1_event_evidence03 import skill_effect
import test_t1_gap03 as fixtures

PLAN=json.loads((Path(__file__).parent/'plans/bbc-basic-np-np-q-20261105.draft.json').read_text(encoding='utf8'))
PARTY={'member1':1,'member2':2,'member3':3}
IDS=[404300,403800,405900]


def evidence(frame):
    return dict(frame_id=frame['frame_id'],frame_sha256=frame['frame_sha256'],evidence_id='synthetic-current-source')


def controls_fact(frame,role,binding):
    control=dict(role=role,binding=binding,frame_id=frame['frame_id'],enabled=True,
        evidence_id='synthetic-observed-button',rect=[100,100,200,200])
    frame.setdefault('semantic_facts',{})['controls']=dict(basis='current_observed_controls',value=[control],evidence=[evidence(frame)])
    return control


class JoinTests(unittest.TestCase):
    def fixture(self,scene,extra=None):
        values=dict(scene=scene,**(extra or {}));pixel=fixtures.frame('current',300,values)
        for value in pixel['evidence'].values():value.update(evidence_id='synthetic-pixel',roi_original_xyxy=[100,100,200,200])
        fields={name:dict(status='unknown',value=None,evidence=[],verified_by=None)
            for name in ENVELOPE_V2['properties']['fields']['properties']}
        packet=dict(frame=dict(frame_id=pixel['frame_id'],sha256=pixel['frame_sha256']),context=pixel['context'],
            stage='skill',fields=fields,reasons={},resources_sha256='8'*64,
            diagnostics=dict(calibrated_pixel=pixel,battle=dict(frame_id=pixel['frame_id'],frame_sha256=pixel['frame_sha256'],
                scene=scene,skill_page={'skills':[]},front_appearances=[])))
        put(packet,'scene',scene,'explicit_synthetic_page')
        state=dict(pixel['context'],party_generation=pixel['context']['identity_generation'],handoff={'plan':PLAN},pending_operation='op')
        state.pop('identity_generation')
        runtime=SimpleNamespace(_check=lambda:state,bridge=SimpleNamespace(get_operation=lambda opid:None),entry_session=None)
        reader=object.__new__(CurrentT1Fields03);reader.meta={}
        return reader,runtime,state,packet

    def join(self,fixture):
        reader,runtime,state,packet=fixture
        return reader.join_original_continuity(runtime,{},packet)

    def names(self,packet):
        packet['diagnostics']['battle']['front_appearances']=[dict(front_slot=i,appearance_atlas_id=atlas,
            roi_original_xyxy=[i*100,1300,i*100+80,1340]) for i,atlas in enumerate(IDS,1)]

    def operation(self,runtime,state,index=0):
        action=deepcopy(PLAN['turns'][0]['regular_actions'][index]);slot=PARTY.get(action['actor_ref'])
        action['observed_front_slot']=slot
        operation=dict(operation_id='op',status='dispatched',context={k:state[k] for k in
            ('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation')},
            action=dict(kind='skill',source_action_id=action['action_id'],semantic=action),
            pre_observation=dict(party_slots=deepcopy(PARTY)),native_steps=[dict(role='skill',status='returned',frame_id='before',
                binding=dict(actor=action['actor_ref'],skill=action['skill'],slot=slot))])
        runtime.bridge.get_operation=lambda opid:deepcopy(operation) if opid=='op' else None
        return operation

    def test_same_frame_names_supply_three_party_and_skill_identity(self):
        f=self.fixture('battle_attack_marker',{'skill.1.1.ready':True,'skill.1.1.enabled':True,'skill.1.1.control':True})
        self.names(f[3]);packet=self.join(f)
        self.assertEqual(packet['fields']['party_slots']['value'],PARTY)
        self.assertEqual(packet['fields']['controls']['value'][0]['binding'],dict(actor='member1',skill=1,slot=1))
        self.assertTrue(packet['fields']['skills']['value']['basic-skill-01']['available'])
        self.assertEqual(packet['diagnostics']['calibrated_pixel']['evidence']['ally.1.atlas_id']['method'],'same_frame_BattleMarker_name')

    def test_name_pixel_conflict_missing_and_wrong_frame_never_use_plan_slots(self):
        for mode in ('conflict','missing','wrong_frame'):
            with self.subTest(mode=mode):
                f=self.fixture('battle_attack_marker',{'ally.1.atlas_id':403800} if mode=='conflict' else {})
                self.names(f[3]);report=f[3]['diagnostics']['battle']
                if mode=='missing':report['front_appearances'][2]['appearance_atlas_id']=None
                if mode=='wrong_frame':report['frame_id']='other'
                packet=self.join(f)
                self.assertIsNone(packet['fields']['party_slots']['value'])
                self.assertIn('original_continuity_rejected',packet['reasons']['party_slots'])

    def test_target_three_current_faces_supply_targets_not_hidden_HUD(self):
        extra={'target.window':True,'target.complete':True}
        for slot,atlas in enumerate(IDS,1):extra.update({f'target.{slot}.atlas_id':atlas,f'target.{slot}.enabled':True,f'target.{slot}.control':True})
        packet=self.join(self.fixture('target_selection',extra))
        self.assertEqual(packet['fields']['party_slots']['value'],PARTY)
        self.assertEqual(len(packet['fields']['controls']['value']),3)
        self.assertIsNone(packet['fields']['battle_context']['value'])
        event=_pixel(packet,None)
        self.assertEqual(event['semantic_facts']['controls']['basis'],'current_observed_controls')
        self.assertNotIn('controls',packet['diagnostics']['calibrated_pixel']['values'])

    def test_confirmation_uses_returned_operation_slot_without_current_party(self):
        extra={'skill.confirmation':True,'skill.confirmation.enabled':True,'skill.confirmation.actor_atlas_id':404300,
            'skill.confirmation.skill':1,'skill.confirmation.control':True}
        f=self.fixture('skill_confirmation',extra);op=self.operation(f[1],f[2]);op['action']['semantic'].pop('observed_front_slot')
        packet=self.join(f)
        self.assertIsNone(packet['fields']['party_slots']['value']);self.assertIsNone(packet['fields']['battle_context']['value'])
        self.assertEqual(packet['fields']['controls']['value'][0]['binding'],dict(actor='member1',skill=1,slot=1))
        self.assertNotIn('ally.1.atlas_id',packet['diagnostics']['calibrated_pixel']['values'])

    def test_wrong_modal_actor_skill_context_or_original_binding_rejected(self):
        base={'skill.confirmation':True,'skill.confirmation.enabled':True,'skill.confirmation.actor_atlas_id':404300,
            'skill.confirmation.skill':1,'skill.confirmation.control':True}
        for mode in ('actor','skill','context','binding'):
            with self.subTest(mode=mode):
                extra=deepcopy(base)
                if mode=='actor':extra['skill.confirmation.actor_atlas_id']=403800
                if mode=='skill':extra['skill.confirmation.skill']=2
                f=self.fixture('skill_confirmation',extra);op=self.operation(f[1],f[2])
                if mode=='context':op['context']['quest_attempt_id']='other'
                if mode=='binding':op['native_steps'][0]['binding']['slot']=2
                self.assertIsNone(self.join(f)['fields']['controls']['value'])

    def test_option_label_actor_and_original_action_match_without_hidden_party(self):
        base={'special_option.actor_atlas_id':405900,'special_option.skill':3,'special_option.no_instant_death.label':'不付与即死',
            'special_option.no_instant_death.enabled':True,'special_option.no_instant_death.control':True}
        f=self.fixture('special_option_selection',base);self.operation(f[1],f[2],5)
        packet=self.join(f)
        self.assertEqual(packet['fields']['controls']['value'][0]['binding'],dict(actor='member3',skill=3,option='不付与即死'))
        self.assertIsNone(packet['fields']['party_slots']['value'])
        for key,bad in [('special_option.actor_atlas_id',404300),('special_option.no_instant_death.label','wrong')]:
            f=self.fixture('special_option_selection',dict(base,**{key:bad}));self.operation(f[1],f[2],5)
            self.assertIsNone(self.join(f)['fields']['controls']['value'])

    def test_entry_MC_is_semantic_fact_not_new_pixels_and_attempt_must_match(self):
        extra={'master.skill.1.ready':True,'master.skill.1.enabled':True,'master.skill.1.control':True}
        f=self.fixture('master_menu',extra);state=f[2]
        f[1].entry_session=SimpleNamespace(state=dict(observed_mystic_code={'id':210,'level':10},
            context=dict(run_id=state['session_id'],quest_attempt_id=state['quest_attempt_id'],identity_generation=2)))
        packet=self.join(f)
        self.assertEqual(packet['fields']['mystic_code']['value']['id'],210)
        self.assertTrue(packet['fields']['skills']['value']['basic-skill-07']['available'])
        self.assertEqual(packet['fields']['controls']['value'][0]['role'],'skill')
        self.assertNotIn('master.id',packet['diagnostics']['calibrated_pixel']['values'])
        event=_pixel(packet,None)
        self.assertNotIn('master.id',event['values'])
        self.assertEqual(event['semantic_facts']['mystic_code']['basis'],'current_original_entry')
        f=self.fixture('master_menu',extra);f[1].entry_session=SimpleNamespace(state=dict(observed_mystic_code={'id':210,'level':10},
            context=dict(run_id=f[2]['session_id'],quest_attempt_id='other')))
        self.assertIsNone(self.join(f)['fields']['mystic_code']['value'])

    def test_known_confirmation_does_not_require_special_global_setting(self):
        pixel=fixtures.frame('input',100,{'input.skill_confirmation':True})
        result,_=calibrated_projection(pixel,{},PLAN['party'],[])
        self.assertEqual(result['input_profile'],dict(skill_confirmation=True,special_option=None))
        pixel['values'].clear();self.assertNotIn('input_profile',calibrated_projection(pixel,{},PLAN['party'],[])[0])


class SelectionEffectTests(unittest.TestCase):
    def test_master_CD_uses_explicit_original_entry_fact_without_optical_name(self):
        b,w,a,old,action=fixtures.EventTests().skill_fixture(False)
        action.update(actor_ref='master',skill=1)
        operation=fixtures.op(b,['master_menu','skill'],[140,240],['before','menu'],
            dict(source_action_id=action['action_id'],semantic=action))
        a['values']['master.skill.1.cooldown']=6;a['evidence']['master.skill.1.cooldown']=evidence(a)
        for f in (b,a):
            value=dict(id=210,level=10)
            f['semantic_facts']=dict(mystic_code=dict(basis='current_original_entry',value=value,evidence=[evidence(f)],
                source=dict(basis='current_original_entry',value=deepcopy(value),current_pixels=False,
                    entry_context=dict(run_id=f['context']['session_id'],quest_attempt_id=f['context']['quest_attempt_id']))))
        self.assertEqual(skill_effect(b,None,a,operation,action)['reasons'],[])
        self.assertNotIn('master.id',b['values']);self.assertNotIn('master.id',a['values'])
        a['semantic_facts']['mystic_code']['source']['entry_context']['quest_attempt_id']='other'
        self.assertFalse(skill_effect(b,None,a,operation,action)['fields'])

    def target(self):
        before,window,after,op,action=fixtures.EventTests().skill_fixture()
        window['values'].pop('selected_member');after['values'].pop('effect.target_member')
        window['values']['target.complete']=True;window['evidence']['target.complete']=evidence(window)
        binding=dict(member='member2',slot=2);op['native_steps'][-1]['binding']=binding
        controls_fact(window,'target',deepcopy(binding))
        return before,window,after,op,action

    def test_target_command_and_CD_no_invisible_selection_or_buff_required(self):
        b,w,a,o,action=self.target();result=skill_effect(b,w,a,o,action)
        self.assertEqual(result['reasons'],[]);self.assertFalse(result['buff_mechanism_verified'])
        self.assertEqual(result['fields']['target_effects'][action['action_id']]['member'],'member2')

    def test_wrong_actual_target_receipt_frame_or_CD_still_rejected(self):
        for mode in ('control','binding','receipt','frame','CD','visible_contradiction'):
            with self.subTest(mode=mode):
                b,w,a,o,action=self.target()
                if mode=='control':w['semantic_facts']['controls']['value'][0]['binding']['member']='member3'
                if mode=='binding':o['native_steps'][-1]['binding']['member']='member3'
                if mode=='receipt':o['native_steps'][-1]['receipt']['actual_device_dispatch']=False
                if mode=='frame':o['native_steps'][-1]['frame_id']='other'
                if mode=='CD':a['values']['skill.1.3.cooldown']=None
                if mode=='visible_contradiction':
                    w['values']['selected_member']='member1';w['evidence']['selected_member']=evidence(w)
                self.assertFalse(skill_effect(b,w,a,o,action)['fields'])

    def test_special_option_command_matches_pixels_binding_and_CD(self):
        b,w,a,o,action=self.target();action.update(actor_ref='member3',skill=3,target_ref=None,editor_special_option='不付与即死')
        o['action']['semantic']=deepcopy(action);o['native_route']=['skill','special_option'];o['native_steps'][-1]['role']='special_option'
        binding=dict(actor='member3',skill=3,option='不付与即死');o['native_steps'][-1]['binding']=binding
        for key,value in {'scene':'special_option_selection','special_option.actor_atlas_id':405900,'special_option.skill':3,
                'special_option.no_instant_death.label':'不付与即死','special_option.no_instant_death.enabled':True}.items():
            w['values'][key]=value;w['evidence'][key]=evidence(w)
        a['values']['skill.3.3.cooldown']=6;a['evidence']['skill.3.3.cooldown']=evidence(a)
        controls_fact(w,'special_option',deepcopy(binding))
        self.assertEqual(skill_effect(b,w,a,o,action)['reasons'],[])
        w['values']['special_option.no_instant_death.label']='wrong'
        self.assertFalse(skill_effect(b,w,a,o,action)['fields'])


if __name__=='__main__':unittest.main()
