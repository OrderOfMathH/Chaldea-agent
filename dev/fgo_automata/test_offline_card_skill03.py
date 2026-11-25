"""Focused saved-pixel and explicitly synthetic-contract tests; no services."""
import unittest,tempfile,json
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
import cv2,numpy as np
from card_skill03_v1 import CardState03,FirstSkill03,APP,PROFILE
from inspect_card_skill03_v2 import validate_inspect_back_evidence

CARDS=APP/'evidence/card_selectability04_20261031/frames'
SKILLS=APP/'evidence/alice_case03_20261029/details-01/skills'

def contract_fixture():
    """No filesystem/source/Store paths. Not a recording with a forged clock."""
    context=dict(session_id='synthetic',plan_sha256='f'*64,quest_attempt_id='fixture',wave=1,turn=1,party_generation=0,card_generation=0)
    frames={}
    for i,name in enumerate(('preinspect','cards','preback','skill_home')):
        frames[name]=dict(frame_id=name,frame_sha256=str(i)*64,source_domain='native_original_owner_frame',
            dimensions=[2560,1440],device_binding={'fixture':True},context=deepcopy(context),
            source_verified=True,selected_entities=[],five_slots_complete_candidate=True,
            cards=[dict(slot=j,owner='fixture-alice',color=('B','A','A','Q','Q')[j-1]) for j in range(1,6)],
            scene='battle_cards' if i in (1,2) else 'battle_attack_marker',
            capture_started=dict(host_id='fixture',boot_id='fixture',domain_id='fixture',source='fixture_monotonic',unit='ms',now_ms=100+i*100))
    operations=[]
    for role,before,after in [('inspect_cards','preinspect','cards'),('back_from_cards','preback','skill_home')]:
        t=frames[before]['capture_started']['now_ms']
        operations.append(dict(operation_id='fixture-'+role,context=deepcopy(context),status='effect_confirmed',
            native_route=[role],native_v2_commit={'receipt':dict(frame_id=after,operation_id='fixture-'+role,effect_confirmed=True)},
            journal_verified=True,intervening_inputs=[],
            native_steps=[dict(role=role,status='returned',frame_id=before,dispatched_ms=t+10,returned_ms=t+20,
                receipt=dict(actual_device_dispatch=True,command_kind='tap'))]))
    return dict(frames=frames,operations=operations,context=context,evidence_kind='synthetic_contract')

class PixelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.reader=CardState03();cls.skill=FirstSkill03()
    @classmethod
    def tearDownClass(cls):cls.reader.close()
    def card(self,n,**kwargs):return self.reader.analyze(CARDS/f'full-f{n:06d}.png',**kwargs)
    def changed(self,path,mutate,reader):
        raw=cv2.imdecode(np.frombuffer(path.read_bytes(),np.uint8),cv2.IMREAD_COLOR);mutate(raw)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'synthetic.png';cv2.imencode('.png',raw)[1].tofile(str(p));return reader.analyze(p)
    def test_full_first_across_two_slots(self):
        for n,slot in [(6719,3),(6765,1)]:
            r=self.card(n);self.assertEqual([e['screen_slot'] for e in r['selected_order_candidates']],[slot])
            self.assertEqual(r['cards'][slot-1]['selected_order'],1)
            self.assertTrue(all(c['selectable'] is None and c['entity_id'] is None for c in r['cards']))
    def test_cancel_reselect_is_frame_local(self):
        a=self.card(6719);b=self.card(6736);c=self.card(6765)
        self.assertEqual(a['selected_order_candidates'][0]['screen_slot'],3)
        self.assertEqual(b['selected_order_candidates'],[])
        self.assertIsNone(b['cards'][2]['selected_order'])
        self.assertEqual(c['selected_order_candidates'][0]['screen_slot'],1)
        self.assertNotEqual(a['cards'][0]['observation_instance'],c['cards'][0]['observation_instance'])
    def test_unselected_onset_late_no_availability(self):
        for n in (6717,6718,6764,6792,6810):
            r=self.card(n);self.assertTrue(all(c['selectable'] is None for c in r['cards']))
            self.assertFalse(r['accepted'])
    def test_missing_attack_word_rejects_selected(self):
        r=self.changed(CARDS/'full-f006765.png',lambda a:a.__setitem__((slice(1360,1470),slice(400,800)),0),self.reader)
        self.assertEqual(r['selected_order_candidates'],[])
    def test_missing_first_word_rejects_selected(self):
        r=self.changed(CARDS/'full-f006765.png',lambda a:a.__setitem__((slice(1120,1360),slice(420,730)),0),self.reader)
        self.assertEqual(r['selected_order_candidates'],[])
    def test_hidden_page_anchor_rejects_slot(self):
        r=self.changed(CARDS/'full-f006765.png',lambda a:a.__setitem__((slice(1530,1630),slice(2400,2660)),0),self.reader)
        self.assertEqual(r['selected_order_candidates'],[])
    def test_partial_word_and_white_flash(self):
        r=self.changed(CARDS/'full-f006765.png',lambda a:a.__setitem__((slice(1370,1465),slice(520,625)),0),self.reader)
        self.assertEqual(r['selected_order_candidates'],[])
        r=self.changed(CARDS/'full-f006765.png',lambda a:a.__setitem__((slice(1000,1530),slice(100,2780)),255),self.reader)
        self.assertEqual(r['selected_order_candidates'],[])
    def test_obscured_card_and_dark_hand(self):
        for mutate in (lambda a:a.__setitem__((slice(1060,1530),slice(830,1260)),0),
                       lambda a:a.__setitem__((slice(1000,1530),slice(100,2780)),a[1000:1530,100:2780]//3)):
            r=self.changed(CARDS/'full-f006717.png',mutate,self.reader)
            self.assertIsNone(r['five_slots_complete_candidate']);self.assertTrue(all(c['selectable'] is None for c in r['cards']))
    def test_native_geometry_unsupported(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'native-shaped-fixture.png';cv2.imencode('.png',np.zeros((1440,2560,3),np.uint8))[1].tofile(str(p))
            self.assertEqual(self.reader.analyze(p)['status'],'unsupported')
            self.assertEqual(self.skill.analyze(p)['status'],'unsupported')
        self.assertEqual(self.reader.analyze(CARDS/'full-f006765.png',profile='native-2560x1440')['status'],'unsupported')
    def test_target_source_and_102(self):
        for n in (5340,6120):
            r=self.skill.analyze(SKILLS/f'full-f{n:06d}.png')
            self.assertTrue(r['target_dialog_candidate']);self.assertEqual(r['target_appearance']['screen_slot'],1)
            for k in ('ready','selected_target','target_effects','actor','observed_skill_number'):self.assertIsNone(r[k])
    def test_nondialog_and_cd_are_independent(self):
        for n in (5520,5580,5640):
            r=self.skill.analyze(SKILLS/f'full-f{n:06d}.png');self.assertIsNone(r['target_dialog_candidate'])
            self.assertIsNone(r['target_effects']);self.assertIsNone(r['ready'])
        r=self.skill.analyze(SKILLS/'full-f005640.png')
        self.assertEqual([c['cooldown'] for c in r['cooldown_candidates']],[6,None,None])
    def test_target_title_close_portrait_hidden(self):
        for box in [(1170,760,1740,830),(2130,650,2300,820),(720,900,1120,1300)]:
            x,y,u,v=box
            r=self.changed(SKILLS/'full-f006120.png',lambda a:a.__setitem__((slice(y,v),slice(x,u)),0),self.skill)
            self.assertIsNone(r['target_appearance']['atlas_id'])
    def test_duplicate_target_portrait_abstains(self):
        def duplicate(a):a[900:1300,1200:1600]=a[900:1300,720:1120]
        r=self.changed(SKILLS/'full-f006120.png',duplicate,self.skill)
        self.assertIsNone(r['target_appearance']['atlas_id'])

class ContinuityTests(unittest.TestCase):
    def test_synthetic_contract_only(self):
        result=validate_inspect_back_evidence(**contract_fixture())
        self.assertTrue(result['candidate'],result['reasons']);self.assertFalse(result['accepted']);self.assertIsNone(result['first_skill_ready'])
    def test_historical_pts_not_clock(self):
        f=contract_fixture();f['evidence_kind']='historical'
        for row in f['frames'].values():row['capture_started']={'pts':123};row['source_domain']=PROFILE;row['dimensions']=[2880,2160]
        self.assertFalse(validate_inspect_back_evidence(**f)['candidate'])
    def test_context_domain_clock_and_extra_input(self):
        mutations=[lambda f:f['frames']['skill_home']['context'].update(party_generation=1),
            lambda f:f['frames']['skill_home'].update(source_domain=PROFILE),
            lambda f:f['frames']['cards']['capture_started'].update(domain_id='other'),
            lambda f:f['operations'][1].update(intervening_inputs=['skill']),
            lambda f:f['operations'][0].update(status='returned'),
            lambda f:f['frames']['preback'].update(selected_entities=['card3'])]
        for mutate in mutations:
            f=contract_fixture();mutate(f);self.assertFalse(validate_inspect_back_evidence(**f)['candidate'])
    def test_full_cards_and_baa_distinct_slots(self):
        f=contract_fixture();self.assertTrue(validate_inspect_back_evidence(**f)['candidate'])
        f['frames']['cards']['cards'][2]['slot']=2
        self.assertFalse(validate_inspect_back_evidence(**f)['candidate'])
        f=contract_fixture();f['frames']['cards']['cards'][0]['owner']=None
        self.assertFalse(validate_inspect_back_evidence(**f)['candidate'])
    def test_stale_frame_wrong_route_wrong_receipt(self):
        for mutate in [lambda f:f['operations'][1]['native_steps'][0].update(returned_ms=500),
                       lambda f:f['operations'][1].update(native_route=['skill']),
                       lambda f:f['operations'][1]['native_steps'][0]['receipt'].update(actual_device_dispatch=False),
                       lambda f:f['frames']['preback']['capture_started'].update(now_ms=150)]:
            f=contract_fixture();mutate(f);self.assertFalse(validate_inspect_back_evidence(**f)['candidate'])
    def test_native_wrapper_preserves_join_and_unknown(self):
        import inspect_cards03_v1 as old
        from inspect_card_skill03_v2 import inspect_card_candidates
        import inspect_card_skill03_v2 as module
        import hashlib
        report=dict(cards=[dict(slot=i,owner='observed-member',color=c) for i,c in enumerate('BAAQQ',1)],continuity={'context':{'card_generation':1}})
        frame=dict(frame_id='fixture-current',sha256='a'*64)
        with patch.object(old,'inspect_card_candidates',return_value=deepcopy(report)) as base:
            r=inspect_card_candidates(None,frame,None,inspect_operation_id='fixture-inspect',expected_code_sha256=hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest())
        self.assertEqual(r['cards'][0]['owner'],'observed-member');self.assertEqual(r['cards'][1]['color'],'A')
        self.assertNotEqual(r['cards'][1]['observation_instance'],r['cards'][2]['observation_instance'])
        self.assertTrue(all(c['selectable'] is None and c['entity_id'] is None for c in r['cards']))
        self.assertEqual(base.call_args.kwargs['inspect_operation_id'],'fixture-inspect')

if __name__=='__main__':unittest.main()
