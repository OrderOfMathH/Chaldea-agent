"""Only saved pixels and explicit offline fixtures. No owner/Store/model creation."""
from pathlib import Path
import json,hashlib,unittest
import numpy as np
from PIL import Image
from copy import deepcopy
APP=Path(__file__).resolve().parent;ROOT=APP.parents[1];OUT=None
PLAN=json.loads((APP/'plans/alice-max-t1-independent-test-20261029.json').read_text(encoding='utf8'))
SOURCE=APP/'evidence/t1_live01_20261105/run-04/frame-and-timing.json'
def dump(name,value):(OUT/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def source():return json.loads(SOURCE.read_text(encoding='utf8'))['frame']

class SavedPixels(unittest.TestCase):
    def test_visible_first_row_MLB_not_cropped_away(self):
        from support_fields03_v4 import SupportFields03
        report=SupportFields03().analyze(source()['original_path'],PLAN,list_generation='offline-run04')
        # Native ROI review confirms a star in BOTH rows. r3's assumption that
        # row2 was a negative is retained as a failed annotation, not a model FN.
        self.assertIs(report['support_rows'][0]['values'].get('mlb'),True)
        self.assertIs(report['support_rows'][1]['values'].get('mlb'),True)
        self.assertTrue(all(r['selectable'] is None and r['candidate_id'] is None for r in report['support_rows']))
        from current_t1_native03 import support_projection
        rows,value=support_projection(report,PLAN,frame_sha256=source()['sha256'],list_generation='offline-run04')
        self.assertEqual(rows[1]['unknown'],['craft_essence_id'])
        self.assertEqual(rows[1]['requirement_result'],'unknown')
        self.assertIn('skill3',rows[0]['mismatches']);self.assertIn('np_level',rows[0]['mismatches'])
        dump('run04-MLB-fixed',report)
        dump('run04-v4-projection',dict(rows=rows,value=value))
    def test_no_list_generation_stays_page_only(self):
        from support_fields03_v4 import SupportFields03
        from current_t1_native03 import support_projection
        r=SupportFields03().analyze(source()['original_path'],PLAN)
        rows,value=support_projection(r,PLAN,frame_sha256=source()['sha256'],list_generation=None)
        self.assertEqual(r['scene'],'support_list');self.assertIsNone(value)
        self.assertTrue(all(x['candidate_id'] is None and x['selectable'] is None for x in rows))
    def test_saved_B1_affected_same_row_path(self):
        from support_fields03_v4 import SupportFields03
        from current_t1_native03 import support_projection
        f=json.loads((APP/'evidence/b1_connection_repair_20261104/live-03/receipt.json').read_text(encoding='utf8'))['frame']
        r=SupportFields03().analyze(f['original_path'],PLAN,list_generation='offline-B1')
        rows,value=support_projection(r,PLAN,frame_sha256=f['sha256'],list_generation='offline-B1')
        self.assertEqual([x['fields']['np_level']['value'] for x in rows],[1,5])
        self.assertTrue(all(x['fields']['craft_essence_id']['value'] is None for x in rows))
        dump('B1-v4-replay',dict(report=r,rows=rows))
    def test_masked_row_does_not_borrow_other_row_MLB(self):
        from support_fields03_v4 import SupportFields03
        from PIL import ImageDraw
        im=Image.open(source()['original_path']).convert('RGB');ImageDraw.Draw(im).rectangle((350,1088,420,1148),fill=(0,0,0))
        p=OUT/'synthetic-row2-marker-occlusion.png';im.save(p)
        r=SupportFields03().analyze(p,PLAN,list_generation='synthetic-occlusion')
        self.assertIs(r['support_rows'][0]['values'].get('mlb'),True)
        self.assertIsNone(r['support_rows'][1]['values'].get('mlb'))
        self.assertNotIn('craft_essence_id',r['support_rows'][1]['values'])
        dump('synthetic-row2-occlusion',r)
    def test_raw_png_sidecar_same_original_pixels(self):
        f=source();p=Path(f['original_path']);side=json.loads(p.with_suffix('.json').read_text(encoding='utf8'))
        self.assertEqual(side['sha256'],sha(p));self.assertEqual(f['sha256'],sha(p))
        meta=f['capture_provenance'];raw=Path(meta['raw_original_path']).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),meta['raw_sha256'])
        rgb=np.frombuffer(raw,np.uint8).reshape(1440,2560,4)[::-1,:,:3].copy()
        self.assertTrue(np.array_equal(rgb,np.asarray(Image.open(p).convert('RGB'))))
        self.assertEqual(hashlib.sha256(rgb.tobytes()).hexdigest(),meta['decoded_RGB_sha256'])
        dump('original-source',dict(frame=f,sidecar_sha256=sha(p.with_suffix('.json')),raw_equals_png=True,
            historical_only=True,current_clock=None,accepted=False))
    def test_run04_existing_v3_support_replay(self):
        from support_navigation03_v3 import SupportNavigation03
        from current_t1_native03 import support_projection
        f=source();r=SupportNavigation03().analyze(f['original_path'],PLAN,list_generation='offline-run04-no-current-generation')
        # Remove the legacy file reader's wall clock from archival diagnostics.
        r['captured_ms']=None
        rows,value=support_projection(r,PLAN,frame_sha256=f['sha256'],list_generation=r['list_generation'])
        dump('run04-v3-support',dict(report=r,rows=rows,original_field_value=value,source_domain='archived_native_not_current'))
        self.assertEqual(r['scene'],'support_list');self.assertEqual(len(rows),2)
        self.assertTrue(all(x['candidate_id'] is None for x in rows))

