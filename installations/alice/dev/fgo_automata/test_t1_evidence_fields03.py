from copy import deepcopy
from pathlib import Path
import json,unittest
from PIL import Image,ImageDraw
from t1_evidence_fields03 import evidence_fields,archival_coverage,support_pair
from support_fields03_v4 import SupportFields03
from current_t1_native03 import support_projection
APP=Path(__file__).resolve().parent;OUT=None
PLAN=json.loads((APP/'plans/alice-max-t1-independent-test-20261029.json').read_bytes())
SOURCE=json.loads((APP/'evidence/t1_live01_20261105/run-04/frame-and-timing.json').read_bytes())['frame']
def save(n,x):(OUT/(n+'.json')).write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')

class Fields(unittest.TestCase):
    def test_actual_CE_same_row_projection(self):
        r=SupportFields03().analyze(SOURCE['original_path'],PLAN,list_generation='offline-R04')
        rows,v=support_projection(r,PLAN,frame_sha256=SOURCE['sha256'],list_generation='offline-R04')
        self.assertEqual(rows[1]['requirement_result'],'pass')
        self.assertEqual(rows[1]['fields']['craft_essence_id']['value'],9402100)
        self.assertIsNone(rows[0]['fields']['craft_essence_id']['value'])
        self.assertTrue(all(x['selectable'] is None for x in v['rows']))
        save('R04-CE',dict(report=r,rows=rows,value=v))
    def test_real_B1_and_masked_CE_no_fallback(self):
        b=json.loads((APP/'evidence/b1_connection_repair_20261104/live-03/receipt.json').read_bytes())['frame']
        r=SupportFields03().analyze(b['original_path'],PLAN,list_generation='offline-B1')
        save('B1-CE',r)
        im=Image.open(SOURCE['original_path']).convert('RGB');ImageDraw.Draw(im).rectangle((68,1052,448,1154),fill='black')
        p=OUT/'synthetic-hidden-CE.png';im.save(p)
        x=SupportFields03().analyze(p,PLAN,list_generation='synthetic')
        self.assertNotIn('craft_essence_id',x['support_rows'][1]['values'])
        self.assertNotIn('mlb',x['support_rows'][1]['values'])
        save('synthetic-hidden-CE',x)
    def test_pair_full_row_scope_and_no_click_success(self):
        from test_t1_gap03 import frame
        r=SupportFields03().analyze(SOURCE['original_path'],PLAN,list_generation='synthetic-pair')
        a,b=frame('a',1),frame('b',10)
        def f(p):return dict(frame_id=p['frame_id'],sha256=SOURCE['sha256'],clock=p['clock'],lifecycle=p['lifecycle'],binding=p['context'])
        a,b=f(a),f(b)
        def run():return support_pair(r,SOURCE['original_path'],r,SOURCE['original_path'],before_frame=a,after_frame=b,max_gap_ms=20)
        x=run();self.assertEqual(len(x['support_tracks']['rows']),2);self.assertIsNone(x['selectable']);self.assertIsNone(x['borrow_success'])
        save('synthetic-pair',x)
        b['binding']['session_id']='other';self.assertIsNone(run()['support_tracks'])
        b['binding']=a['binding'];b['frame_id']='a';self.assertIn('same_frame_not_temporal_evidence',run()['reasons'])
        b['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'wrong_original_pixels'):run()
    def test_effect_content_separate_and_hidden_rear_not_zero(self):
        from test_t1_gap03 import frame
        vals={'ally.1.atlas_id':505500,'ally.1.hp':100,'buffs.complete':True,'ally.1.buffs':['special-defense']}
        a=frame('a',1,vals);b=frame('b',2,vals)
        x=evidence_fields(a,PLAN['party']);self.assertIsNone(x['recovery']['effects'][0]['content'])
        self.assertEqual(x['recovery']['hidden_slots'],[4,5,6]);self.assertIsNone(x['boss']['remaining_bars']['value'])
        for p in (a,b):
            p['values']['ally.1.buff_facts']=[dict(buff_id=123,stacks=1,turns=2)]
            p['evidence']['ally.1.buff_facts']=dict(frame_id=p['frame_id'],frame_sha256=p['frame_sha256'])
        aa,bb=evidence_fields(a,PLAN['party']),evidence_fields(b,PLAN['party'])
        self.assertEqual(aa['recovery']['effects'][0]['content'],bb['recovery']['effects'][0]['content'])
        self.assertNotEqual(aa['recovery']['effects'][0]['provenance'],bb['recovery']['effects'][0]['provenance'])
        b['values']['ally.1.buff_facts'][0]['turns']=1
        self.assertNotEqual(aa['recovery']['effects'][0]['content'],evidence_fields(b,PLAN['party'])['recovery']['effects'][0]['content'])
        save('synthetic-effects',dict(before=aa,after=evidence_fields(b,PLAN['party'])))
    def test_no_bar_index_rename_or_fusion_and_wrong_frame(self):
        from test_t1_gap03 import frame
        p=frame('p',1,{'enemy.bar_index':1,'attack.damage_class':'normal','attack.ordinal':2})
        x=evidence_fields(p,PLAN['party']);self.assertIsNone(x['boss']['remaining_bars']['value'])
        self.assertIsNone(x['hit']['fusion_confidence']);self.assertIsNone(x['hit']['negative_validation_id'])
        p['evidence']['attack.ordinal']['frame_id']='wrong'
        self.assertIsNone(evidence_fields(p,PLAN['party'])['hit']['position']['value'])
    def test_archive_gap_and_no_PTS_retimestamp(self):
        ss=[dict(source_sha256='a'*64,family='synthetic',frame_index=i,pts_ms=i*20,damage_region_visible=True) for i in (10,11,12)]
        r=archival_coverage(ss,start_index=10,end_index=12,fps=50);self.assertTrue(r['complete']);self.assertFalse(r['live_policy'])
        self.assertIsNone(archival_coverage(ss[::2],start_index=10,end_index=12,fps=50)['complete'])
        ss[1]['damage_region_visible']=False;self.assertTrue(archival_coverage(ss,start_index=10,end_index=12,fps=50)['occluded'])
        ss[1]['pts_ms']=None;self.assertIsNone(archival_coverage(ss,start_index=10,end_index=12,fps=50)['complete'])
        save('synthetic-coverage',r)
    def test_current_producer_recompute_diagnostics_and_MC_unknown(self):
        from current_t1_fields03 import CurrentT1Fields03
        reader=CurrentT1Fields03(damage=False)
        kw=dict(frame_id=SOURCE['sha256'],stage='support',context={},roster=PLAN['party'],plan=PLAN,list_generation='offline-R04')
        a=reader.analyze(SOURCE['original_path'],**kw);b=reader.analyze(SOURCE['original_path'],**kw)
        self.assertEqual(a['fields'],b['fields']);self.assertIn('evidence_fields03',a['diagnostics'])
        kw['stage']='master_detail';m=reader.analyze(SOURCE['original_path'],**kw)
        self.assertEqual(m['fields']['mystic_code']['status'],'unknown')
        save('producer-recompute',dict(support=a,MC_wrong_page=m))
