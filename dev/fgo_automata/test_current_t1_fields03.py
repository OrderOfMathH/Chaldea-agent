"""Isolated contract doubles; never constructs an owner, Store or controller."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json,threading,unittest
from unittest.mock import patch
from PIL import Image
import current_t1_adapter03 as adapter
from current_t1_fields03 import CurrentT1Fields03,observed_members,observed_front_members,skill_action_fields,put,sha,action_coverage
from contract_v2 import ENVELOPE_V2
from observation_contract import validate_shape,inspect_envelope,ACCEPTED_VISUAL_SOURCES
from monitor_reader import read_monitor
from entity_binding import bind_entities

OUT=None
ROOT=Path(__file__).resolve().parents[2]
PLAN=json.loads((ROOT/'dev/fgo_automata/plans/alice-max-t1-test-1.0.json').read_text(encoding='utf8'))

def fixture(folder):
    folder.mkdir();image=folder/'synthetic.png';Image.new('RGB',(2560,1440)).save(image)
    monitor=folder/'monitor';monitor.mkdir()
    clock=dict(host_id='1'*64,boot_id='2'*64,domain_id='3'*64,source='windows.GetTickCount64',unit='ms',now_ms=1100)
    binding=dict(session_id='fixture-session',plan_sha256='4'*64,quest_attempt_id='fixture-attempt',
        wave=1,turn=1,phase='ready',state_version=9,identity_generation=2,card_generation=3)
    identity=dict(collector_id='fixture-collector',capture_session_id='fixture-capture',generation=1,device_session_id='fixture-device')
    event=dict(layout_id='alice-t1-jp-16x9-v1',identity_generation=2,party_generation=2,card_generation=3)
    frame=dict(frame_id='fixture-frame',sha256=sha(image),resolution=[2560,1440],original_path=str(image),
        source='synthetic_test_double',capture_started=dict(clock,now_ms=1000),consumer_readable=dict(clock,now_ms=1050),
        device_session_id=identity['device_session_id'],collector_generation=1,runtime_event=event,
        task_binding={k:binding[k] for k in ('session_id','plan_sha256','quest_attempt_id')})
    state=dict(binding);state['party_generation']=state.pop('identity_generation')
    state.update(collector_binding=dict(directory=str(monitor.resolve()),identity=identity),handoff=dict(plan=deepcopy(PLAN)),collector_watermark=None)
    runtime=SimpleNamespace(mode='fixture_only',session=SimpleNamespace(mutex=threading.RLock(),clock=lambda:deepcopy(clock)),
        event=event,bridge=SimpleNamespace(monitor_directory=str(monitor)),_check=lambda:deepcopy(state),
        _fixture_current_frame=deepcopy(frame))
    def validate(f):
        if f!=runtime._fixture_current_frame:raise ValueError('synthetic_sealed_owner_frame_changed')
        return image.read_bytes()
    runtime.validate_frame=validate
    runtime.frame_max_age_ms=lambda:1500
    header=dict(binding=binding,clock={**{k:v for k,v in clock.items() if k!='now_ms'},'captured_ms':1000,'published_ms':1050,'unix_ms':0},
        lifecycle=dict(identity,status='running',started_ms=900,heartbeat_ms=1050,ended_ms=None),
        frame=dict(frame_id=frame['frame_id'],sequence=1,sha256=frame['sha256'],relative_path='sample-1.png',width=2560,height=1440,evidence_kind='synthetic_test_double'))
    return runtime,frame,state,header,clock

def synthetic_analyze(self,path,*,frame_id,stage,roster,context,**kwargs):
    p=dict(frame=dict(frame_id=frame_id,sha256=sha(path),width=2560,height=1440),context=context,
        resources_sha256=self.resources_sha256,status='candidate',diagnostics={},reasons={},
        fields={k:dict(status='unknown',value=None,evidence=[],verified_by=None) for k in ENVELOPE_V2['properties']['fields']['properties']})
    put(p,'scene','battle_attack_marker','EXPLICIT_SYNTHETIC_CONTRACT_NOT_PIXELS')
    put(p,'controls',[dict(role='inspect_cards',rect=[2000,1000,2300,1300],frame_id=frame_id,
        binding={'purpose':'card_gate'},evidence_id='synthetic-control',enabled=True)],'EXPLICIT_SYNTHETIC_CONTRACT_NOT_PIXELS')
    return p

class ContractTests(unittest.TestCase):
    def setUp(self):
        self.r,self.f,self.s,self.h,self.clock=fixture(OUT/self._testMethodName)
        self.reader=CurrentT1Fields03();self.addCleanup(self.reader.close)
        for p in (patch.object(adapter,'_require_owned',lambda r:None),
                  patch.object(adapter,'_source',lambda *a:{'evidence_kind':'synthetic_contract'}),
                  patch.object(CurrentT1Fields03,'analyze',synthetic_analyze)):
            p.start();self.addCleanup(p.stop)
    def produce(self,**kw):return adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='battle',**kw)
    def test_original_protocol_publish_and_unaccepted(self):
        result=adapter.publish_owned(self.r,self.f,self.reader,capture=self.h,stage='battle')
        e=result['envelope'];validate_shape(e,ENVELOPE_V2)
        self.assertEqual(e['clock'],self.h['clock']);self.assertEqual(e['fields']['controls']['status'],'candidate')
        review=read_monitor(self.r.bridge.monitor_directory,self.h['binding'],self.s['collector_binding']['identity'],now=self.clock)
        self.assertTrue(review['fresh']);self.assertFalse(review['live_observation']);self.assertFalse(review['verified_for_execution'])
        self.assertEqual(ACCEPTED_VISUAL_SOURCES,{})
        self.assertFalse(adapter.verify_owned(self.r,self.f,self.reader,e,capture=self.h,stage='battle')['accepted'])
    def test_binding_old_attempt_and_generations(self):
        original=deepcopy(self.h)
        for key in ('quest_attempt_id','identity_generation','card_generation','state_version','phase','wave','turn','session_id','plan_sha256'):
            with self.subTest(key=key):
                self.h=deepcopy(original);v=self.h['binding'][key];self.h['binding'][key]=v+1 if type(v)is int else v+'old'
                with self.assertRaises(ValueError):self.produce()
    def test_same_device_new_attempt_requires_original_new_binding(self):
        self.s['quest_attempt_id']='new-attempt'
        with self.assertRaises(ValueError):self.produce()
        self.h['binding']['quest_attempt_id']='new-attempt'
        with self.assertRaises(ValueError):self.produce() # old owner frame cannot be restamped
        self.f['task_binding']['quest_attempt_id']='new-attempt'
        with self.assertRaises(ValueError):self.produce() # mutating the old frame fails its original seal
        self.f['frame_id']='explicit-new-fixture-frame';self.h['frame']['frame_id']=self.f['frame_id']
        self.r._fixture_current_frame=deepcopy(self.f) # Explicit synthetic NEW owner publication, not product API
        self.assertEqual(self.produce()['envelope']['binding']['quest_attempt_id'],'new-attempt')
    def test_expiry_boot_and_bad_header(self):
        self.clock['now_ms']=2501
        with self.assertRaises(ValueError):self.produce()
        self.clock['now_ms']=1100;self.clock['boot_id']='8'*64
        with self.assertRaises(ValueError):self.produce()
    def test_collector_and_layout_mismatch(self):
        self.h['lifecycle']['capture_session_id']='old'
        with self.assertRaises(ValueError):self.produce()
        self.h['lifecycle']['capture_session_id']='fixture-capture';self.r.event['layout_id']='fsr-16:9'
        with self.assertRaises(ValueError):self.produce()
    def test_mid_inference_generation_change(self):
        def change(reader,*args,**kwargs):
            p=synthetic_analyze(reader,*args,**kwargs);self.s['card_generation']+=1;return p
        with patch.object(CurrentT1Fields03,'analyze',change),self.assertRaises(ValueError):self.produce()
    def test_verified_tamper_and_field_tamper(self):
        e=self.produce()['envelope']
        for kind in ('verified','value','control'):
            with self.subTest(kind=kind):
                changed=deepcopy(e)
                if kind=='verified':changed['fields']['scene']['status']='verified';changed['fields']['scene']['verified_by']='caller'
                elif kind=='value':changed['fields']['scene']['value']='battle_cards'
                else:changed['fields']['controls']['value'][0]['rect'][0]=0
                with self.assertRaises(ValueError):adapter.verify_owned(self.r,self.f,self.reader,changed,capture=self.h,stage='battle')
    def test_explicit_finished_monitor_rejected(self):
        (Path(self.r.bridge.monitor_directory)/'STOP').write_text('fixture',encoding='utf8')
        with self.assertRaises(ValueError):self.produce()
    def test_stale_sequence_not_republished(self):
        adapter.publish_owned(self.r,self.f,self.reader,capture=self.h,stage='battle')
        self.h['frame']['sequence']=0
        with self.assertRaises(ValueError):adapter.publish_owned(self.r,self.f,self.reader,capture=self.h,stage='battle')
    def test_sample_outside_attachment_refused(self):
        self.h['frame']['relative_path']='../escape.png'
        with self.assertRaises(ValueError):adapter.publish_owned(self.r,self.f,self.reader,capture=self.h,stage='battle')
    def test_unknown_cards_cannot_get_entities(self):
        e=self.produce()['envelope'];review=inspect_envelope(e,self.h['binding'],self.s['collector_binding']['identity'],self.clock)
        self.assertIsNone(bind_entities(e,review)['cards'])
    def test_explicit_synthetic_baa_original_binder(self):
        # Only this isolated contract constructs accepted test fields. Not the producer.
        e=self.produce()['envelope'];rows=[dict(slot=i,owner='member2',color=c,selectable=True,entity_id=None) for i,c in enumerate('BAAQB',1)]
        f=deepcopy(e['fields']['scene']);f.update(value=rows,status='verified',verified_by='synthetic-review')
        e['fields']['cards']=f
        acceptance={e['producer']['producer_id']:dict(adapter_sha256=e['producer']['adapter_sha256'],fields=['cards'],
            acceptance_evidence_sha256='a'*64,verifier_id='synthetic-review',evidence_kind='synthetic_test_double')}
        review=inspect_envelope(e,self.h['binding'],self.s['collector_binding']['identity'],self.clock,accepted_sources=acceptance,required_fields=['cards'])
        bound=bind_entities(e,review);self.assertEqual(len({c['entity_id'] for c in bound['cards']}),5)
        self.assertNotEqual(bound['cards'][1]['entity_id'],bound['cards'][2]['entity_id'])
        e['binding']['card_generation']+=1
        again=bind_entities(e,review,bound['book']);self.assertNotEqual(again['cards'][0]['entity_id'],bound['cards'][0]['entity_id'])

class PureTests(unittest.TestCase):
    def test_ten_action_keys_and_swapped_identity(self):
        actions=PLAN['turns'][0]['regular_actions'];self.assertEqual(len(action_coverage(PLAN)),10)
        rows=[dict(front_slot=p,skill_slot=s,available=False,cooldown=6) for p in (1,2,3) for s in (1,2,3)]
        party={'member'+str(i):i for i in range(1,7)}
        pre=skill_action_fields(rows,party,actions);self.assertEqual(len(pre),6)
        party.update(member1=6,member6=1);post=skill_action_fields(rows,party,actions);self.assertEqual(len(post),6)
        self.assertEqual(set(pre)|set(post),{a['action_id'] for a in actions if a['kind']=='skill'})
        self.assertNotIn(actions[0]['action_id'],post);self.assertNotIn('t1-order-change',post)
        self.assertTrue(all(v['target_semantics_confirmed'] is None for v in post.values()))
    def test_missing_CD_not_ready_duplicate_ROI_refused(self):
        action=PLAN['turns'][0]['regular_actions'][0];row=dict(front_slot=1,skill_slot=3,available=True,cooldown=None)
        self.assertIsNone(skill_action_fields([row],{'member1':1},[action])[action['action_id']]['available'])
        self.assertEqual(skill_action_fields([row,row],{'member1':1},[action]),{})
    def test_current_front_aliases_not_rear_or_expected_swap(self):
        fronts=[dict(front_slot=i,appearance_atlas_id=x) for i,x in enumerate([None,505500,1001800],1)]
        result=observed_front_members(fronts,PLAN['party'])
        self.assertIsNone(result['member1']);self.assertIsNone(result['member6']);self.assertEqual(result['member2'],2)
        fronts[0]['appearance_atlas_id']=505500
        self.assertIsNone(observed_front_members(fronts,PLAN['party'])['member2'])
    def test_initial_slots_never_supply_observed_party(self):
        self.assertIsNone(observed_members([],PLAN['party']))
        slots=[dict(slot=7-i,atlas_id=r['data_ref']['svt_id']) for i,r in enumerate(PLAN['party'],1)]
        result=observed_members(slots,PLAN['party']);self.assertEqual(result['member1'],6)
        slots[1]['atlas_id']=slots[0]['atlas_id'];self.assertIsNone(observed_members(slots,PLAN['party']))
    def test_real_reader_unsupported_no_warp(self):
        folder=OUT/'unsupported';folder.mkdir();path=folder/'fixture-4x3.png';Image.new('RGB',(2880,2160)).save(path)
        with CurrentT1Fields03() as reader:
            result=reader.analyze(path,frame_id='synthetic',stage='inspect',roster=PLAN['party'],context={})
        self.assertEqual(result['status'],'unsupported');self.assertIsNone(result['fields']['cards']['value'])
    def test_registration_not_installable(self):
        p=adapter.registration_candidate();self.assertFalse(p['registration_eligible']);self.assertIsNone(p['acceptance_evidence_sha256'])
    def test_native_component_synthetic_badge_and_blank(self):
        import cv2,numpy as np
        from current_t1_card_components03 import NativeCardComponents03
        reader=NativeCardComponents03();im=np.zeros((1440,2560,3),np.uint8)
        fast=dict(card_page_candidate=True,cards=[dict(slot=i+1,xyxy=[i*500+10,650,i*500+490,1350]) for i in range(5)])
        for key,x,y in (('first',150,750),('attack',120,980)):
            ref=reader.order.refs[key];h,w=ref.shape[:2];im[y:y+h,x:x+w]=ref
        r=reader.analyze(cv2.cvtColor(im,cv2.COLOR_BGR2RGB),fast,frame_id='synthetic-native',frame_sha256='a'*64)
        self.assertEqual(r['cards'][0]['selected_order'],1)
        self.assertTrue(all(c['selectable'] is None and c['entity_id'] is None for c in r['cards']))
        blank=reader.analyze(np.zeros_like(im),fast,frame_id='synthetic-blank',frame_sha256='b'*64)
        self.assertTrue(all(c['selected_order'] is None and c['disabled'] is None for c in blank['cards']))
        dump=dict(synthetic_badge=r,synthetic_blank=blank,evidence_kind='synthetic_component_not_native_validation')
        (OUT/'native-component-synthetic.json').write_text(json.dumps(dump,ensure_ascii=False,indent=2),encoding='utf8')
