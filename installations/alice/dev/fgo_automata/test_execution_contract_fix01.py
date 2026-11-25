"""Incremental original-contract tests; all devices/vision are explicit fixtures."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from test_t1_gap03 import EventTests, frame, op, PLAN
from current_t1_fields03 import put, sha, MANIFEST
from current_t1_native03 import calibrated_projection
from current_t1_events01 import join_owned_events
from t1_event_evidence03 import swap_effect, attack_window

OUT=None

def save(name,value):
    (OUT/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')

def packet(pixel):
    return dict(frame=dict(frame_id=pixel['frame_id'],sha256=pixel['frame_sha256']),
        context=deepcopy(pixel['context']),fields={},reasons={},resources_sha256=sha(MANIFEST),
        diagnostics=dict(calibrated_pixel=deepcopy(pixel)))

def attack_start(o,clock,scene):
    """Explicit synthetic start records for pure-helper tests only."""
    o['attack_origin_scene']=scene;o['native_timing']=dict(clock={k:v for k,v in clock.items() if k!='captured_ms'})
    o['attack_origin_observation']=dict(scene=scene,frame_id='request',selected_entities=[],
        binding=dict(o['context'],identity_generation=o['context']['party_generation']),clock=dict(clock,captured_ms=1))
    o['pre_observation']=dict(scene=scene,frame_id=o['native_steps'][0]['frame_id'],clock=dict(clock,captured_ms=10))

class ContractTests(unittest.TestCase):
    def skill(self):
        b,w,a,o,action=EventTests().skill_fixture()
        party=b['values'].pop('party_slots');a['values'].pop('party_slots')
        w['values'].pop('selected_member')
        # Only physical primitives enter the mapper. No member aliases in pixels.
        a['values'].pop('effect.target_member')
        for p,values in ((w,{'target.selected_slot':2,'target.2.atlas_id':505500}),
                         (a,{'effect.target_atlas_id':505500})):
            p['values'].update(values)
            for k in values:p['evidence'][k]=dict(frame_id=p['frame_id'],frame_sha256=p['frame_sha256'])
        packets=[packet(p) for p in (b,w,a)]
        for p in packets:
            put(p,'party_slots',party,'original_continuity_fixture')
            mapped,details=calibrated_projection(p['diagnostics']['calibrated_pixel'],party,PLAN['party'],[action])
            p['diagnostics']['calibrated_join']=details
            for k,v in mapped.items():put(p,k,v,'original_mapper')
        runtime=SimpleNamespace(_check=lambda:dict(pending_operation=o['operation_id']),
            bridge=SimpleNamespace(get_operation=lambda _:o))
        return runtime,packets,o,action

    def test_primitive_mapper_join_skill_effect(self):
        runtime,packets,o,action=self.skill()
        with patch('current_t1_events01._history',return_value=[(p,{}) for p in packets[:2]]):
            join_owned_events(runtime,{},packets[2],capture={},stage='skill')
        result=packets[2]['diagnostics']['owned_events']
        save('G6-primitive-mapper-join',dict(packets=packets,result=result,synthetic=True))
        self.assertEqual(result['reasons'],[])
        self.assertEqual(result['fields']['target_effects'][action['action_id']]['member'],'member2')

    def swap(self):
        party={f'member{i}':i for i in range(1,7)};post=dict(party,member1=6,member6=1)
        b=frame('swap-before',100,{'party_slots':party,'scene':'battle_attack_marker'})
        w=frame('swap-window',300,{'party_slots':party,'scene':'swap_selection','swap.window':True,'swap.selected_members':['member1','member6']})
        a=frame('swap-after',400,{'party_slots':post,'scene':'battle_attack_marker'})
        action=dict(action_id='t1-order-change',out_ref='member1',in_ref='member6')
        o=op(b,['master_menu','swap_skill','swap_out','swap_in','swap_confirm'],[110,130,160,230,330],
            ['swap-before','menu','out','in','swap-window'],dict(source_action_id=action['action_id'],semantic=action))
        return b,w,a,o,action

    def test_swap_precommit_same_generation(self):
        b,w,a,o,action=self.swap();r=swap_effect(b,w,a,o,action)
        save('G2-precommit',r)
        self.assertEqual(r['reasons'],[]);self.assertEqual(r['party_slots']['member6'],1)

    def test_three_leaf_original_route(self):
        f,o,c=EventTests().attack_fixture()
        o['native_steps']=o['native_steps'][1:];o['native_route']=o['native_route'][1:]
        o['attack_origin_scene']='battle_cards'
        o['attack_inspection_id']='inspect-op'
        attack_start(o,f[0]['clock'],'battle_cards')
        o['attack_inspection']=dict(operation_id='inspect-op',action={'kind':'inspect_cards'},status='effect_confirmed',
            context=deepcopy(o['context']),native_v2_commit={'receipt':dict(effect_confirmed=True,frame_id='inspect-after')})
        r=attack_window(f,o,c,max_gap_ms=30,damage_model_sha256='9'*64)
        save('G1-three-leaf',r);self.assertEqual(r['actual_critical'],[True]*3)

    def test_skill_unknown_target_CD_frame_scope_and_partial_party(self):
        for defect in ('target','CD','field-frame','scope','rear','unknown'):
            runtime,packets,o,action=self.skill();p=packets[-1]
            if defect=='target':p['diagnostics']['calibrated_join']['effect_target_member']='member1'
            if defect=='CD':p['diagnostics']['calibrated_pixel']['values']['skill.1.3.cooldown']=None
            if defect=='field-frame':p['fields']['party_slots']['evidence'][0]['frame_id']='old'
            if defect=='scope':p['context']['quest_attempt_id']='other'
            if defect=='rear':p['fields']['party_slots']['value']['member6']=None
            if defect=='unknown':p['fields']['party_slots']['status']='unknown'
            with patch('current_t1_events01._history',return_value=[(x,{}) for x in packets[:2]]):
                if defect in ('field-frame','scope'):
                    with self.assertRaises(ValueError):join_owned_events(runtime,{},p,capture={},stage='skill')
                else:
                    join_owned_events(runtime,{},p,capture={},stage='skill')
                    self.assertEqual(p['diagnostics']['owned_events']['fields'],{},defect)

    def test_swap_wrong_missing_receipt_and_advanced_header(self):
        for defect in ('wrong','sixth','receipt','generation','selection'):
            b,w,a,o,action=self.swap()
            if defect=='wrong':a['values']['party_slots']=deepcopy(b['values']['party_slots'])
            if defect=='sixth':a['values']['party_slots']['member6']=None
            if defect=='receipt':o['native_steps'][2]['receipt']={}
            if defect=='generation':a['context']['identity_generation']+=1
            if defect=='selection':w['values']['swap.selected_members']=['member1','member5']
            self.assertIsNone(swap_effect(b,w,a,o,action)['party_slots'],defect)

    def test_attack_routes_refuse_deleted_leaf_and_wrong_entities(self):
        for defect in ('valid','origin','missing-open','middle','duplicate','order','gap','clock'):
            f,o,c=EventTests().attack_fixture()
            attack_start(o,f[0]['clock'],'battle_attack_marker')
            if defect=='origin':o.pop('attack_origin_observation')
            if defect=='missing-open':o['native_steps']=o['native_steps'][1:];o['native_route']=o['native_route'][1:]
            if defect=='middle':o['native_steps'].pop(2)
            if defect=='duplicate':c[2]['entity_id']=c[1]['entity_id']
            if defect=='order':o['native_steps'][2],o['native_steps'][3]=o['native_steps'][3],o['native_steps'][2]
            if defect=='gap':f[1]['clock']['captured_ms']+=100
            if defect=='clock':o['native_timing']['clock']['boot_id']='other'
            r=attack_window(f,o,c,max_gap_ms=30,damage_model_sha256='9'*64)
            self.assertEqual(r['actual_critical'],[True]*3 if defect=='valid' else [None]*3,defect)


class PublicApiTests(unittest.TestCase):
    def setUp(self):
        from test_execution_t1_v2 import T1V2Tests
        self.x=T1V2Tests();self.x.setUp();self.addCleanup(self.x.doCleanups)
        now=self.x.now
        self.x.now=lambda:dict(now(),source='fixture.controlled.monotonic_ms')

    def returned_leaf(self):
        transport=self.x.r.runner.transport;original=transport.touch_once
        def fixture_receipt(*args,**kwargs):
            return dict(original(*args,**kwargs),actual_device_dispatch=True,evidence_kind='synthetic_returned_leaf_not_live')
        p=patch.object(transport,'touch_once',side_effect=fixture_receipt);p.start();self.addCleanup(p.stop)

    def test_original_commit_current_six_identity_join_and_abstention(self):
        from current_t1_fields03 import CurrentT1Fields03
        x=self.x;x.build();x.gate();o=x.dispatch(x.request());x.r.check_effect(o['operation_id'],x.effect(o))
        reader=CurrentT1Fields03();self.addCleanup(reader.close)
        native=x.frame();state=x.h.state();clock=native['owned_frame']['capture_started']
        values={f'ally.{i}.atlas_id':r['data_ref']['svt_id'] for i,r in enumerate(PLAN['party'],1)}
        p=packet(frame('current-six',clock['now_ms'],values));p['context']=deepcopy(native['binding'])
        p['diagnostics']['battle']=dict(skill_page={'skills':[]});p['stage']='skill'
        reader.join_original_continuity(x.r,native['owned_frame'],p)
        save('G6-original-commit-current-identities',dict(packet=p,previous=state['native_v2_observation'],current=native))
        self.assertEqual(p['fields']['party_slots']['value'],state['native_v2_observation']['party_slots'])
        save('G6-original-commit-current-identities',p)
        for defect in ('rear','changed','commit','clock'):
            bad=deepcopy(p);bad['fields']={};bad['reasons']={}
            if defect=='rear':bad['diagnostics']['calibrated_pixel']['values']['ally.6.atlas_id']=None
            if defect=='changed':bad['diagnostics']['calibrated_pixel']['values']['ally.2.atlas_id']=605200
            if defect=='clock':
                wrong=deepcopy(native['owned_frame']);wrong['capture_started']['boot_id']='other'
                reader.join_original_continuity(x.r,wrong,bad)
            elif defect=='commit':
                with patch.object(x.r.bridge,'get_operation',return_value=None):reader.join_original_continuity(x.r,native['owned_frame'],bad)
            else:reader.join_original_continuity(x.r,native['owned_frame'],bad)
            self.assertNotIn('party_slots',bad['fields'],defect)
            self.assertIn('original_continuity_rejected',bad['reasons']['party_slots'])

    def test_swap_public_review_commit_once_and_rollback(self):
        x=self.x;x.build();self.returned_leaf();x.gate()
        for _ in range(3):
            o=x.dispatch(x.request());x.r.check_effect(o['operation_id'],x.effect(o))
        observed={};make=x.frame
        def frames(*args,**kwargs):
            f=make(*args,**kwargs);observed[f['frame_id']]=deepcopy(f);return f
        x.frame=frames
        o=x.dispatch(x.request());self.assertEqual(o['action']['kind'],'swap')
        before=x.h.state();f=x.effect(o);event=deepcopy(x.r.event)
        def pixel(n):
            values=dict(scene=n['scene'],party_slots=n['party_slots'])
            if n['scene']=='swap_selection':values.update({'swap.window':True,'swap.selected_members':n.get('selected_members')})
            p=frame(n['frame_id'],n['clock']['captured_ms'],values)
            p['context']=deepcopy(n['binding']);p['clock']=deepcopy(n['clock']);return p
        temporal=swap_effect(pixel(o['pre_observation']),pixel(observed[o['native_steps'][-1]['frame_id']]),pixel(f),o,
            dict(o['action']['semantic'],action_id=o['action']['source_action_id']))
        self.assertEqual(temporal['reasons'],[])
        f['party_slots']=temporal['party_slots']
        # The public effect path rejects a prematurely advanced context.
        bad=deepcopy(f);bad['binding']['identity_generation']+=1
        with self.assertRaises(ValueError):x.r.check_effect(o['operation_id'],bad)
        bad=deepcopy(f);bad['party_slots'].pop('member6')
        with self.assertRaises(ValueError):x.r.check_effect(o['operation_id'],bad)
        # Failure during the real SQL transaction must preserve RAM bindings too.
        with patch.object(x.h.b.store,'save_operation',side_effect=OSError('injected_commit_failure')):
            with self.assertRaisesRegex(OSError,'injected_commit_failure'):x.r.check_effect(o['operation_id'],f)
        for k in ('cursor','pending_operation','used_actions','party_generation','card_generation','entity_bindings'):
            self.assertEqual(x.h.state().get(k),before.get(k),k)
        self.assertEqual(x.r.event,event)
        receipt=x.r.check_effect(o['operation_id'],f)
        self.assertEqual(x.r.check_effect(o['operation_id'],f),receipt)
        after=x.h.state();self.assertEqual(after['cursor'],4)
        for k in ('party_generation','card_generation'):self.assertEqual(after[k],before[k]+1)
        self.assertIsNone(x.r.event);self.assertIsNone(after['entity_bindings'])
        self.assertIsNone(after['native_v2_snapshot'])
        with self.assertRaises(Exception):x.r.request_native('old-target',f)
        save('G2-public-transaction',dict(before=before,after=after,operation=x.h.b.get_operation(o['operation_id']),
            receipt=receipt,temporal=temporal,fixture_inputs=sum('tap' in c for c in x.fake.calls),real_inputs=0))

    def test_public_attack_routes_and_policy_persistence(self):
        import test_execution_t1_v2 as original
        from execution_native_v2 import attack_observation_policy
        # Explicit isolated small plan; frozen files remain read-only. The
        # original QAB/BAA matching and actual operation writer are unchanged.
        plan=json.loads(original.T1.read_text(encoding='utf8'));plan['turns'][0]['regular_actions']=[]
        path=self.x.root/'fixture-plan.json';path.write_text(json.dumps(plan),encoding='utf8')
        with patch.object(original,'T1',path):self.x.build()
        self.returned_leaf()
        x=self.x;x.colors='BAABB'
        with self.assertRaisesRegex(ValueError,'committed_inspection_required'):
            x.r.request_native('unproven-cards-page',x.frame(scene='battle_cards'))
        inspect=x.dispatch(x.request('inspect_cards'));x.r.check_effect(inspect['operation_id'],x.effect(inspect))
        current=x.frame(scene='battle_cards');policy=dict(max_gap_ms=30,unit='ms',source_ref='fixture:controlled-clock-no-performance-claim')
        o=x.r.request_native('cards-route',current,observation_policy=policy)
        self.assertEqual(o['attack_inspection_id'],inspect['operation_id'])
        self.assertEqual(o,x.r.request_native('cards-route',current,observation_policy=policy))
        with self.assertRaisesRegex(ValueError,'idempotency_conflict'):
            x.r.request_native('cards-route',current,observation_policy=dict(policy,max_gap_ms=40))
        preview=deepcopy(o);preview['native_route']=['card_1','card_2','card_3']
        o=x.r.native_step(x.frame(preview,scene='battle_cards'))
        o=x.dispatch(o);self.assertEqual(o['native_route'],['card_1','card_2','card_3'])
        cards=[s['binding'] for s in o['native_steps']];self.assertEqual(len({c['entity_id'] for c in cards}),3)
        self.assertEqual([c['color'] for c in cards],list('BAA'))
        self.assertEqual(o['attack_observation_policy'],policy);self.assertNotIn('t1_recovery',x.h.state())
        enriched=deepcopy(o);enriched['attack_inspection']=x.h.b.get_operation(o['attack_inspection_id'])
        frames,_,_=EventTests().attack_fixture();start=o['native_steps'][-1]['returned_ms']+20
        for i,p in enumerate(frames):
            p['clock']=dict(o['native_timing']['clock'],captured_ms=start+i*20);p['context']=dict(o['context'],identity_generation=o['context']['party_generation'])
            p['operation_id']=o['operation_id']
        result=attack_window(frames,enriched,cards,max_gap_ms=30,damage_model_sha256='9'*64)
        save('G1-G3-public-attack',dict(operation=o,inspection=enriched['attack_inspection'],result=result))
        self.assertEqual(result['actual_critical'],[True]*3)
        for defect in ('missing','wrong-context'):
            bad=deepcopy(enriched)
            if defect=='missing':bad.pop('attack_inspection')
            else:bad['attack_inspection']['context']['quest_attempt_id']='other'
            self.assertEqual(attack_window(frames,bad,cards,max_gap_ms=30,damage_model_sha256='9'*64)['actual_critical'],[None]*3)
        for value in ({},dict(policy,unit='s'),dict(policy,source_ref=''),dict(policy,max_gap_ms=True)):
            with self.assertRaises(ValueError):attack_observation_policy(value)
        save('G1-G3-public-attack',dict(operation=o,cards=cards,result=result,fixture_inputs=sum('tap' in c for c in x.fake.calls),real_inputs=0))

    def test_no_lifecycle_grant_cannot_close_and_STOP_blocks_request(self):
        x=self.x;x.build();f=x.frame()
        before=len(x.fake.calls)
        with self.assertRaisesRegex(ValueError,'lifecycle_trial_required'):
            x.r.probe_t1_recovery(f)
        self.assertEqual(len(x.fake.calls),before)
        x.r.stop()
        with self.assertRaises(Exception):x.r.request_native('after-stop',f)
        self.assertEqual(len(x.fake.calls),before)

    def test_public_four_leaf_start_and_freshness_boundary(self):
        import test_execution_t1_v2 as original
        plan=json.loads(original.T1.read_text(encoding='utf8'));plan['turns'][0]['regular_actions']=[]
        path=self.x.root/'fixture-plan.json';path.write_text(json.dumps(plan),encoding='utf8')
        with patch.object(original,'T1',path):self.x.build()
        self.returned_leaf();x=self.x;x.gate()
        stale=x.frame();x.ms+=1501
        with self.assertRaises(Exception):x.r.request_native('expired',stale)
        x.gate()  # New original inspect/Back; never renew the expired snapshot.
        o=x.dispatch(x.request());self.assertEqual(o['native_route'],['attack_open','card_1','card_2','card_3'])
        self.assertEqual(o['attack_origin_observation']['scene'],'battle_attack_marker')
        f,_,_=EventTests().attack_fixture();start=o['native_steps'][-1]['returned_ms']+20
        for i,p in enumerate(f):
            p['clock']=dict(o['native_timing']['clock'],captured_ms=start+i*20)
            p['context']=dict(o['context'],identity_generation=o['context']['party_generation']);p['operation_id']=o['operation_id']
        cards=[s['binding'] for s in o['native_steps'][1:]]
        r=attack_window(f,o,cards,max_gap_ms=30,damage_model_sha256='9'*64)
        self.assertEqual(r['actual_critical'],[True]*3)
        save('G1-public-four-leaf',dict(operation=o,result=r,real_inputs=0,fixture_inputs=sum('tap' in c for c in x.fake.calls)))


class PublicationTests(unittest.TestCase):
    def setUp(self):
        import test_field_integration01 as prior
        prior.OUT=OUT
        self.p=prior.ProducerHistory();self.p._testMethodName=self._testMethodName
        self.p.setUp();self.addCleanup(self.p.doCleanups)
        p=self.p;p.s.pop('t1_recovery',None)
        p.op['attack_observation_policy']=dict(max_gap_ms=30,unit='ms',source_ref='fixture:controlled-clock')
        before=p.op['pre_observation']['frame_id']
        attack_start(p.op,p.current['clock'],'battle_attack_marker')
        # The before-Boss pixel also is the fixture's actual first-leaf frame.
        p.op['native_steps'][0]['frame_id']=before;p.op['pre_observation']['frame_id']=before

    def produce(self):
        p=self.p
        return p.adapter.produce_owned(p.r,p.f,p.reader,capture=p.h,stage='result')

    def test_no_SL_public_producer_verifier_result_policy(self):
        p=self.p;out=self.produce();d=out['packet']['diagnostics']['owned_events']
        self.assertIs(d['attack']['attack_finished'],True);self.assertIs(d['attack']['extra_finished'],True)
        # Production model hash differs from synthetic hit model: no promotion.
        self.assertEqual(d['attack']['actual_critical'],[None]*3)
        self.assertFalse(p.adapter.verify_owned(p.r,p.f,p.reader,out['envelope'],capture=p.h,stage='result')['accepted'])
        save('G3-public-no-SL',out)
        p.op.pop('attack_observation_policy')
        self.assertIn('original_attack_window_max_gap_policy_missing',self.produce()['packet']['diagnostics']['owned_events']['reasons'])
        p.op['attack_observation_policy']=dict(max_gap_ms=1,unit='ms',source_ref='fixture:gap-negative')
        d=self.produce()['packet']['diagnostics']['owned_events']
        self.assertIsNone(d['attack']['extra_finished']);self.assertIn('frame_gap_or_order_invalid',d['attack']['reasons'])

