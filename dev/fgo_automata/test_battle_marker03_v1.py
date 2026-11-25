"""Source regressions and explicitly synthetic routing; no live truth claim."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import json,tempfile,threading,unittest,sys
import cv2
import numpy as np
from PIL import Image
import battle_marker03_v1 as module

APP=Path(__file__).resolve().parent;ROOT=APP.parents[1]
sys.path[:0]=[str(APP.parent),str(APP.parent/'codex_bridge')]
SKILL=APP/'evidence/t1_simple_20261019/00-t1-before.png'
CARDS=APP/'evidence/vision03_20261024/card-frame-0.png'
VIEW=[1,40,911,552]

class BattleMarkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.reader=module.BattleMarker03()
    @classmethod
    def tearDownClass(cls):cls.reader.close()
    def analyze_variant(self,im):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'explicit-synthetic.png';Image.fromarray(im).save(p);return self.reader.analyze(p)
    def skill_pixels(self):
        with Image.open(SKILL) as im:return np.array(im.convert('RGB').crop(VIEW).resize((1280,720),Image.Resampling.LANCZOS))
    def test_actual_skill_marker_wave_turn_and_wrong_party_name_not_filled(self):
        r=self.reader.analyze(SKILL,viewport=VIEW)
        self.assertEqual(r['scene'],'battle_attack_marker');self.assertEqual(r['battle_context'],dict(wave=1,turn=1))
        self.assertEqual([f['appearance_atlas_id'] for f in r['front_appearances']],[705000,505500,None])
        self.assertEqual(r['controls'][0]['role'],'inspect_cards');self.assertEqual(r['controls'][0]['binding'],dict(purpose='card_gate'))
        self.assertIsNone(r['party_slots']);self.assertFalse(r['production_accepted'])
        self.assertEqual(r['file_format'],'JPEG')
    def test_actual_cards_back_but_unknown_context_and_owner(self):
        r=self.reader.analyze(CARDS)
        self.assertEqual(r['scene'],'battle_cards');self.assertEqual(r['controls'][0]['role'],'back_from_cards')
        self.assertEqual(r['battle_context'],dict(wave=None,turn=None));self.assertIsNone(r['card_page_corroboration']['owners'])
    def test_dark_overlay_never_enabled(self):
        self.assertEqual(self.analyze_variant((self.skill_pixels()*.5).astype('uint8'))['controls'],[])
    def test_attack_roi_mask_rejects_current_control(self):
        im=self.skill_pixels();im[540:715,1030:1260]=0
        self.assertEqual(self.analyze_variant(im)['controls'],[])
    def test_cropped_and_unreviewed_video_geometry_rejected(self):
        with self.assertRaisesRegex(ValueError,'16x9'):self.reader.analyze(SKILL)
        p=APP/'evidence/alice_case03_20261029/details-01/skills/full-f005040.png'
        with self.assertRaisesRegex(ValueError,'16x9'):self.reader.analyze(p)
    def test_mapping_matches_local_atlas_and_605200_not_louhi(self):
        data=json.loads((ROOT/'atlas/nice_servant.json').read_text(encoding='utf-8'));atlas={r['id']:r for r in data}
        self.assertEqual(atlas[605200]['className'],'assassin');self.assertEqual(atlas[705000]['className'],'berserker')
        mappings={e['file']:e['atlas_id'] for e in self.reader.meta['entries']}
        self.assertEqual(mappings['louhi-name.png'],705000);self.assertEqual(mappings['hebi-name.png'],605200)
        self.assertEqual(mappings['kazura-name.png'],1001800);self.assertIsNone(mappings['artoria-ambiguous-name.png'])
    def test_synthetic_local_name_calibration_does_not_bind_members(self):
        im=self.skill_pixels()
        for slot,name in [(1,'hebi-name.png'),(3,'kazura-name.png')]:
            im[675:720,(slot-1)*318:slot*318]=0
            ref=np.array(Image.open(module.ASSETS/name).convert('RGB'));h,w=ref.shape[:2]
            im[695:695+h,(slot-1)*318+100:(slot-1)*318+100+w]=ref
        r=self.analyze_variant(im)
        self.assertEqual([f['appearance_atlas_id'] for f in r['front_appearances']],[605200,505500,1001800])
        self.assertTrue(all(f['runtime_member_id'] is None for f in r['front_appearances']))
    def semantic_fixture(self):
        plan=json.loads((APP/'plans/alice-max-t1-test-1.0.json').read_text(encoding='utf-8'))
        team=dict(scene='team_confirmation',slots=[dict(slot=m['initial_slot'],atlas_id=m['data_ref']['svt_id']) for m in plan['party']])
        battle=dict(front_appearances=[dict(front_slot=s,appearance_atlas_id=team['slots'][s-1]['atlas_id']) for s in (1,2,3)])
        return plan,team,battle
    def test_synthetic_semantic_join_preserves_actual_slot_not_plan_initial(self):
        p,t,b=self.semantic_fixture();t['slots'][0]['slot'],t['slots'][1]['slot']=2,1
        b['front_appearances'][0]['appearance_atlas_id']=505500;b['front_appearances'][1]['appearance_atlas_id']=605200
        self.assertEqual(module._bind_six_observed_members(t,b,p)['member1'],2)
    def test_six_join_rejects_unknown_wrong_reorder_or_duplicate(self):
        for variation in ('unknown','wrong','duplicate','cut'):
            p,t,b=self.semantic_fixture()
            if variation=='unknown':b['front_appearances'][0]['appearance_atlas_id']=None
            if variation=='wrong':b['front_appearances'][0]['appearance_atlas_id']=705000
            if variation=='duplicate':t['slots'][0]['atlas_id']=505500
            if variation=='cut':t['slots'].pop()
            with self.assertRaises(ValueError):module._bind_six_observed_members(t,b,p)
    def synthetic_runtime(self,path):
        state=dict(session_id='synthetic',plan_sha256='synthetic',quest_attempt_id='synthetic-attempt',wave=1,turn=1,phase='regular',state_version=1,party_generation=1,card_generation=1)
        clock=dict(host_id='synthetic',boot_id='synthetic',domain_id='synthetic',source='synthetic',unit='ms')
        frame=dict(frame_id='synthetic',original_path=str(path),sha256=module.sha(path),resolution=[1280,720],
            capture_started=dict(clock,now_ms=1),consumer_readable=dict(clock,now_ms=2),source='mumu_native_raw_lossless_png')
        rt=SimpleNamespace(mode='production',session=SimpleNamespace(mutex=threading.RLock()),_check=lambda:deepcopy(state),
            validate_frame=Mock(return_value=Path(path).read_bytes()),_pin_native=Mock(),event=dict(kind='battle'))
        return rt,frame
    def project_args(self):return dict(expected_code_sha256=module.sha(module.__file__),expected_assets_sha256=self.reader.assets_sha256)
    def test_diagnostic_projection_never_pins_and_role_refuses_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'explicit-synthetic.png';Image.fromarray(self.skill_pixels()).save(p);rt,f=self.synthetic_runtime(p)
            with patch.object(module,'native_source_evidence',return_value=dict(byte_conversion_verified=True)),patch('execution_trial.check'),patch.object(module,'original_team_continuity',side_effect=ValueError('original_team_missing')):
                r=module.project_native_battle_marker(rt,f,self.reader,**self.project_args())
                self.assertFalse(r['pinned']);self.assertIsNone(r['party_slots']);self.assertEqual(r['controls'],[]);rt._pin_native.assert_not_called()
                with self.assertRaisesRegex(ValueError,'continuity_unknown'):module.project_native_battle_marker(rt,f,self.reader,role='inspect_cards',**self.project_args())
    def test_synthetic_projection_exact_role_bind_and_navigation_event_reject(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'explicit-synthetic.png';Image.fromarray(self.skill_pixels()).save(p);rt,f=self.synthetic_runtime(p)
            plan,team,battle=self.semantic_fixture()
            party=module._bind_six_observed_members(team,battle,plan)
            continuity=dict(party_slots=party,front={k:v for k,v in party.items() if v<=3})
            with patch.object(module,'native_source_evidence',return_value={}),patch('execution_trial.check'),patch.object(module,'original_team_continuity',return_value=continuity):
                out=module.project_native_battle_marker(rt,f,self.reader,role='inspect_cards',**self.project_args())
                self.assertTrue(out['pinned']);self.assertFalse(out['production_accepted']);self.assertEqual(out['field_evidence']['party_slots'],'synthetic')
                rt.event={'kind':'entry_navigation'}
                with self.assertRaisesRegex(ValueError,'event_rebind'):module.project_native_battle_marker(rt,f,self.reader,role='inspect_cards',**self.project_args())
                with self.assertRaisesRegex(ValueError,'exact_card_gate'):module.project_native_battle_marker(rt,f,self.reader,role='skill',**self.project_args())
    def test_STOP_and_wrong_pin_refuse(self):
        rt=SimpleNamespace(session=SimpleNamespace(mutex=threading.RLock()),validate_frame=Mock(side_effect=ValueError('STOP')))
        with self.assertRaisesRegex(ValueError,'STOP'):module.project_native_battle_marker(rt,{},self.reader,**self.project_args())
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'explicit-synthetic.png';Image.fromarray(self.skill_pixels()).save(p);rt,f=self.synthetic_runtime(p)
            args=self.project_args();args['expected_code_sha256']='incorrect'
            with patch('execution_trial.check'):
                with self.assertRaisesRegex(ValueError,'fixed_battle'):module.project_native_battle_marker(rt,f,self.reader,**args)
    def original_fixture(self,root):
        plan,team,battle=self.semantic_fixture();battle['battle_context']=dict(wave=1,turn=1)
        clock=dict(host_id='synthetic',boot_id='synthetic',domain_id='synthetic',source='synthetic',unit='ms')
        binding={k:'synthetic' for k in ('instance','serial','instance_identity','android_boot_id','package','app_pids','logical_display_id','physical_display_id')}
        entry=root/'entry-synthetic';entry.mkdir();owner=root/'owner01';owner.mkdir()
        name='synthetic-enter-frame';png=owner/(name+'.png');Image.fromarray(self.skill_pixels()).save(png)
        before=dict(frame_id=name,original_path=str(png),sha256=module.sha(png),binding=binding,capture_started=dict(clock,now_ms=10))
        (owner/(name+'.json')).write_text(json.dumps(before),encoding='utf-8')
        action=dict(action_id='synthetic-enter',frame_id=name,captured_ms=10,dispatch_ms=20,kind='enter_quest',context=dict(run_id='synthetic',quest_attempt_id='synthetic-attempt'))
        events=[dict(event='dispatch_intent',action=action),dict(event='dispatch_returned_effect_unverified',action_id=action['action_id'],receipt=dict(actual_device_dispatch=True))]
        def write_events(rows):(entry/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in rows)+'\n',encoding='utf-8')
        write_events(events)
        inputs=[dict(event='input_dispatch',clock=dict(clock,now_ms=21),actual_device_dispatch=True),dict(event='input_return',clock=dict(clock,now_ms=22))]
        (owner/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in inputs)+'\n',encoding='utf-8')
        state=dict(session_id='synthetic',quest_attempt_id='synthetic-attempt',party_generation=1,cursor=0,used_actions=[],entry_session_path=str(entry),handoff=dict(plan=plan))
        rt=SimpleNamespace(_check=lambda:state,bridge=SimpleNamespace(store=SimpleNamespace(directory=root)),session=SimpleNamespace(directory=owner),entry_session=None)
        frame=dict(binding=deepcopy(binding),capture_started=dict(clock,now_ms=30))
        team['frame_sha256']=before['sha256']
        return rt,frame,battle,team,events,write_events,owner
    def test_synthetic_original_journal_source_binding_positive(self):
        with tempfile.TemporaryDirectory() as d:
            rt,f,b,t,events,write,owner=self.original_fixture(Path(d))
            with patch.object(module,'native_source_evidence',return_value={}),patch('team_navigation03_v1.TeamNavigation03.analyze',return_value=t):
                out=module.original_team_continuity(rt,f,b)
                self.assertEqual(len(out['party_slots']),6);self.assertEqual(out['party_slots']['member1'],1)
                self.assertIn('not_current_rear_pixels',out['rear_identity_basis'])
    def test_original_journal_missing_return_device_change_and_unlinked_attempt_reject(self):
        for variant in ('no_return','different_device','new_attempt_unlinked','intervening_input','wrong_front','unverified_dispatch','uncertain'):
            with tempfile.TemporaryDirectory() as d:
                rt,f,b,t,events,write,owner=self.original_fixture(Path(d))
                if variant=='no_return':write(events[:1])
                if variant=='different_device':f['binding']['android_boot_id']='other'
                if variant=='new_attempt_unlinked':rt._check()['quest_attempt_id']='new'
                if variant=='intervening_input':
                    with (owner/'events.jsonl').open('a',encoding='utf-8') as log:log.write(json.dumps(dict(event='input_dispatch',clock=dict(f['capture_started'],now_ms=25)))+'\n')
                if variant=='wrong_front':b['front_appearances'][0]['appearance_atlas_id']=None
                if variant=='unverified_dispatch':
                    p=owner/'events.jsonl';p.write_text(p.read_text(encoding='utf-8').replace('"actual_device_dispatch": true','"actual_device_dispatch": false'),encoding='utf-8')
                if variant=='uncertain':
                    with (owner/'events.jsonl').open('a',encoding='utf-8') as log:log.write(json.dumps(dict(event='input_uncertain',clock=dict(f['capture_started'],now_ms=23)))+'\n')
                with patch.object(module,'native_source_evidence',return_value={}),patch('team_navigation03_v1.TeamNavigation03.analyze',return_value=t):
                    with self.assertRaises(ValueError):module.original_team_continuity(rt,f,b)

    def test_event_changes_and_back_continuity_never_pin(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'explicit-synthetic.png';Image.fromarray(self.skill_pixels()).save(p);rt,f=self.synthetic_runtime(p)
            def changed(*args):rt.event={'kind':'battle','changed':True};return None
            with patch.object(module,'native_source_evidence',return_value={}),patch('execution_trial.check'),patch.object(module,'original_team_continuity',side_effect=changed):
                with self.assertRaisesRegex(ValueError,'state_or_event_changed'):
                    module.project_native_battle_marker(rt,f,self.reader,**self.project_args())
                rt._pin_native.assert_not_called()
            with patch.object(module,'native_source_evidence',return_value={}),patch('execution_trial.check'),patch.object(module,'original_team_continuity',return_value=None):
                with self.assertRaisesRegex(ValueError,'back_action_continuity_after_inspect_unsupported'):
                    module.project_native_battle_marker(rt,f,self.reader,role='back_from_cards',**self.project_args())
                rt._pin_native.assert_not_called()

if __name__=='__main__':unittest.main()