class Components(unittest.TestCase):
    def test_saved_v4_packets_map_without_running_model_or_adding_clock(self):
        from t1_component_events03 import component_frame,event_fields
        from t1_event_evidence03 import get
        folder=APP/'evidence/alice_t1_vision03_20261029/run-05';rows=[]
        for stem in ('qab-1258','qab-1274'):
            p=json.loads((folder/(stem+'.json')).read_text(encoding='utf8'));f=p['frame']
            self.assertEqual(sha(f['path']),f['sha256'])
            pixel=dict(frame_id=f['frame_id'],frame_sha256=f['sha256'],size=[f['width'],f['height']],context=p['context'],
                domain='historical',values={},evidence={},clock=None,lifecycle=None)
            model=p['diagnostics']['t1']['damage']['raw']['weights_sha256']
            mapped=component_frame(p,pixel,expected_damage_sha256=model);rows.append(mapped)
            self.assertIsNone(mapped['clock']);self.assertIsNone(get(mapped,'attack.actor'));self.assertIsNone(get(mapped,'attack.ordinal'))
        self.assertEqual(get(rows[0],'attack.damage_class'),'critical')
        self.assertEqual(len(rows[0]['evidence']['attack.critical_text']['rois_original_xyxy']),1)
        self.assertIs(get(rows[1],'attack.noncritical_positive'),True)
        dump('saved-v4-component-mapping',rows)
        with self.assertRaisesRegex(ValueError,'no_archival_retimestamp'):
            event_fields(rows,{},[],before_boss=None,max_gap_ms=30,expected_damage_sha256=model)
    def test_component_frame_mismatch_and_model_conflict(self):
        from t1_component_events03 import component_frame
        p=json.loads((APP/'evidence/alice_t1_vision03_20261029/run-05/qab-1258.json').read_text(encoding='utf8'));f=p['frame']
        pixel=dict(frame_id=f['frame_id'],frame_sha256=f['sha256'],size=[f['width'],f['height']],context={},values={},evidence={})
        bad=deepcopy(pixel);bad['frame_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'pixels_differ'):component_frame(p,bad,expected_damage_sha256='9'*64)
        mapped=component_frame(p,pixel,expected_damage_sha256='0'*64)
        self.assertNotIn('attack.damage_class',mapped['values'])
        p['diagnostics']['t1']['damage']['legacy']['conflict']=True
        mapped=component_frame(p,pixel,expected_damage_sha256=p['diagnostics']['t1']['damage']['raw']['weights_sha256'])
        self.assertIn('conflicting_damage_classes',mapped['component_mapping']['reasons'])
    def test_original_events_normal_not_gold_and_first_break_separate(self):
        from test_t1_gap03 import EventTests,frame
        from t1_component_events03 import event_fields
        frames,operation,cards=EventTests().attack_fixture();operation['action']['group_id']='fixture-BAA'
        # Explicit fixture, NOT a new real native sample or accepted source.
        before=frame('boss-before',90,{'enemy.count':1,'enemy.binding_id':'fixture-boss','enemy.hp':100,'enemy.bar_index':0})
        last=frames[-1]
        for k,v in {'enemy.count':1,'enemy.binding_id':'fixture-boss','enemy.hp':99,'enemy.bar_index':1,'enemy.break_popup':True}.items():
            last['values'][k]=v;last['evidence'][k]=dict(frame_id=last['frame_id'],frame_sha256=last['frame_sha256'])
        frames[1]['values']['attack.critical_text']=None;frames[1]['values']['attack.damage_class']='normal'
        frames[1]['values']['attack.noncritical_positive']=True
        frames[1]['evidence']['attack.noncritical_positive']=dict(frame_id=frames[1]['frame_id'],frame_sha256=frames[1]['frame_sha256'])
        r=event_fields(frames,operation,cards,before_boss=before,max_gap_ms=30,expected_damage_sha256='9'*64)
        self.assertEqual(r['fields']['attack_result']['actual_critical'],[True,False,True]);self.assertIs(r['first_break'],True)
        self.assertIsNone(r['critical_observation']);self.assertFalse(r['accepted']);dump('synthetic-original-event-fields',r)
        from contract_v2 import ENVELOPE_V2
        from observation_contract import validate_shape
        for name,value in r['fields'].items():
            # Actual original field schema, not a new result format.
            schema=ENVELOPE_V2['properties']['fields']['properties'][name]
            validate_shape(dict(status='candidate',value=value,evidence=[],verified_by=None),schema)
        last['values']['enemy.break_popup']=None
        r=event_fields(frames,operation,cards,before_boss=before,max_gap_ms=30,expected_damage_sha256='9'*64)
        self.assertIsNone(r['first_break']);self.assertIs(r['attack']['extra_finished'],True)
        frames[0]['operation_id']='other';frames[0]['values']['attack.critical_text']=None
        r=event_fields(frames,operation,cards,before_boss=before,max_gap_ms=30,expected_damage_sha256='9'*64)
        self.assertIsNone(r['attack']['actual_critical'][0])
    def test_recovery_projection_missing_CD_HP_and_quest_not_filled(self):
        from test_t1_gap03 import frame
        from t1_component_events03 import recovery_frame,recovery_fields
        b=frame('recovery-before',100);a=frame('recovery-after',200);a['context'].update(identity_generation=3,card_generation=4)
        def envelope(p):
            result=dict(frame=dict(frame_id=p['frame_id'],sha256=p['frame_sha256']),binding=p['context'],fields={})
            for name,v in {'party_slots':{'member1':1,'member2':2,'member3':3},'hp':{'member1':10},'skills':{'original-id':{'cooldown':None}}}.items():
                result['fields'][name]=dict(status='candidate',value=v,evidence=[dict(frame_id=p['frame_id'],frame_sha256=p['frame_sha256'])])
            return result
        eb,ea=envelope(b),envelope(a);mapped=recovery_frame(eb,b)
        self.assertEqual(mapped['values']['party'],['member1','member2','member3']);self.assertNotIn('quest_identity',mapped['values'])
        r=recovery_fields(eb,b,ea,a,max_gap_ms=1000)
        self.assertIn('complete_hp',r['unknown']);self.assertIn('cooldowns',r['unknown']);self.assertFalse(r['resume_allowed'])
        dump('synthetic-recovery-field-mapping',r)
        ea['fields']['hp']['evidence'][0]['frame_id']='old'
        with self.assertRaisesRegex(ValueError,'same_original_frame'):recovery_frame(ea,a)

