"""01 integration checks; run only behind tools/verify_field_integration01.py."""
import json,threading,unittest
from pathlib import Path
from types import SimpleNamespace
from copy import deepcopy
from unittest.mock import patch

APP=Path(__file__).parent;OUT=None

class IntegrationTests(unittest.TestCase):
    def test_publisher_constructs_final_support_reader(self):
        from current_t1_fields03 import CurrentT1Fields03
        from support_fields03_v4 import SupportFields03
        with CurrentT1Fields03() as r:self.assertIs(type(r._reader('support')),SupportFields03)

    def test_native_loader_constructs_same_final_reader(self):
        from owned_task_loop import load_native_support
        from support_fields03_v4 import SupportFields03
        _,reader,pins=load_native_support()
        self.assertIs(type(reader),SupportFields03)

    def test_master_return_is_a_formal_leaf(self):
        from execution_trial import TEAM_EDIT_LEAVES
        from reentry_native import SCENES
        self.assertIn('team_return_master_equipment',TEAM_EDIT_LEAVES)
        self.assertEqual(SCENES['team_return_master_equipment'],'team_master_equipment_details')

    def test_event_join_installed_at_producer(self):
        import current_t1_adapter03
        self.assertTrue(callable(getattr(current_t1_adapter03,'join_owned_events',None)))



