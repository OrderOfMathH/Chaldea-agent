"""B4 delta. Saved native pixels and explicit synthetic contract doubles only."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json,unittest
from unittest.mock import patch
from PIL import Image
from current_t1_fields03 import CurrentT1Fields03,plan_actions,skill_action_fields,sha
from current_t1_native03 import support_projection
from support_policy import freeze_support
from observation_contract import validate_shape,ACCEPTED_VISUAL_SOURCES
from contract_v2 import ENVELOPE_V2
import current_t1_adapter03 as adapter
import test_current_t1_fields03 as base

APP=Path(__file__).resolve().parent
OUT=None
PLAN=json.loads((APP/'plans/alice-max-t1-independent-test-20261029.json').read_text(encoding='utf8'))
B1=APP/'evidence/b1_connection_repair_20261104/live-03/receipt.json'

def save(name,value):
    (OUT/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')

def support_report():
    conditions=freeze_support(PLAN)['conditions'];values={k:v['value'] for k,v in conditions.items() if v['mode']=='eq'}
    row=dict(row_id='r1',box=[24,200,1185,184],values=values,field_evidence_ids={},diagnostics={},skill_panel='owned')
    report=dict(frame_id='a'*64,frame_sha256='a'*64,original_size=[2560,1440],scene='support_list',
        policy_sha256=freeze_support(PLAN)['sha256'],list_generation='fixture:1',support_rows=[row],evidence={})
    for k,v in values.items():
        eid='test-'+k;row['field_evidence_ids'][k]=eid
        report['evidence'][eid]=dict(row_id='r1',field=k,value=v,frame_id='a'*64,list_generation='fixture:1',box=[30,210,40,20])
    return report

class NativeTests(unittest.TestCase):
    def test_resource_pin_and_optional_label_injection_refused(self):
        import current_t1_fields03 as fields
        folder=OUT/'pins-negative';folder.mkdir();source=folder/'source';source.write_bytes(b'fixture')
        optional=folder/'labels.json';manifest=folder/'manifest.json'
        meta=dict(dependencies=[dict(path=str(source),sha256=sha(source))],absent_dependencies=[str(optional)])
        manifest.write_text(json.dumps(meta),encoding='utf8')
        with patch.object(fields,'MANIFEST',manifest):
            fields.check_pins()
            source.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'dependency_changed'):fields.check_pins()
            source.write_bytes(b'fixture');optional.write_text('[]',encoding='utf8')
            with self.assertRaisesRegex(ValueError,'unreviewed_optional_asset'):fields.check_pins()

    def test_same_row_strict_values_normal_negative_unknown(self):
        source=support_report()
        rows,value=support_projection(source,PLAN,frame_sha256='a'*64,list_generation='fixture:1')
        self.assertEqual(rows[0]['requirement_result'],'pass')
        self.assertEqual(value['rows'][0]['values']['np_level'],5)
        self.assertIsNone(value['rows'][0]['selectable']);self.assertIsNone(value['rows'][0]['candidate_id'])
        for field in ('servant_id','np_level','skill1','skill2','skill3','craft_essence_id','mlb'):
            for change in ('row','frame','generation','ROI','conflict','missing'):
                with self.subTest(field=field,change=change):
                    report=deepcopy(source);row=report['support_rows'][0];e=report['evidence']['test-'+field]
                    if change=='row':e['row_id']='other'
                    elif change=='frame':e['frame_id']='b'*64
                    elif change=='generation':e['list_generation']='old'
                    elif change=='ROI':e['box']=[1,1,5,5]
                    elif change=='conflict':row['diagnostics'][field]={'conflict':True}
                    else:del report['evidence']['test-'+field]
                    r,v=support_projection(report,PLAN,frame_sha256='a'*64,list_generation='fixture:1')
                    self.assertIsNone(r[0]['fields'][field]['value']);self.assertNotIn(field,v['rows'][0]['values'])
        source['support_rows'][0]['skill_panel']='append'
        rows,_=support_projection(source,PLAN,frame_sha256='a'*64,list_generation='fixture:1')
        self.assertTrue(all(rows[0]['fields']['skill'+str(i)]['value'] is None for i in (1,2,3)))

    def test_support_plan_not_value_and_scope_not_synthesized(self):
        source=support_report();e=source['evidence']['test-np_level'];e['value']=1
        source['support_rows'][0]['values']['np_level']=1
        rows,_=support_projection(source,PLAN,frame_sha256='a'*64,list_generation='fixture:1')
        self.assertEqual(rows[0]['requirement_result'],'fail')
        for mode in ('hash','generation','duplicate'):
            r=deepcopy(source)
            if mode=='hash':r['frame_sha256']='c'*64
            if mode=='generation':r['list_generation']='old'
            if mode=='duplicate':r['support_rows'].append(deepcopy(r['support_rows'][0]))
            with self.assertRaises(ValueError):support_projection(r,PLAN,frame_sha256='a'*64,list_generation='fixture:1')
        source['scene']='unknown'
        self.assertIsNone(support_projection(source,PLAN,frame_sha256='a'*64,list_generation='fixture:1')[1])

    def test_twelve_original_actions_including_recovery_no_ready_fill(self):
        actions=plan_actions(PLAN);self.assertEqual(len(actions),12)
        rows=[dict(front_slot=p,skill_slot=s,available=False,cooldown=6) for p in (1,2,3) for s in (1,2,3)]
        party={'member'+str(i):i for i in range(1,7)}
        before=skill_action_fields(rows,party,actions)
        party.update(member1=6,member6=1);after=skill_action_fields(rows,party,actions)
        self.assertEqual(set(before)|set(after),{a['action_id'] for a in actions if a['kind']=='skill'})
        for a in PLAN['turns'][0]['sl_actions']:
            self.assertIn(a['action_id'],after)
            self.assertIsNone(after[a['action_id']]['target_semantics_confirmed'])
        self.assertEqual(skill_action_fields(rows,{},actions),{})
        bad=deepcopy(PLAN);bad['turns'][0]['sl_actions'][0]['action_id']=actions[0]['action_id']
        with self.assertRaises(ValueError):plan_actions(bad)

    def test_real_native_support_produce_recompute_original_consumer(self):
        r,f,s,h,clock=base.fixture(OUT/'saved-support-contract')
        path=Path(json.loads(B1.read_text(encoding='utf8'))['frame']['original_path'])
        image=Path(f['original_path']);image.write_bytes(path.read_bytes())
        f['sha256']=h['frame']['sha256']=sha(image);r._fixture_current_frame=deepcopy(f)
        s['handoff']['plan']=deepcopy(PLAN)
        r.task_binding={k:s[k] for k in ('session_id','quest_attempt_id')}
        r.entry_session=SimpleNamespace(state=dict(context=dict(run_id=s['session_id'],quest_attempt_id=s['quest_attempt_id']),
            vision_list_generation='entry:explicit-synthetic-replay'))
        with CurrentT1Fields03() as reader, patch.object(adapter,'_require_owned',lambda r:None), \
                patch.object(adapter,'_source',lambda *a:{'kind':'historical_pixels_synthetic_owner_header_only'}):
            result=adapter.publish_owned(r,f,reader,capture=h,stage='support')
            env=result['envelope'];validate_shape(env,ENVELOPE_V2)
            self.assertEqual(env['fields']['scene']['value'],'support_list')
            self.assertTrue(env['fields']['support_list']['value']['rows'])
            self.assertTrue(adapter.verify_owned(r,f,reader,env,capture=h,stage='support')['recomputed'])
            from monitor_reader import read_monitor
            review=read_monitor(r.bridge.monitor_directory,h['binding'],s['collector_binding']['identity'],now=clock,
                required_fields=['support_list'])
            self.assertFalse(review['verified_for_execution']);self.assertEqual(ACCEPTED_VISUAL_SOURCES,{})
            save('saved-support',result['packet']);save('saved-support-monitor-review',review)
            self.assertIsNone(result['packet']['current_clock'])
            unbound=reader.analyze(image,frame_id='saved-no-generation',stage='support',roster=PLAN['party'],context={},plan=PLAN)
            self.assertEqual(unbound['fields']['scene']['value'],'support_list')
            self.assertIsNone(unbound['fields']['support_list']['value'])
            self.assertTrue(unbound['diagnostics']['support_fields'])
            save('saved-support-no-generation',unbound)
            for row in env['fields']['support_list']['value']['rows']:self.assertIsNone(row['selectable'])
            changed=deepcopy(env);changed['fields']['support_list']['value']['rows'][0]['values']['np_level']=99
            with self.assertRaises(ValueError):adapter.verify_owned(r,f,reader,changed,capture=h,stage='support')

    def test_support_generation_changes_during_pixels_rejected(self):
        r,f,s,h,clock=base.fixture(OUT/'mid-support')
        r.task_binding={k:s[k] for k in ('session_id','quest_attempt_id')}
        r.entry_session=SimpleNamespace(state=dict(context=dict(run_id=s['session_id'],quest_attempt_id=s['quest_attempt_id']),
            vision_list_generation='entry:fixture-before'))
        def changed(reader,*args,**kw):
            r.entry_session.state['vision_list_generation']='entry:fixture-after'
            return base.synthetic_analyze(reader,*args,**kw)
        with CurrentT1Fields03() as reader, patch.object(adapter,'_require_owned',lambda r:None), \
                patch.object(adapter,'_source',lambda *a:{}),patch.object(CurrentT1Fields03,'analyze',changed):
            with self.assertRaisesRegex(ValueError,'entry_list_generation_changed'):
                adapter.produce_owned(r,f,reader,capture=h,stage='support')

    def test_saved_team_master_surface_and_wrong_stage_unknowns(self):
        meta=json.loads((APP/'recognition/team_master_surface03_v1/manifest.json').read_text(encoding='utf8'))
        path=Path(meta['source_path'])
        with CurrentT1Fields03() as reader:
            team=reader.analyze(path,frame_id='historical-team',stage='team',roster=PLAN['party'],context={})
            self.assertIsNotNone(team['fields']['party_slots']['value'])
            self.assertIsNone(team['fields']['mystic_code']['value'])
            self.assertEqual(team['diagnostics']['master_surface']['anonymous_artwork']['status'],'candidate')
            save('saved-team-master',team)
            for stage in ('support','master_detail','target','swap','result','recovery'):
                packet=reader.analyze(path,frame_id='wrong-page:'+stage,stage=stage,roster=PLAN['party'],context={},
                    plan=PLAN,list_generation=None,actions=plan_actions(PLAN))
                for field in ('mystic_code','selected_members','selected_entities','attack_result','hp','np','effects','target_effects'):
                    self.assertIsNone(packet['fields'][field]['value'])
                if stage=='support':self.assertIsNone(packet['fields']['support_list']['value'])
                if stage=='recovery':self.assertFalse(packet['diagnostics']['recovery']['resume_allowed'])
                save('negative-'+stage,packet)

    def test_native_required_no_stretch_and_no_missing_generation_fill(self):
        path=OUT/'blank.png';Image.new('RGB',(2560,1440)).save(path)
        with CurrentT1Fields03() as reader:
            p=reader.analyze(path,frame_id='synthetic-blank',stage='support',roster=PLAN['party'],context={},plan=PLAN)
            self.assertIsNone(p['fields']['support_list']['value']);self.assertIsNone(p['fields']['scene']['value'])
            with self.assertRaises(ValueError):reader.analyze(path,frame_id='x',stage='support',roster=PLAN['party'],context={})
            Image.new('RGB',(2880,2160)).save(path)
            for stage in ('support','recovery','result'):
                p=reader.analyze(path,frame_id='old-4x3',stage=stage,roster=PLAN['party'],context={},plan=PLAN)
                self.assertEqual(p['status'],'unsupported');self.assertTrue(all(f['value'] is None for f in p['fields'].values()))

