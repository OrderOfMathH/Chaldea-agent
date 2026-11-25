"""Synthetic contract boundaries + retained-source smoke, never live acceptance."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from PIL import Image

APP=Path(__file__).resolve().parent
sys.path[:0]=[str(APP.parent),str(APP.parent/'codex_bridge')]
from alice_t1_vision import (AliceT1Vision,Assets,PROFILE,SCOPE,REQUIRED_SUPPORT,
    support_fields,validate_support_generation,card_options,T1HitWindows,envelope_v2,consume_owned,
    swap_identity_candidate,critical_text_box_candidate,validate_owner_projection)


class T1VisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.reader=AliceT1Vision()
    @classmethod
    def tearDownClass(cls):cls.reader.close()

    def packet(self,n=1,ordinal=1):
        return dict(frame=dict(frame_id='SYNTHETIC-'+str(n),sha256=str(n)*64),
            context={k:1 if 'generation' in k else 'SYNTHETIC-'+k for k in SCOPE},
            source=dict(kind='synthetic_fixture',time_source='synthetic_ordinal',family='synthetic'),
            diagnostics=dict(t1=dict(attack_banner=dict(position=ordinal,extra=False),
                damage=dict(actual_critical_candidate=True,blue_noncritical_candidate=False))))

    def row(self,values=None,panel='owned'):
        values=dict(REQUIRED_SUPPORT if values is None else values)
        r=dict(row_id='row1',values=values,box=[0,0,100,100],skill_panel=panel,
            field_evidence_ids={k:'e-'+k for k in values})
        report=dict(frame_id='f',frame_sha256='a'*64,list_generation='g',support_rows=[r],evidence={})
        for k,v in values.items():report['evidence']['e-'+k]=dict(row_id='row1',frame_id='f',
            list_generation='g',field=k,value=v,box=[1,1,10,10],score=.99)
        return report

    def track(self,packet=None,pattern='QAB'):
        p=packet or self.packet();return T1HitWindows(p['context'],pattern,[1,2,3])

    def test_same_row_all_fields_is_candidate_only(self):
        r=support_fields(self.row())[0];self.assertEqual(r['requirement_result'],'pass')
        self.assertFalse(r['accepted']);self.assertIsNone(r['selectable'])

    def test_np5_alone_cannot_qualify(self):
        r=support_fields(self.row(dict(np_level=5)))[0]
        self.assertEqual(r['requirement_result'],'unknown');self.assertIn('servant_id',r['unknown'])

    def test_append_levels_cannot_be_main_levels(self):
        r=support_fields(self.row(panel='append'))[0]
        self.assertTrue(all(r['fields']['skill'+str(i)]['value'] is None for i in (1,2,3)))

    def test_cross_row_evidence_rejected(self):
        r=self.row();r['evidence']['e-np_level']['row_id']='row2'
        self.assertIsNone(support_fields(r)[0]['fields']['np_level']['value'])

    def test_cross_frame_or_generation_rejected(self):
        for k,v in [('frame_id','other'),('list_generation','old')]:
            r=self.row();r['evidence']['e-np_level'][k]=v
            self.assertIsNone(support_fields(r)[0]['fields']['np_level']['value'])

    def test_hidden_CE_and_identity_are_explicitly_unsupported(self):
        r=support_fields(self.row(dict(np_level=5)))[0]
        for k in ('craft_essence_id','servant_id'):self.assertEqual(r['fields'][k]['support'],'unsupported')

    def test_mismatch_rejects_without_guessing_unknown(self):
        r=support_fields(self.row(dict(np_level=4)))[0]
        self.assertEqual(r['requirement_result'],'fail');self.assertIn('servant_id',r['unknown'])

    def test_refresh_scroll_detail_return_invalidate(self):
        p=self.packet();p['diagnostics']['t1']['support_fields']=support_fields(self.row())
        self.assertEqual(validate_support_generation(p,'g'),[]) # wrong original SHA too
        p['frame']['sha256']='a'*64
        self.assertEqual(len(validate_support_generation(p,'g')),1)
        for new in ('refresh-2','scroll-2','detail-return-2'):self.assertEqual(validate_support_generation(p,new),[])

    def test_offscreen_ROI_rejected(self):
        r=self.row();r['evidence']['e-np_level']['box']=[99,1,10,10]
        self.assertIsNone(support_fields(r)[0]['fields']['np_level']['value'])

    def test_synthetic_BAA_requires_distinct_screen_instances(self):
        p=self.packet();p['diagnostics']['t1']['screen_card_instances']=[
            dict(slot=i+1,color=c,screen_instance_id=str(i),appearance_owner='appearance-505500') for i,c in enumerate('BAAQQ')]
        a=card_options(p);self.assertTrue(any(x['pattern']=='BAA' for x in a))
        p['diagnostics']['t1']['screen_card_instances'][2]['screen_instance_id']='1'
        self.assertFalse(any(x['pattern']=='BAA' for x in card_options(p)))

    def test_QAB_priority_and_three_required_not_FSR_two(self):
        p=self.packet();p['diagnostics']['t1']['screen_card_instances']=[
            dict(slot=i+1,color=c,screen_instance_id=str(i),appearance_owner='appearance-505500') for i,c in enumerate('QABAA')]
        a=card_options(p);self.assertEqual(a[0]['pattern'],'QAB')
        self.assertEqual(self.track().result()['required_critical'],[True]*3)

    def test_NP_and_Extra_do_not_supply_ordinary_critical(self):
        for kind in ('NP','Extra','unknown'):
            row=self.track().feed(self.packet(),1,attack_kind=kind);self.assertIsNone(row['critical_popup_candidate'])

    def test_all_three_candidates_do_not_pass_result_or_end(self):
        t=self.track()
        for n in (1,2,3):self.assertTrue(t.feed(self.packet(n,n),n,attack_kind='ordinary')['critical_popup_candidate'])
        r=t.result();self.assertEqual(r['actual_critical'],[None]*3)
        for k in ('break_observed','attack_finished','extra_finished'):self.assertIsNone(r[k])

    def test_nonconsecutive_frames_invalidates_hit_coverage(self):
        t=self.track();t.feed(self.packet(),1,attack_kind='ordinary')
        self.assertIsNone(t.feed(self.packet(3),3,attack_kind='ordinary')['critical_popup_candidate'])
        self.assertTrue(t.result()['invalidated'])

    def test_identity_or_event_change_invalidates(self):
        for k in SCOPE:
            p=self.packet();t=self.track(p);p['context'][k]='different'
            self.assertIsNone(t.feed(p,1,attack_kind='ordinary')['critical_popup_candidate'])

    def test_source_switch_or_duplicate_rejected(self):
        t=self.track();t.feed(self.packet(),1,attack_kind='ordinary')
        self.assertEqual(t.feed(self.packet(),2,attack_kind='ordinary')['reason'],'duplicate_frame')
        t=self.track();t.feed(self.packet(),1,attack_kind='ordinary');p=self.packet(2);p['source']['time_source']='other'
        self.assertEqual(t.feed(p,2,attack_kind='ordinary')['reason'],'source_or_time_domain_changed')

    def test_ordinal_backward_rejected(self):
        t=self.track();t.feed(self.packet(1,2),1,attack_kind='ordinary')
        self.assertEqual(t.feed(self.packet(2,1),2,attack_kind='ordinary')['reason'],'ordinal_order_conflict')

    def test_six_expected_members_cannot_fill_front_or_boss(self):
        p=self.reader.analyze(APP/'evidence/t1_simple_20261019/00-t1-before.png',
            dict(expected_party=['member'+str(i) for i in range(1,7)]),viewport=[1,40,911,552])
        self.assertIsNone(p['fields']['party_slots']['value']);self.assertIsNone(p['fields']['enemy']['value'])
        self.assertEqual(p['source']['file_format'],'JPEG') # historical .png suffix is misleading
        self.assertEqual(p['source']['hash_domain'],'original_file_bytes_sha256')
        self.assertEqual([x['appearance_atlas_id'] for x in p['diagnostics']['t1']['front_appearances']],[None,505500,None])
        self.assertIsNone(swap_identity_candidate(p,p)['swap_1_6_confirmed'])

    def test_unsupported_profile_not_fsr_declaration(self):
        p=self.reader.analyze(APP/'evidence/vision03_20261024/card-frame-0.png',profile='fsr-16:9')
        self.assertEqual(p['diagnostics']['t1']['support'],'unsupported')

    def test_no_BBC_installation_read_in_new_runtime(self):
        original=Path.read_bytes
        def guarded(p):
            if 'BBchannel' in str(p) or '/runtime/' in str(p).replace('\\','/'):raise AssertionError('BBC runtime read')
            return original(p)
        with patch.object(Path,'read_bytes',guarded):
            v=AliceT1Vision();v.analyze(APP/'evidence/vision03_20261024/card-frame-0.png');v.close()

    def test_v2_envelope_on_SYNTHETIC_frame_preserves_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'SYNTHETIC.png';Image.new('RGB',(1280,720)).save(path)
            capture=json.loads((APP.parent/'codex_bridge/examples/envelope.json').read_text(encoding='utf-8'))
            p=self.reader.analyze(path,capture['binding'],frame_id='SYNTHETIC-T1')
            capture['frame'].update(frame_id=p['frame']['frame_id'],sha256=p['frame']['sha256'],width=1280,height=720,evidence_kind='synthetic_test_double')
            envelope=envelope_v2(p,capture)
            for k in ('clock','lifecycle','binding','frame'):self.assertEqual(envelope[k],capture[k])
            self.assertTrue(all(f['status']!='verified' for f in envelope['fields'].values()))
            capture['frame']['sha256']='b'*64
            with self.assertRaises(ValueError):envelope_v2(p,capture)

    def test_owner_currentness_checked_after_inference(self):
        class Owner:
            session=type('Session',(),dict(mutex=threading.RLock()))()
            calls=0
            def validate_frame(self,f):
                self.calls+=1
                if self.calls==2:raise ValueError('frame_expired')
        o=Owner();frame=dict(runtime_event=dict(layout_id=PROFILE),task_binding={},
            original_path=str(APP/'evidence/vision03_20261024/card-frame-0.png'),frame_id='f',
            source='synthetic_test_double',capture_started={},consumer_readable={})
        with self.assertRaisesRegex(ValueError,'expired'):consume_owned(o,frame,self.reader)
        self.assertEqual(o.calls,2)

    def test_three_slots_and_complete_scope_required(self):
        for slots in ([1,1,2],[1,2],[0,2,3]):
            with self.assertRaises(ValueError):T1HitWindows(self.packet()['context'],'BAA',slots)
        with self.assertRaises(ValueError):T1HitWindows({},'QAB',[1,2,3])

    def test_gold_or_v4_alone_does_not_prove_critical(self):
        raw=dict(positive=[dict(xyxy=[100,200,250,240])],conflict=False)
        self.assertIsNone(critical_text_box_candidate(raw,dict(position=1),dict(present=None,box=None))['value'])
        self.assertIsNone(critical_text_box_candidate(dict(positive=[]),dict(position=1),dict(present=True,box=[100,200,130,33]))['value'])

    def test_text_wrong_spatial_box_NP_or_Extra_is_not_positive(self):
        raw=dict(positive=[dict(xyxy=[100,200,250,240])],conflict=False)
        self.assertIsNone(critical_text_box_candidate(raw,dict(position=1),dict(present=True,box=[700,200,130,33]))['value'])
        word=dict(present=True,box=[100,200,130,33])
        self.assertIsNone(critical_text_box_candidate(raw,dict(position=None),word)['value'])
        self.assertIsNone(critical_text_box_candidate(raw,dict(position=1,extra=True),word)['value'])
        raw['conflict']=True
        self.assertIsNone(critical_text_box_candidate(raw,dict(position=1),word)['value'])

    def test_no_popup_blue_normal_is_not_automatic_negative(self):
        t=self.track();p=self.packet();p['diagnostics']['t1']['damage']=dict(actual_critical_candidate=None,blue_noncritical_candidate=True)
        r=t.feed(p,1,attack_kind='ordinary');self.assertTrue(r['blue_normal_candidate'])
        self.assertIsNone(r['actual_critical']);self.assertEqual(t.result()['actual_critical'],[None]*3)

    def test_owner_projection_cannot_retimestap_or_rebind(self):
        clock=dict(host_id='h',boot_id='b',domain_id='d',source='linux.CLOCK_BOOTTIME',unit='ms')
        frame=dict(frame_id='f',sha256='a'*64,resolution=[1280,720],source='synthetic_test_double',
            capture_started=dict(clock,now_ms=10),consumer_readable=dict(clock,now_ms=11),device_session_id='dev',
            collector_generation=2,task_binding=dict(session_id='s'),runtime_event=dict(identity_generation=3,card_generation=4))
        c=dict(frame=dict(frame_id='f',sha256='a'*64,width=1280,height=720,evidence_kind='synthetic_test_double'),
            clock=dict(clock,captured_ms=10,published_ms=11),lifecycle=dict(device_session_id='dev',generation=2),
            binding=dict(session_id='s',identity_generation=3,card_generation=4))
        validate_owner_projection(frame,c)
        for section,key,value in [('clock','captured_ms',999),('clock','domain_id','wrong'),('binding','card_generation',5),('lifecycle','generation',9)]:
            bad=deepcopy(c);bad[section][key]=value
            with self.assertRaises(ValueError):validate_owner_projection(frame,bad)


if __name__=='__main__':unittest.main()