def dump(name,value):
    (OUT/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')

class PixelsAndEntryPoints(unittest.TestCase):
    def test_both_support_readers_real_saved_png_exact_recompute_and_unknown(self):
        from test_t1_field_closeout03 import source,PLAN
        from current_t1_fields03 import CurrentT1Fields03
        from owned_task_loop import load_native_support
        from support_policy import freeze_support,match_support
        path=source()['original_path'];_,native,pins=load_native_support()
        with CurrentT1Fields03() as reader:
            a=reader.analyze(path,frame_id='historical-run04-not-current',stage='support',
                roster=PLAN['party'],context={},plan=PLAN,list_generation='archival-diagnostic')
            b=native.analyze(path,PLAN,list_generation='archival-diagnostic')
            repeat=reader.analyze(path,frame_id='historical-run04-not-current',stage='support',
                roster=PLAN['party'],context={},plan=PLAN,list_generation='archival-diagnostic')
        self.assertEqual(a['fields'],repeat['fields'])
        rows=a['fields']['support_list']['value']['rows']
        self.assertEqual(rows[1]['values'],b['support_rows'][1]['values'])
        self.assertTrue(rows[1]['values']['mlb']);self.assertNotIn('craft_essence_id',rows[1]['values'])
        self.assertTrue(all(r['candidate_id'] is None and r['selectable'] is None for r in rows))
        self.assertNotEqual(match_support(freeze_support(PLAN),rows[1])['status'],'match')
        self.assertEqual(b['elapsed_scope'],'complete_support_wrapper_including_second_decode')
        dump('saved-run04-dual-entrance',dict(publisher=a,native=b,current_frame=False,native_acceptance=False,pins=pins))

    def test_native_exact_types_do_not_accept_old_reader_or_subclass(self):
        import support_native_projection03_v2 as v2,support_native_overlap01 as ov
        from support_navigation03_v3 import SupportNavigation03,sha
        from support_fields03_v4 import SupportFields03
        class Other(SupportFields03):pass
        runtime=SimpleNamespace(session=SimpleNamespace(mutex=threading.RLock()),validate_frame=lambda f:b'',
            _check=lambda:{},mode='production')
        with patch('execution_trial.check'):
            for module in (v2,ov):
                for reader in (SupportNavigation03(),Other()):
                    with self.assertRaisesRegex(ValueError,'fixed_support_pixel_reader'):
                        module.project_native_support(runtime,{},reader,expected_code_sha256=sha(module.__file__),expected_assets_sha256='')

class TemporalIntegration(unittest.TestCase):
    def attack(self):
        from test_t1_gap03 import EventTests,frame
        frames,op,cards=EventTests().attack_fixture();op['action']['group_id']='fixture-BAA'
        before=frame('boss-before',90,{'enemy.count':1,'enemy.binding_id':'boss','enemy.hp':100,'enemy.bar_index':0})
        for f in frames:
            f['operation_id']=op['operation_id']
            self.leaves(f,{'enemy.count':1,'enemy.binding_id':'boss','enemy.hp':90,'enemy.bar_index':1})
        self.leaves(frames[2],{'enemy.break_popup':True})
        return frames,op,cards,before
    def leaves(self,f,values):
        f['values'].update(values)
        for k in values:f['evidence'][k]=dict(frame_id=f['frame_id'],frame_sha256=f['frame_sha256'],model_sha256='9'*64)
    def result(self,frames,op,cards,before):
        from current_t1_events01 import attack_candidates
        return attack_candidates(frames,op,cards,before=before,max_gap_ms=30,model='9'*64)
    def test_Break_before_last_keeps_positive_and_independent_criticals(self):
        f,o,c,b=self.attack();r=self.result(f,o,c,b)
        self.assertEqual(r['attack']['actual_critical'],[True]*3);self.assertIs(r['first_break'],True)
        self.assertEqual(r['break_evidence_frames'],['hit3']);self.assertIs(r['fields']['enemy']['break_observed'],True)
        self.assertIsNone(r['critical_observation']);self.assertFalse(r['accepted'])
        f[2]['values']['enemy.break_popup']=None;r=self.result(f,o,c,b)
        self.assertIsNone(r['first_break']);self.assertEqual(r['attack']['actual_critical'],[True]*3)
        dump('synthetic-early-break',r)
    def test_wrong_owner_frame_model_entity_operation_and_missing_end_abstain(self):
        for kind in ('owner','model','operation','entity','end','boss'):
            f,o,c,b=self.attack()
            if kind=='owner':f[1]['lifecycle']['device_session_id']='other'
            if kind=='model':f[1]['evidence']['attack.damage_class']['model_sha256']='0'*64
            if kind=='operation':o['operation_id']='wrong'
            if kind=='entity':c[1]['entity_id']=c[0]['entity_id']
            if kind=='end':f[-1]['values']['extra.complete']=None
            if kind=='boss':f[2]['values']['enemy.binding_id']='other'
            r=self.result(f,o,c,b)
            if kind in ('owner','model','operation','entity'):self.assertIsNone(r['attack']['actual_critical'][1],kind)
            if kind=='end':self.assertIsNone(r['attack']['extra_finished'])
            if kind=='boss':self.assertIsNone(r['first_break'])
    def test_accepted_result_without_close_evidence_stops_before_feed(self):
        from execution_native_v2 import adapt_verified_projection
        from owned_t1_recovery_loop import consume
        f,o,c,b=self.attack();o['status']='returned';result=self.result(f,o,c,b)['fields'];result['attack_result']['actual_critical'][1]=False
        native=adapt_verified_projection(dict(frame_id='current',field_evidence={k:'current' for k in result},**result),o)
        self.assertEqual(native['result_conversion']['status'],'blocked');self.assertNotIn('critical_observation',native)
        runtime=SimpleNamespace(_check=lambda:dict(t1_recovery={'attack_id':o['operation_id']}),
            bridge=SimpleNamespace(get_operation=lambda _:o),feed_t1_recovery=lambda *a:self.fail('must not feed'))
        with self.assertRaisesRegex(ValueError,'local_failure_observation_conversion_blocked'):consume(runtime,native)

class PublicMasterReturn(unittest.TestCase):
    def setUp(self):
        from test_entry_reconcile01 import EntryReconcileTests
        from owned_team_loop import bind_team_event
        self.x=EntryReconcileTests();self.x.setUp();self.addCleanup(self.x.doCleanups)
        def install(runtime,grants):
            a=deepcopy(grants['trial']);a.update(max_inputs=2,leaf_limits={'team_open_master_equipment':1,'team_return_master_equipment':1},stop_at={'kind':'scope_success'})
            runtime.authorize_trial(a);bind_team_event(runtime,'team_confirmation')
        with patch('owned_team_loop.install',side_effect=install):
            self.r,self.initial=self.x.team_runtime('team_open_master_equipment')
        self.f=self.x.f
    def frame(self,scene,control=False,code=True):
        self.f.c.ms+=10
        changes=dict(quest_identity=self.f.plan['quest_reentry']['quest_identity'],region='JP')
        if code:changes['mystic_code']=dict(id=210,level=10)
        f=self.f.frame(scene=scene,changes=changes)
        if code:f.setdefault('field_evidence',{})['mystic_code']=f['frame_id']
        if control:f['controls']=[dict(role='team_return_master_equipment',frame_id=f['frame_id'],rect=[10,20,30,40],
            evidence_id='SYNTHETIC-return',enabled=True,binding=dict(quest_identity=changes['quest_identity'],
            party_generation=self.r._state()['party_generation'],quest_attempt_id=self.r.task_binding['quest_attempt_id']))]
        return f
    def opened(self):
        a=self.r.prepare_team(self.initial,'team_open_master_equipment')['action'];self.r.dispatch_entry(a['action_id'])
        self.r.observe_entry(self.frame('team_master_equipment_details'))
        self.assertEqual(self.r.entry_session.state['phase'],'team_preparation')
    def test_public_host_return_effect_once_no_auto_enter(self):
        from owned_task_loop import consume_native
        self.opened();before=self.r._state();n=sum('tap' in a for a in self.f.fake.calls)
        result=consume_native(self.r,self.frame('team_master_equipment_details',True))
        self.assertEqual(result['stage'],'master_return');action=self.r.entry_session.state['pending']['action_id']
        self.assertEqual(sum('tap' in a for a in self.f.fake.calls),n+1)
        post=self.frame('team_confirmation');r=self.r.observe_entry(post)
        self.assertEqual(r['phase'],'team');self.assertIsNone(r['action'])
        self.assertEqual(self.r._state()['cursor'],before['cursor']);self.assertEqual(self.r._state()['used_actions'],before['used_actions'])
        self.assertFalse(any(self.r._state()['supervised_trial']['costs_used'].values()))
        with self.assertRaises(Exception):self.r.dispatch_entry(action)
        self.assertEqual(sum('tap' in a for a in self.f.fake.calls),n+1)
        events=[json.loads(s) for s in (self.r.entry_session.directory/'events.jsonl').read_text(encoding='utf8').splitlines()]
        receipt=next(e['receipt'] for e in events if e.get('event')=='dispatch_returned_effect_unverified' and e.get('action_id')==action)
        self.assertIsInstance(receipt['returned_ms'],(int,float));dump('synthetic-public-master-return',dict(result=r,receipt=receipt,real_inputs=0,return_fixture_inputs=1))
    def test_unknown_control_or_detail_and_STOP_no_dispatch(self):
        self.opened();n=sum('tap' in a for a in self.f.fake.calls)
        for control,code in ((False,True),(True,False)):
            with self.assertRaises(Exception):self.r.prepare_team(self.frame('team_master_equipment_details',control,code),'team_return_master_equipment')
        self.r.stop()
        with self.assertRaises(Exception):self.r.prepare_team(self.frame('team_master_equipment_details',True),'team_return_master_equipment')
        self.assertEqual(sum('tap' in a for a in self.f.fake.calls),n)
    def test_wrong_return_effect_keeps_pending(self):
        self.opened();a=self.r.prepare_team(self.frame('team_master_equipment_details',True),'team_return_master_equipment')['action']
        self.r.dispatch_entry(a['action_id']);p=self.frame('team_confirmation');p['mystic_code']['id']=100
        result=self.r.observe_entry(p)
        self.assertEqual(result['phase'],'paused');self.assertIn('unknown_or_changed',result['reason'])
        self.assertEqual(self.r.entry_session.state['pending']['action_id'],a['action_id'])


class ProducerHistory(unittest.TestCase):
    def setUp(self):
        import sqlite3
        import current_t1_adapter03 as adapter
        from current_t1_fields03 import CurrentT1Fields03,sha
        from test_current_t1_fields03 import fixture,synthetic_analyze
        self.adapter=adapter;self.r,self.f,self.s,self.h,self.clock=fixture(OUT/self._testMethodName)
        self.r.session.lease=SimpleNamespace(owner={'fixture_owner':'one'})
        dbpath=OUT/self._testMethodName/'fixture.sqlite'
        self.r.bridge.store=SimpleNamespace(connect=lambda:sqlite3.connect(dbpath))
        with self.r.bridge.store.connect() as db:db.execute('CREATE TABLE events(seq INTEGER PRIMARY KEY,body TEXT)')
        f,o,c,b=TemporalIntegration().attack();self.op=o;self.s['pending_operation']=o['operation_id']
        self.s['t1_recovery']={'policy':{'max_gap_ms':30}};self.r.bridge.get_operation=lambda oid:deepcopy(o)
        o['pre_observation']={'frame_id':b['frame_id']};o['context']=dict(self.h['binding']);o['context']['party_generation']=o['context'].pop('identity_generation')
        o['status']='returned'
        for step in o['native_steps']:
            step['dispatched_ms']+=1000;step['returned_ms']+=1000
        self.h['lifecycle']['heartbeat_ms']=1300
        self.samples=[]
        for pixel in [b]+f:
            pixel['context']=deepcopy(self.h['binding']);pixel['clock'].update(captured_ms=pixel['clock']['captured_ms']+1000,
                published_ms=pixel['clock']['captured_ms']+1005,unix_ms=0)
            pixel['lifecycle']=deepcopy(self.h['lifecycle']);pixel['frame_sha256']=self.f['sha256']
            for e in pixel['evidence'].values():e['frame_sha256']=self.f['sha256']
            self.samples.append(pixel)
        self.current=self.samples[-1];self.f['frame_id']=self.current['frame_id']
        self.f['capture_started']['now_ms']=self.current['clock']['captured_ms'];self.f['consumer_readable']['now_ms']=self.current['clock']['published_ms']
        self.r._fixture_current_frame=deepcopy(self.f);self.clock['now_ms']=1300
        self.h['clock']=deepcopy(self.current['clock']);self.h['frame'].update(frame_id=self.f['frame_id'],sequence=10,relative_path=self.f['frame_id']+'.png')
        self.reader=CurrentT1Fields03();self.addCleanup(self.reader.close)
        def analyze(reader,path,**kwargs):
            p=synthetic_analyze(reader,path,**kwargs);p['stage']=kwargs['stage'];p['diagnostics']['calibrated_pixel']=deepcopy(self.current);return p
        for p in (patch.object(adapter,'_require_owned',lambda r:None),patch.object(adapter,'_source',lambda *a:{'fixture_source':'no_device'}),
                  patch.object(CurrentT1Fields03,'analyze',analyze)):
            p.start();self.addCleanup(p.stop)
        self.records=[]
        for pixel in self.samples[:-1]:
            packet=synthetic_analyze(self.reader,self.f['original_path'],frame_id=pixel['frame_id'],stage='result',roster=[],context=pixel['context'])
            packet['diagnostics']['calibrated_pixel']=pixel
            e=dict(deepcopy(self.h),fields=packet['fields']);e['clock']=pixel['clock'];e['lifecycle']=pixel['lifecycle'];e['frame'].update(frame_id=pixel['frame_id'],relative_path=pixel['frame_id']+'.png')
            (Path(self.r.bridge.monitor_directory)/e['frame']['relative_path']).write_bytes(Path(self.f['original_path']).read_bytes())
            record=dict(event='current_T1_candidate_published',owner=self.r.session.lease.owner,candidate_packet=packet,
                candidate_envelope=e,source_proof={'fixture_source':'explicit_synthetic_no_device'})
            self.records.append(record)
        self.save()
    def save(self):
        with self.r.bridge.store.connect() as db:
            db.execute('DELETE FROM events')
            db.executemany('INSERT INTO events(body) VALUES (?)',[(json.dumps(r),) for r in self.records])
    def test_public_producer_verifier_uses_original_journal_and_rejects_tamper(self):
        out=self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='result')
        # Fixture model is not the pinned production model: no critical promotion.
        self.assertEqual(out['envelope']['fields']['attack_result']['value']['actual_critical'],[None]*3)
        self.assertIs(out['envelope']['fields']['enemy']['value']['break_observed'],True)
        self.assertFalse(self.adapter.verify_owned(self.r,self.f,self.reader,out['envelope'],capture=self.h,stage='result')['accepted'])
        from monitor_reader import read_monitor
        from entity_binding import bind_entities
        self.adapter.publish_owned(self.r,self.f,self.reader,capture=self.h,stage='result')
        review=read_monitor(self.r.bridge.monitor_directory,self.h['binding'],self.s['collector_binding']['identity'],
            now=self.clock,required_fields=['attack_result','enemy'])
        self.assertFalse(review['verified_for_execution']);self.assertIsNone(bind_entities(out['envelope'],review)['cards'])
        dump('synthetic-public-producer-journal',out)
        self.records[0]['candidate_packet']['diagnostics']['calibrated_pixel']['clock']=dict(
            self.records[0]['candidate_packet']['diagnostics']['calibrated_pixel']['clock'],captured_ms=1)
        self.save()
        with self.assertRaisesRegex(ValueError,'history_clock_changed'):
            self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='result')
    def test_no_operation_or_wrong_owner_history_does_not_fill_result(self):
        self.s.pop('pending_operation')
        r=self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='result')
        self.assertIn('original_pending_operation_missing',r['packet']['diagnostics']['owned_events']['reasons'])
        self.s['pending_operation']=self.op['operation_id']
        for r in self.records:r['owner']={'different_owner':'other'}
        self.save();r=self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='result')
        self.assertIsNone(r['envelope']['fields']['attack_result']['value'])
    def test_master_control_public_projection_requires_whole_current_button(self):
        self.r.entry_session=SimpleNamespace(state={'contract':{'settings':{'quest_identity':'explicit-fixture-route'}}})
        TemporalIntegration().leaves(self.current,{'scene':'team_master_equipment_details','master.id':210,
            'master.level':10,'master.equipped':True,'master.return.control':True})
        self.current['evidence']['master.return.control']['roi_original_xyxy']=[10,20,30,40]
        out=self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='master_detail')
        controls=out['envelope']['fields']['controls']['value']
        self.assertEqual([c['role'] for c in controls],['team_return_master_equipment'])
        self.assertEqual(controls[0]['binding']['party_generation'],self.h['binding']['identity_generation'])
        self.current['evidence']['master.return.control']['frame_id']='old'
        out=self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='master_detail')
        self.assertFalse(any(c['role']=='team_return_master_equipment' for c in out['envelope']['fields']['controls']['value'] or []))
        self.assertIn('calibrated_master_return_control_or_entry_binding_missing',out['packet']['diagnostics']['owned_events']['reasons'])

    def test_master_joint_public_producer_receipt_and_missing_return(self):
        # Explicit ORIGINAL receipt-shaped fixture, not a real dispatch or registry.
        before=self.records[0]['candidate_packet']['diagnostics']['calibrated_pixel']
        TemporalIntegration().leaves(before,{'master.id':210,'master.level':10,'master.equipped':True})
        TemporalIntegration().leaves(self.current,{'master.id':210,'scene':'team_confirmation'})
        self.s.pop('pending_operation');context=before['context']
        directory=OUT/self._testMethodName/'entry';directory.mkdir()
        pending=dict(kind='team_return_master_equipment',dispatch_state='awaiting_effect',frame_id=before['frame_id'],
            action_id='synthetic-return',dispatch_ms=1100,context=dict(run_id=context['session_id'],
            quest_attempt_id=context['quest_attempt_id'],identity_generation=context['identity_generation']))
        receipt=dict(actual_device_dispatch=True,evidence_kind='explicit_offline_receipt_fixture',returned_ms=1110,
            clock_domain={k:before['clock'][k] for k in ('host_id','boot_id','domain_id','source','unit')})
        self.r.entry_session=SimpleNamespace(state={'pending':pending},directory=directory)
        log=directory/'events.jsonl';log.write_text(json.dumps(dict(event='dispatch_returned_effect_unverified',action_id=pending['action_id'],receipt=receipt))+'\n',encoding='utf8')
        self.save()
        out=self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='team')
        self.assertEqual(out['envelope']['fields']['mystic_code']['value']['id'],210)
        self.assertEqual(out['envelope']['fields']['mystic_code']['status'],'candidate')
        self.assertFalse(self.adapter.verify_owned(self.r,self.f,self.reader,out['envelope'],capture=self.h,stage='team')['accepted'])
        log.write_text('',encoding='utf8')
        out=self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='team')
        self.assertIsNone(out['envelope']['fields']['mystic_code']['value'])
        self.assertIn('original_master_return_receipt_missing_or_ambiguous',out['packet']['diagnostics']['owned_events']['master_return']['reasons'])
    def test_recovery_public_join_keeps_missing_fields_and_progress_unknown(self):
        self.op['action']['kind']='restore';self.s['t1_recovery']['attack_id']=self.op['operation_id']
        self.s['t1_recovery'].update(checkpoint={'frame_id':'boss-before'},frame={'frame_id':'boss-before'})
        out=self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='recovery')
        review=out['packet']['diagnostics']['owned_events']['recovery_review']
        self.assertIn('quest_identity',review['unknown']);self.assertIn('hp',review['unknown']);self.assertIn('complete_party_shape',review['unknown'])
        self.assertIsNone(review['used_actions']);self.assertIsNone(review['cursor']);self.assertFalse(review['resume_allowed'])
        dump('synthetic-public-recovery-unknown',review)
    def test_history_reader_and_source_png_changed_explicitly_rejected(self):
        original=deepcopy(self.records)
        self.records[0]['candidate_packet']['resources_sha256']='0'*64;self.save()
        with self.assertRaisesRegex(ValueError,'history_reader_changed'):
            self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='result')
        self.records=original;self.save()
        e=self.records[0]['candidate_envelope'];p=Path(self.r.bridge.monitor_directory)/e['frame']['relative_path']
        p.write_bytes(b'changed-fixture-pixels')
        with self.assertRaisesRegex(ValueError,'history_pixels_changed'):
            self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='result')

    def test_expired_current_frame_not_renewed_by_history(self):
        self.clock['now_ms']=self.h['clock']['captured_ms']+1501
        with self.assertRaises(ValueError):self.adapter.produce_owned(self.r,self.f,self.reader,capture=self.h,stage='result')

class HostRouting(unittest.TestCase):
    def test_master_detail_and_return_route_use_original_verified_monitor(self):
        from owned_task_loop import project_support
        for stage,phase,pending,scene in (
            ('master_detail','team_preparation',None,'team_master_equipment_details'),
            ('team','team_preparation',{'kind':'team_return_master_equipment','dispatch_state':'awaiting_effect','after_scene':'team_confirmation'},'team_master_equipment_details')):
            r=SimpleNamespace(_check=lambda:{},entry_session=SimpleNamespace(state={'phase':phase,'pending':pending}),event={'scene':scene})
            seen=[]
            def verified(raw,required_fields):seen.extend(required_fields);raise ValueError('missing_independently_accepted_fields')
            r.verified_native_frame=verified
            with patch('current_t1_publication01.publish',return_value={'published':True}),patch('owned_task_loop.load_native_support',side_effect=AssertionError('wrong Support route')):
                with self.assertRaisesRegex(ValueError,'missing_independently'):project_support(r,{},'mumu_native_rgba_v1',{})
            self.assertIn('mystic_code',seen)
