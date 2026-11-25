"""Explicit optical/device fixtures; never production source acceptance."""
from copy import deepcopy
import unittest
from test_t1_gap03 import EventTests, frame, PLAN
from test_execution_contract_fix01 import attack_start
from pathlib import Path
from unittest.mock import patch
import json

OUT=None

def save(name,value):
    (OUT/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')

def leaf(f,key,value):
    f['values'][key]=value;f['evidence'][key]=dict(frame_id=f['frame_id'],frame_sha256=f['frame_sha256'],model_sha256='9'*64)

def hit_window(op,cards,last,*,negative=True):
    end=last['clock']['captured_ms'];result=[]
    for i in range(2):
        p=frame('hit-start' if i==0 else last['frame_id'],end-1+i)
        p['context']=deepcopy(last['binding']);p['clock']=dict(last['clock'],captured_ms=end-1+i)
        p['operation_id']=op['operation_id'];p['lifecycle']=dict(last.get('collector') or p['lifecycle'])
        for k,v in {'attack.ordinal':1,'attack.actor':cards[0]['owner'],'attack.kind':'normal',
            'attack.color':cards[0]['color'],'attack.card_start':i==0,'attack.card_end':i==1,
            'attack.damage_region_visible':True,'attack.fusion_confidence':.99,'battle.phase':'player_attack',
            'attack.critical_text':not negative,'attack.damage_class':'normal' if negative else 'critical',
            'attack.noncritical_positive':negative,'attack.negative_validation_id':'fixture-reviewed-negative'}.items():leaf(p,k,v)
        result.append(p)
    leaf(result[-1],'attack.coverage',dict(complete=True,occluded=False,max_gap_ms=1,start_frame_id=result[0]['frame_id'],end_frame_id=result[-1]['frame_id']))
    return result


class CandidateTests(unittest.TestCase):
    def test_support_pair_heartbeat_change_is_not_owner_change(self):
        from test_t1_field_closeout03 import source
        from support_fields03_v4 import SupportFields03
        from t1_evidence_fields03 import support_pair
        path=source()['original_path'];report=SupportFields03().analyze(path,PLAN,list_generation='explicit_fixture_generation')
        p=frame('a',1000);q=frame('b',1001);p['lifecycle']['heartbeat_ms']=1000;q['lifecycle']['heartbeat_ms']=1001
        def header(f):return dict(frame_id=f['frame_id'],sha256=report['frame_sha256'],binding=f['context'],lifecycle=f['lifecycle'],clock=f['clock'])
        a,b=header(p),header(q)
        fn=lambda other:support_pair(report,path,report,path,before_frame=a,after_frame=other,max_gap_ms=10)
        paired=fn(b);self.assertIsNotNone(paired['support_tracks']);self.assertIsNone(paired['selectable']);self.assertFalse(paired['accepted'])
        for defect in ('generation','clock','owner','ended'):
            bad=deepcopy(b)
            if defect=='generation':bad['lifecycle']['generation']+=1
            if defect=='clock':bad['clock']['captured_ms']=2000
            if defect=='owner':bad['lifecycle']['device_session_id']='other'
            if defect=='ended':bad['lifecycle']['status']='stopped'
            self.assertIsNone(fn(bad)['support_tracks'])
        save('support_pair_same_old_PNG_synthetic_timeline',dict(result=paired,live_adjacent_frames=False))

    def test_original_wire_has_separate_observations(self):
        from contract_v2 import ENVELOPE_V2
        fields=ENVELOPE_V2['properties']['fields']['properties']
        for name in ('critical_observation','completion_observation','observed_used_skills','quest_identity','recovery_complete'):
            self.assertIn(name,fields)

    def test_component_conversion_exists_without_enabling_model(self):
        from t1_component_events03 import close_observations
        frames,op,cards=EventTests().attack_fixture()
        attack_start(op,frames[0]['clock'],'battle_attack_marker')
        result=close_observations(frames,op,cards,max_gap_ms=30,expected_damage_sha256='9'*64)
        self.assertIsNone(result['critical_observation'])
        self.assertIsNone(result['completion_observation'])
        self.assertFalse(result['accepted'])

    def test_reliable_window_and_missing_evidence_abstention(self):
        from t1_component_events03 import close_observations
        f,o,c=EventTests().attack_fixture();attack_start(o,f[0]['clock'],'battle_attack_marker')
        n=dict(frame_id='hit-end',binding=f[0]['context'],clock=dict(f[0]['clock'],captured_ms=120))
        pixels=hit_window(o,c,n)
        fn=lambda fs,op=o,cards=c:close_observations(fs,op,cards,max_gap_ms=30,expected_damage_sha256='9'*64)
        result=fn(pixels);self.assertIs(result['critical_observation']['value'],False);save('candidate-negative',result)
        for key in ('attack.negative_validation_id','attack.coverage','attack.damage_region_visible','attack.fusion_confidence','attack.actor','attack.card_end'):
            bad=deepcopy(pixels);bad[-1]['values'][key]=None
            self.assertIsNone(fn(bad)['critical_observation'],key)
        for mode in ('model','frame','operation','gap','entity'):
            bad=deepcopy(pixels);op=deepcopy(o);cards=deepcopy(c)
            if mode=='model':bad[-1]['evidence']['attack.damage_class']['model_sha256']='0'*64
            if mode=='frame':bad[-1]['evidence']['attack.damage_class']['frame_id']='wrong'
            if mode=='operation':bad[-1]['operation_id']='wrong'
            if mode=='gap':bad[0]['clock']['captured_ms']-=50
            if mode=='entity':cards[1]['entity_id']=cards[0]['entity_id']
            self.assertIsNone(fn(bad,op,cards)['critical_observation'],mode)

    def test_break_before_Extra_is_not_completion(self):
        from t1_component_events03 import close_observations
        f,o,c=EventTests().attack_fixture();attack_start(o,f[0]['clock'],'battle_attack_marker')
        frames=[]
        for pos in (1,2,3):
            n=dict(frame_id='end'+str(pos),binding=f[0]['context'],clock=dict(f[0]['clock'],captured_ms=120+pos*10))
            pair=hit_window(o,[c[pos-1]],n,negative=False)
            for p in pair:leaf(p,'attack.ordinal',pos)
            pair[0]['frame_id']='start'+str(pos)
            for e in pair[0]['evidence'].values():e['frame_id']=pair[0]['frame_id']
            pair[1]['values']['attack.coverage']['start_frame_id']=pair[0]['frame_id'];frames+=pair
        for p in f[3:]:frames.append(deepcopy(p))
        for p in frames:
            p['operation_id']=o['operation_id']
            for k,v in {'enemy.binding_id':'boss','enemy.slot':'enemy1','enemy.count':1,'enemy.remaining_bars':1,'enemy.break_popup':True}.items():leaf(p,k,v)
        last=frames[-1]
        leaf(last,'battle.phase','post_player_attack');leaf(last,'completion.fusion_confidence',.99)
        leaf(last,'completion.coverage',dict(complete=True,occluded=False,max_gap_ms=30,start_frame_id=frames[0]['frame_id'],end_frame_id=last['frame_id']))
        fn=lambda fs:close_observations(fs,o,c,max_gap_ms=30,expected_damage_sha256='9'*64)
        self.assertIsNotNone(fn(frames)['completion_observation']);save('candidate-complete',fn(frames))
        for key in ('extra.complete','attack.complete','completion.coverage','enemy.remaining_bars'):
            bad=deepcopy(frames);bad[-1]['values'][key]=None;self.assertIsNone(fn(bad)['completion_observation'],key)


class PublicRecoveryTests(unittest.TestCase):
    def setUp(self):
        from test_execution_t1_recovery import T1RecoveryTests
        self.x=T1RecoveryTests();self.x.setUp();self.addCleanup(self.x.doCleanups)
        # Logical Windows clock substitute for the original closed wire enum;
        # no wall-clock measurement or real_capture/source acceptance claim.
        old=self.x.now;self.x.now=lambda:dict(old(),source='windows.GetTickCount64')
        self.x.setup_recovery();x=self.x
        x.h.b.monitor_directory=x.root/'monitor';x.h.b.monitor_directory.mkdir()
        x.h.b.bind_monitor(dict(collector_id='fixture',capture_session_id='capture',generation=x.r.generation,device_session_id=x.s.session_id))
        original=x.frame
        def wrapped(*a,**kw):
            f=original(*a,**kw);identity=x.h.state()['collector_binding']['identity']
            f['collector']=dict(identity,status='running',ended_ms=None,heartbeat_ms=f['clock']['published_ms'])
            return f
        x.frame=wrapped
        transport=x.r.runner.transport;orig=transport.touch_once
        p=patch.object(transport,'touch_once',side_effect=lambda *a,**kw:dict(orig(*a,**kw),actual_device_dispatch=True,evidence_kind='synthetic_leaf'))
        p.start();self.addCleanup(p.stop)
        x.complete_fields=self.recovery_fields

    def tearDown(self):
        import hashlib
        x=self.x
        if not hasattr(x,'r'):return
        with x.h.b.store.connect() as db:
            operations=[json.loads(z[0]) for z in db.execute('SELECT body FROM operations ORDER BY rowid')]
            events=[json.loads(z[0]) for z in db.execute('SELECT body FROM events ORDER BY seq')]
        save('trace-'+hashlib.sha256(self._testMethodName.encode()).hexdigest()[:8],
            dict(test=self._testMethodName,state=x.h.state(),operations=operations,events=events,
                device_substitute_calls=x.fake.calls,real_inputs=0,real_source_acceptance=0))

    def recovery_fields(self,f,restore=False):
        from t1_component_events03 import recovery_candidates
        from current_t1_fields03 import put,sha,MANIFEST
        x=self.x
        p=frame(f['frame_id'],f['clock']['captured_ms']);p['context']=deepcopy(f['binding']);p['clock']=deepcopy(f['clock'])
        # Fully visible synthetic six-member optical scene. The real skill
        # page does NOT supply these rear fields and remains blocked.
        for r in x.plan['party']:
            member=r['party_member_id'];slot=f['party_slots'][member]
            for key,value in {'atlas_id':r['data_ref']['svt_id'],'hp':10000,'np':100,'buffs':[]}.items():leaf(p,f'ally.{slot}.'+key,value)
        for key,value in {'buffs.complete':True,'quest.identity':x.plan['quest_reentry']['quest_identity'],
                'enemy.count':1,'enemy.binding_id':'synthetic-boss','enemy.identity_ref':'synthetic-boss-identity',
                'enemy.slot':'enemy1','enemy.remaining_bars':2,'enemy.hp':100000}.items():leaf(p,key,value)
        packet=dict(frame=dict(frame_id=p['frame_id'],sha256=p['frame_sha256']),fields={},reasons={},diagnostics={},resources_sha256=sha(MANIFEST))
        skills={a['action_id']:dict(cooldown=0) for a in x.plan['turns'][0]['sl_actions']}
        for key,value in dict(party_slots=f['party_slots'],cards=f['cards'],skills=skills,
                enemy=dict(count=1,binding_id='synthetic-boss',hp=100000,bar_index=0,break_observed=False)).items():
            put(packet,key,value,'synthetic_calibrated_pixels')
        with x.h.b.store.connect() as db:ops=[json.loads(z[0]) for z in db.execute('SELECT body FROM operations ORDER BY rowid')]
        proof=recovery_candidates(p,packet['fields'],x.plan['party'],ops)
        self.last_recovery_pixel=deepcopy(p);self.last_recovery_packet=deepcopy(packet)
        self.assertEqual(proof['missing'],[],proof)
        f.update(proof['fields'])
        for k in proof['fields']:f['field_evidence'][k]=f['frame_id']
        save('last-checkpoint-projection',proof)
        return f

    def projected_failure(self,op,defect=None):
        from t1_component_events03 import close_observations
        from execution_native_v2 import adapt_verified_projection
        x=self.x;f=x.frame(op);cards=[s['binding'] for s in op['native_steps'] if s['role'].startswith('card_')]
        pixels=hit_window(op,cards,f)
        if defect:leaf(pixels[-1],defect,None)
        candidate=close_observations(pixels,op,cards,max_gap_ms=1000,expected_damage_sha256='9'*64)
        value=candidate['critical_observation']
        if value is not None:
            # Explicit verifier/source substitute. It does NOT install a
            # registry entry. The separate monitor test covers real rejection.
            projection=dict(source='verified_field_projection',frame_id=f['frame_id'],clock=f['clock'],binding=f['binding'],
                critical_observation=value,field_evidence={'critical_observation':f['frame_id']})
            verified=adapt_verified_projection(projection,op)
            f['critical_observation']=verified['critical_observation'];f['critical_observation']['source']='manual_annotation'
            f['field_evidence']['critical_observation']=f['frame_id']
        save('last-local-candidate',candidate)
        return f

    def test_public_consume_closes_once_and_keeps_original_failure(self):
        from owned_t1_recovery_loop import consume
        x=self.x;op=x.attack();f=self.projected_failure(op)
        result=consume(x.r,f);self.assertEqual(result['result'][0]['close_result']['status'],'process_absent_observed')
        used=deepcopy(x.h.state()['t1_lifecycle_trial']['used']);self.assertEqual(used['close'],1)
        self.assertEqual(consume(x.r,f)['status'],'already_recorded');self.assertEqual(x.h.state()['t1_lifecycle_trial']['used'],used)
        save('public-local-close',dict(result=result,state=x.h.state(),fake_calls=x.fake.calls,real_inputs=0))

    def test_no_negative_coverage_entity_or_authority_no_close(self):
        from owned_t1_recovery_loop import consume
        x=self.x;op=x.attack()
        for key in ('attack.negative_validation_id','attack.coverage','attack.actor','attack.damage_region_visible'):
            f=self.projected_failure(op,key);self.assertIsNone(consume(x.r,f))
        self.assertEqual(x.h.state()['t1_lifecycle_trial']['used']['close'],0)

    def test_missing_independent_grant_and_1501ms_never_close(self):
        from owned_t1_recovery_loop import consume
        x=self.x;op=x.attack();f=self.projected_failure(op);original=x.h.state()
        with x.h.b.store.transaction() as db:
            state=x.h.b.store.state(db);state.pop('t1_lifecycle_trial');x.h.b.store.save(db,state)
        with self.assertRaisesRegex(ValueError,'lifecycle_trial_required'):consume(x.r,f)
        with x.h.b.store.transaction() as db:x.h.b.store.save(db,original)
        x.ms=f['clock']['captured_ms']+1501
        with self.assertRaises(Exception):consume(x.r,f)
        self.assertEqual(x.h.state()['t1_lifecycle_trial']['used']['close'],0)

    def test_recovery_wrong_quest_enemy_skill_and_save_state(self):
        x=self.x;op=x.attack();x.close_launch(op);f=x.recover_frame();original=x.h.state()
        for defect in ('quest','enemy','skill','HP','NP','Buff'):
            bad=deepcopy(f)
            if defect=='quest':bad['quest_identity']='wrong'
            if defect=='enemy':bad['enemy']['identity_ref']='other'
            if defect=='skill':bad['observed_used_skills']=['unobserved-skill']
            if defect=='HP':bad['hp']['member2']-=1
            if defect=='NP':bad['np']['member2']-=1
            if defect=='Buff':bad['effects'][0]['content']=[dict(buff_id=1,stacks=1,turns=1)]
            if defect in ('quest','skill'):
                with self.assertRaises(ValueError):x.r.commit_t1_recovery(f['operation_id'],bad)
            else:self.assertEqual(x.r.commit_t1_recovery(f['operation_id'],bad)['status'],'blocked')
            self.assertTrue(x.h.state()['owned_runtime']['recovery_required']);self.assertIsNone(x.h.state()['t1_recovery']['commit'])
            with x.h.b.store.transaction() as db:x.h.b.store.save(db,deepcopy(original))

    def test_public_lifecycle_rebind_and_commit_once(self):
        from owned_t1_recovery_loop import consume,before_capture
        from execution_t1_recovery import recovery_lifecycle_proof
        x=self.x;op=x.attack();consume(x.r,self.projected_failure(op));self.assertIsNone(before_capture(x.r))
        f=x.recover_frame();proof=recovery_lifecycle_proof(x.r,f)
        self.assertEqual(proof['after']['generation'],proof['before']['generation']+2)
        from t1_event_evidence03 import recovery_compare
        def optical(n):
            p=frame(n['frame_id'],n['clock']['captured_ms']);p['context']=deepcopy(n['binding']);p['clock']=deepcopy(n['clock']);p['lifecycle']=deepcopy(n['collector'])
            for k in ('quest_identity','party_slots','hp','np','cooldowns','effects','enemy','battle_context','observed_used_skills'):leaf(p,k,n[k])
            leaf(p,'party',sorted(n['party_slots']));leaf(p,'cards',[c['owner']+':'+c['color'] for c in n['cards']]);return p
        pre=optical(x.h.state()['t1_recovery']['frame']);post=optical(f)
        joined=recovery_compare(pre,post,max_gap_ms=60000,lifecycle_transition=proof)
        self.assertIs(joined['visual_fields_equal'],True,joined)
        self.assertIsNone(recovery_compare(pre,post,max_gap_ms=60000)['visual_fields_equal'])
        old=deepcopy(x.h.state());r=x.r.commit_t1_recovery(f['operation_id'],f)
        self.assertEqual(r['status'],'restore_effect_committed');self.assertEqual(x.r.commit_t1_recovery(f['operation_id'],f),r)
        self.assertEqual(x.h.state()['used_actions'],old['used_actions']);self.assertEqual(x.h.state()['cursor'],old['cursor'])
        save('public-recovery-once',dict(proof=proof,joined=joined,result=r,device_substitute_calls=x.fake.calls,real_inputs=0))

    def test_missing_launch_rebind_old_cards_unknown_and_STOP_reject(self):
        from execution_t1_recovery import recovery_lifecycle_proof
        x=self.x;op=x.attack();x.close_launch(op);f=x.recover_frame()
        original=x.h.state()
        for kind in ('launch','rebind','owner','cards','unknown','receipt'):
            bad=deepcopy(f)
            if kind=='launch':
                with x.h.b.store.transaction() as db:
                    s=x.h.b.store.state(db);s['t1_lifecycle_trial']['requests'].pop(s['t1_recovery']['restore_id']+':launch');x.h.b.store.save(db,s)
            if kind=='rebind':
                bad['collector']['generation']-=1
            if kind=='owner':bad['owned_frame']['device_session_id']='another'
            if kind=='cards':bad['cards']=deepcopy(original['t1_recovery']['frame']['cards'])
            if kind=='unknown':bad['hp']=None
            if kind=='receipt':
                with x.h.b.store.connect() as db:db.execute("DELETE FROM events WHERE body LIKE '%collector_lifecycle_rebound%'")
            with self.assertRaises(Exception):x.r.commit_t1_recovery(f['operation_id'],bad)
            with x.h.b.store.transaction() as db:x.h.b.store.save(db,deepcopy(original))
        x.r.stop()
        with self.assertRaises(Exception):recovery_lifecycle_proof(x.r,f)
        self.assertIsNone(x.h.state()['t1_recovery']['commit'])

    def test_recovery_producer_monitor_checkpoint_public_commit(self):
        import current_t1_adapter03 as adapter
        from current_t1_publication01 import _header
        from current_t1_fields03 import CurrentT1Fields03,VERSION,put
        from contract_v2 import ENVELOPE_V2
        from observation_contract import inspect_envelope,ACCEPTED_VISUAL_SOURCES
        from monitor_reader import read_monitor
        from entity_binding import bind_entities
        from native_observation import project_native
        from execution_native_v2 import adapt_verified_projection
        x=self.x;op=x.attack();x.close_launch(op);f=x.recover_frame();raw=f['owned_frame'];state=x.h.state()
        header=_header(x.r,raw,state);header['frame']['evidence_kind']='synthetic_test_double'
        packet=deepcopy(self.last_recovery_packet);pixel=deepcopy(self.last_recovery_pixel)
        packet.update(version=VERSION,stage='recovery',context=deepcopy(header['binding']),status='candidate')
        packet['frame']={k:header['frame'][k] for k in ('frame_id','sha256','width','height')}
        pixel['frame_sha256']=raw['sha256']
        for e in pixel['evidence'].values():e['frame_sha256']=raw['sha256']
        packet['diagnostics']['calibrated_pixel']=pixel
        for leaf_name in ENVELOPE_V2['properties']['fields']['properties']:
            packet['fields'].setdefault(leaf_name,dict(status='unknown',value=None,evidence=[],verified_by=None))
        for name,field in list(packet['fields'].items()):
            if field['value'] is not None:
                value=deepcopy(field['value'])
                if name=='skills':value={k:dict(v,available=None,target_semantics_confirmed=None) for k,v in value.items()}
                put(packet,name,value,'explicit_complete_optical_fixture')
        put(packet,'scene','battle_cards','explicit_optical_fixture');put(packet,'battle_context',f['battle_context'],'explicit_optical_fixture')
        reader=CurrentT1Fields03();self.addCleanup(reader.close)
        with patch.object(adapter,'_require_owned',lambda r:None),patch.object(adapter,'_source',lambda *a:{'explicit_source_fixture':True}),patch.object(CurrentT1Fields03,'analyze',return_value=packet):
            produced=adapter.publish_owned(x.r,raw,reader,capture=header,stage='recovery')
            self.assertTrue(adapter.verify_owned(x.r,raw,reader,produced['envelope'],capture=header,stage='recovery')['recomputed'])
        e=deepcopy(produced['envelope']);fields=[k for k,v in e['fields'].items() if v['status']=='candidate']
        self.assertTrue(e['fields']['recovery_complete']['value'])
        identity=x.h.state()['collector_binding']['identity'];clock=x.s.clock()
        rejected=read_monitor(x.h.b.monitor_directory,header['binding'],identity,now=clock,required_fields=['recovery_complete'])
        self.assertIsNone(rejected['verified_fields']['recovery_complete'])
        for k in fields:e['fields'][k].update(status='verified',verified_by='explicit_fixture_verifier')
        acceptance={e['producer']['producer_id']:dict(adapter_sha256=e['producer']['adapter_sha256'],fields=fields,
            acceptance_evidence_sha256='a'*64,verifier_id='explicit_fixture_verifier',evidence_kind='synthetic_test_double')}
        (Path(x.h.b.monitor_directory)/'observation.json').write_text(json.dumps(e),encoding='utf8')
        with patch('monitor_reader.inspect_envelope',side_effect=lambda *a,**kw:inspect_envelope(*a,**kw,accepted_sources=acceptance)):
            reviewed=read_monitor(x.h.b.monitor_directory,header['binding'],identity,now=clock,required_fields=fields)
        bound=bind_entities(e,reviewed);projected=adapt_verified_projection(project_native(reviewed,f['operation_id'],bound))
        for k in fields:f[k]=deepcopy(projected[k]);f['field_evidence'][k]=projected['field_evidence'][k]
        self.assertFalse(set(c['entity_id'] for c in f['cards']).intersection(c['entity_id'] for c in state['t1_recovery']['frame']['cards']))
        result=x.r.commit_t1_recovery(f['operation_id'],f)
        self.assertEqual(result['status'],'restore_effect_committed');self.assertEqual(ACCEPTED_VISUAL_SOURCES,{})
        save('recovery-producer-public-commit',dict(candidate=produced,fixture_review=reviewed,result=result,real_inputs=0,real_acceptance=0))


class ProducerTests(unittest.TestCase):
    def test_actual_join_recompute_monitor_binder_projection(self):
        import sqlite3
        from types import SimpleNamespace
        import current_t1_adapter03 as adapter
        from current_t1_fields03 import CurrentT1Fields03,VERSION,put
        from test_current_t1_fields03 import fixture,synthetic_analyze
        from monitor_reader import read_monitor
        from observation_contract import inspect_envelope,ACCEPTED_VISUAL_SOURCES
        from entity_binding import bind_entities
        from native_observation import project_native
        from execution_native_v2 import adapt_verified_projection
        r,raw,state,header,clock=fixture(OUT/'producer')
        r.session.lease=SimpleNamespace(owner={'explicit_fixture':'one'})
        database=OUT/'producer'/'journal.sqlite'
        r.bridge.store=SimpleNamespace(connect=lambda:sqlite3.connect(database))
        with r.bridge.store.connect() as db:db.execute('CREATE TABLE events(seq INTEGER PRIMARY KEY,body TEXT)')
        samples,op,cards=EventTests().attack_fixture();op['status']='returned';op['action']['group_id']='synthetic-group'
        op['context']=dict(header['binding']);op['context']['party_generation']=op['context'].pop('identity_generation')
        attack_start(op,header['clock'],'battle_attack_marker')
        op['attack_observation_policy']=dict(max_gap_ms=30,unit='ms',source_ref='explicit_fixture_not_production_sampling')
        state['pending_operation']=op['operation_id'];r.bridge.get_operation=lambda oid:deepcopy(op)
        clock['now_ms']=1120;header['clock'].update(captured_ms=1100,published_ms=1105)
        header['lifecycle']['heartbeat_ms']=1105
        raw['capture_started']['now_ms']=1100;raw['consumer_readable']['now_ms']=1105
        r._fixture_current_frame=deepcopy(raw)
        n=dict(frame_id=raw['frame_id'],binding=header['binding'],clock=header['clock'],collector=header['lifecycle'])
        pixels=hit_window(op,cards,n)
        for p in pixels:
            p['frame_sha256']=raw['sha256']
            for e in p['evidence'].values():e['frame_sha256']=raw['sha256']
            # This is the expected INSTALLED model identifier, no model runs.
            from current_t1_fields03 import APP
            model=json.loads((APP/'vision_models/damage-trial-20261021-v4/weights/best.manifest.json').read_bytes())['weights_sha256']
            p['evidence']['attack.damage_class']['model_sha256']=model
            p['values'].pop('attack.actor');p['evidence'].pop('attack.actor')
            leaf(p,'attack.actor_atlas_id',505500)
        def analyze(reader,path,**kw):
            from current_t1_native03 import calibrated_projection
            packet=synthetic_analyze(reader,path,**kw);packet['version']=VERSION;packet['stage']='result'
            packet['diagnostics']['calibrated_pixel']=deepcopy(pixels[0] if kw['frame_id']==pixels[0]['frame_id'] else pixels[1])
            _,joined=calibrated_projection(packet['diagnostics']['calibrated_pixel'],{},PLAN['party'],[])
            packet['diagnostics']['calibrated_join']=joined
            return packet
        reader=CurrentT1Fields03();self.addCleanup(reader.close)
        previous=analyze(reader,raw['original_path'],frame_id=pixels[0]['frame_id'],stage='result',roster=[],context=header['binding'])
        e=dict(deepcopy(header),fields=previous['fields']);e['clock']=pixels[0]['clock'];e['lifecycle']=pixels[0]['lifecycle']
        e['frame'].update(frame_id=pixels[0]['frame_id'],relative_path='prior.png')
        (Path(r.bridge.monitor_directory)/'prior.png').write_bytes(Path(raw['original_path']).read_bytes())
        record=dict(event='current_T1_candidate_published',owner=r.session.lease.owner,candidate_packet=previous,candidate_envelope=e,source_proof={'explicit_fixture':True})
        with r.bridge.store.connect() as db:db.execute('INSERT INTO events(body) VALUES (?)',(json.dumps(record),))
        with patch.object(adapter,'_require_owned',lambda runtime:None),patch.object(adapter,'_source',lambda *a:{'explicit_source_fixture':True}),patch.object(CurrentT1Fields03,'analyze',analyze):
            produced=adapter.publish_owned(r,raw,reader,capture=header,stage='result')
            self.assertTrue(adapter.verify_owned(r,raw,reader,produced['envelope'],capture=header,stage='result')['recomputed'])
        env=produced['envelope'];self.assertIsNotNone(env['fields']['critical_observation']['value'])
        identity=state['collector_binding']['identity']
        refused=read_monitor(r.bridge.monitor_directory,header['binding'],identity,now=clock,required_fields=['critical_observation'])
        self.assertIsNone(refused['verified_fields']['critical_observation']);self.assertEqual(ACCEPTED_VISUAL_SOURCES,{})
        verified=deepcopy(env);field=verified['fields']['critical_observation'];field.update(status='verified',verified_by='explicit_fixture_verifier')
        registration={env['producer']['producer_id']:dict(adapter_sha256=env['producer']['adapter_sha256'],fields=['critical_observation'],
            acceptance_evidence_sha256='a'*64,verifier_id='explicit_fixture_verifier',evidence_kind='synthetic_test_double')}
        (Path(r.bridge.monitor_directory)/'observation.json').write_text(json.dumps(verified),encoding='utf8')
        with patch('monitor_reader.inspect_envelope',side_effect=lambda *a,**kw:inspect_envelope(*a,**kw,accepted_sources=registration)):
            reviewed=read_monitor(r.bridge.monitor_directory,header['binding'],identity,now=clock,required_fields=['critical_observation'])
        bound=bind_entities(verified,reviewed);projection=project_native(reviewed,op['operation_id'],bound)
        native=adapt_verified_projection(projection,op)
        self.assertEqual(native['critical_observation']['source'],'verified_fusion');self.assertIsNone(bound['cards'])
        self.assertEqual(ACCEPTED_VISUAL_SOURCES,{})
        save('actual-producer-monitor-consumer',dict(candidate=produced,refused=refused,fixture_review=reviewed,projection=native,real_acceptance=0))

    def test_final_dual_support_original_PNG_replay(self):
        from test_t1_field_closeout03 import source
        from owned_task_loop import load_native_support
        from current_t1_fields03 import CurrentT1Fields03
        from support_policy import freeze_support,match_support
        path=source()['original_path'];_,native,pins=load_native_support()
        with CurrentT1Fields03() as reader:
            p=reader.analyze(path,frame_id='archived-run04',stage='support',roster=PLAN['party'],context={},plan=PLAN,list_generation='archived-only')
            repeat=reader.analyze(path,frame_id='archived-run04',stage='support',roster=PLAN['party'],context={},plan=PLAN,list_generation='archived-only')
        direct=native.analyze(path,PLAN,list_generation='archived-only');rows=p['fields']['support_list']['value']['rows']
        self.assertEqual(p['fields'],repeat['fields']);self.assertEqual(rows[1]['values'],direct['support_rows'][1]['values'])
        self.assertEqual(rows[1]['values']['craft_essence_id'],9402100);self.assertTrue(rows[1]['values']['mlb'])
        self.assertTrue(all(x['candidate_id'] is None and x['selectable'] is None for x in rows))
        self.assertNotEqual(match_support(freeze_support(PLAN),rows[1])['status'],'match')
        self.assertEqual(p['diagnostics']['result_component_execution']['availability'],'disabled_no_inference')
        save('real-historical-PNG-two-readers',dict(publisher=p,direct=direct,pins=pins,current_scene_unknown=True,real_inputs=0))


class SkillProofTests(unittest.TestCase):
    def test_observed_used_action_from_actual_committed_skill_and_current_target(self):
        from test_execution_t1_v2 import T1V2Tests
        from t1_component_events03 import recovery_candidates
        from current_t1_fields03 import put,sha,MANIFEST
        x=T1V2Tests();x.setUp();self.addCleanup(x.doCleanups)
        old=x.now;x.now=lambda:dict(old(),source='fixture.controlled.monotonic_ms')
        x.build();x.gate();op=x.dispatch(x.request());post=x.effect(op);x.r.check_effect(op['operation_id'],post)
        op=x.h.b.get_operation(op['operation_id']);aid=op['action']['source_action_id'];a=op['action']['semantic']
        native=x.frame();pixel=frame(native['frame_id'],native['clock']['captured_ms']);pixel['context']=deepcopy(native['binding'])
        for k,v in {f'skill.1.{a["skill"]}.cooldown':5,'ally.1.atlas_id':605200}.items():leaf(pixel,k,v)
        packet=dict(frame=dict(frame_id=pixel['frame_id'],sha256=pixel['frame_sha256']),fields={},reasons={},diagnostics={},resources_sha256=sha(MANIFEST))
        for name,value in dict(party_slots=native['party_slots'],skills={aid:dict(cooldown=5)},
            target_effects={aid:dict(member='member2',frame_id=pixel['frame_id'],evidence_id='explicit-target-effect')}).items():put(packet,name,value,'explicit_optical_fixture')
        proof=recovery_candidates(pixel,packet['fields'],PLAN['party'],[op])
        self.assertEqual(proof['fields']['observed_used_skills'],[aid]);self.assertFalse(proof['fields']['recovery_complete'])
        self.assertIn('hp',proof['missing']);save('current-used-skill-partial',proof)
        for defect in ('target','cooldown','receipt','attempt'):
            p=deepcopy(pixel);fields=deepcopy(packet['fields']);o=deepcopy(op)
            if defect=='target':fields['target_effects']['value'][aid]['member']='member1'
            if defect=='cooldown':leaf(p,f'skill.1.{a["skill"]}.cooldown',None)
            if defect=='receipt':o.pop('native_v2_commit')
            if defect=='attempt':o['context']['quest_attempt_id']='other'
            bad=recovery_candidates(p,fields,PLAN['party'],[o]);self.assertNotIn('observed_used_skills',bad['fields'],defect)
        self.assertEqual(x.h.state()['cursor'],1);self.assertEqual(x.h.state()['used_actions'],[aid])
