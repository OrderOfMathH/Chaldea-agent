"""Realistic virtual latency in original injected runtime/temp Stores; no sleeps."""
from pathlib import Path
from copy import deepcopy
import sys,json,unittest
from unittest.mock import patch
APP=Path(__file__).resolve().parent;HERE=APP/'evidence/entry_continuation01_20261031/initial-card-clock-integration'
sys.path.insert(0,str(APP));variant='integrated01'
import execution_native_v2 as v2
import owned_task_loop as host
assert Path(v2.__file__).resolve()==APP/'execution_native_v2.py'
assert Path(host.__file__).resolve()==APP/'owned_task_loop.py'
from test_execution_t1_v2 import T1V2Tests as F
from test_execution_entry_trial import EntryTrialTests as E
from device_session import DeviceError


class ClockChainTests(unittest.TestCase):
    setUp=F.setUp;now=F.now;session=F.session;build=F.build;bind=F.bind;effect=F.effect
    good=E.good;nav=E.nav

    def frame(self,*args,**kwargs):
        changes=dict(kwargs.pop('changes',{}) or {})
        changes.update(region='JP',quest_identity=self.plan['quest_reentry']['quest_identity'],wave=1,turn=1)
        f=F.frame(self,*args,changes=changes,**kwargs)
        if f['scene']=='battle_cards':
            f['skill_available']={};f['target_semantics']={};f['cooldowns']={}
        elif getattr(self,'hide_marker_cards',False):
            for key in ('cards','card_evidence_frame','np','np_evidence_frame'):f.pop(key,None)
        # Capture-to-dispatch/effect checking is ~1300ms in the active system.
        # Advance the SAME monotonic clock, never rewrite any frame timestamps.
        self.ms+=getattr(self,'latency',1300)
        self.__dict__.setdefault('timeline',[]).append(dict(frame_id=f['frame_id'],scene=f['scene'],
            operation_id=f.get('operation_id'),captured_ms=f['clock']['captured_ms'],
            published_ms=f['clock']['published_ms'],before_consume_ms=self.ms,
            age_before_consume_ms=self.ms-f['clock']['captured_ms'],cards_visible=f['scene']=='battle_cards',
            cards_provided='cards' in f,skills_available_known=bool(f.get('skill_available'))))
        return f

    def consume(self,f):return host.consume_native(self.r,f)

    def request(self,scene='battle_attack_marker'):
        return self.consume(self.frame(scene=scene))['result']

    def returned(self,op):
        while op['status']!='returned':op=self.consume(self.frame(op))['result']
        return op

    def inspect(self):
        op=self.returned(self.request())
        self.assertEqual(op['action']['kind'],'inspect_cards')
        f=self.effect(op);receipt=self.consume(f)['result']
        self.inspect_frame=f;self.inspect_op=op;self.inspect_receipt=receipt
        return receipt

    def back(self):
        op=self.returned(self.request('battle_cards'))
        self.assertEqual(op['action']['kind'],'back_from_cards')
        self.consume(self.effect(op))

    def tearDown(self):
        folder=HERE/(variant+'-traces');folder.mkdir(exist_ok=True)
        if hasattr(self,'h'):
            s=self.h.state()
            data=dict(timeline=getattr(self,'timeline',[]),cursor=s['cursor'],phase=s['phase'],reason=s.get('reason'),
                used_actions=s['used_actions'],fact=s.get('native_v2_initial_card_gate'),
                synthetic_only=True,real_device_connections=0)
            (folder/(self._testMethodName+'.json')).write_text(json.dumps(data,indent=2)+'\n',encoding='utf8')

    def test_1300ms_each_frame_inspect_back_fresh_first_skill(self):
        self.build();self.inspect();before=self.inspect_frame['clock']['captured_ms']
        self.back();self.hide_marker_cards=True;op=self.request()
        self.assertEqual(op['action']['source_action_id'],self.plan['turns'][0]['regular_actions'][0]['action_id'])
        self.assertGreater(self.ms-before,6000)
        self.assertEqual(self.h.state()['native_v2_snapshot']['clock']['captured_ms'],before)
        op=self.returned(op);f=self.effect(op);self.consume(f)
        self.assertEqual(self.h.state()['cursor'],1)
        self.assertIsNone(self.h.state()['native_v2_snapshot'])
        nextop=self.request()
        self.assertEqual(nextop['action']['source_action_id'],self.plan['turns'][0]['regular_actions'][1]['action_id'])

    def test_missing_cards_use_original_reentry_and_back_not_regular_skill(self):
        self.build();self.colors='AAAAA';self.inspect();s=self.h.state()
        self.assertEqual(s['phase'],'reentry_required');self.assertEqual(s['cursor'],0)
        self.assertEqual(s['native_v2_initial_card_gate']['status'],'missing')
        self.assertEqual(self.consume(self.frame(scene='battle_cards'))['stage'],'reentry_begin')
        out=self.consume(self.nav('battle_cards','back_from_cards'))
        self.assertEqual(out['stage'],'entry')
        self.assertEqual(self.r.entry_session.state['pending']['kind'],'back_from_cards')
        self.assertEqual(self.h.state()['used_actions'],[])

    def test_unknown_selectable_commits_only_opened_page_and_pauses(self):
        self.build();op=self.returned(self.request());f=self.effect(op);f['cards'][0]['selectable']=None
        receipt=self.consume(f)['result'];s=self.h.state()
        self.assertEqual(receipt['phase'],'paused');self.assertEqual(s['cursor'],0)
        self.assertEqual(s['native_v2_initial_card_gate']['status'],'unknown')
        self.assertIsNone(s['pending_operation'])
        with self.assertRaises(ValueError):self.request()

    def test_unknown_owner_is_not_missing_or_passed(self):
        self.build();op=self.returned(self.request());f=self.effect(op);f['cards'][0]['owner']=None
        self.consume(f);s=self.h.state()
        self.assertEqual(s['phase'],'paused');self.assertEqual(s['native_v2_initial_card_gate']['status'],'unknown')
        self.assertEqual(s['used_actions'],[])

    def test_new_attempt_invalidates_initial_fact_and_requests_new_inspection(self):
        self.build();self.inspect()
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s.update(quest_attempt_id='synthetic-new-attempt',native_v2_snapshot=None,native_v2_observation=None)
            s['card_generation']+=1;self.h.b.store.save(db,s)
        self.r.task_binding['quest_attempt_id']='synthetic-new-attempt';self.bind()
        self.assertEqual(self.request()['action']['kind'],'inspect_cards')

    def test_new_hand_before_first_skill_cannot_reuse_old_pass(self):
        self.build();self.inspect()
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s['card_generation']+=1;s['native_v2_snapshot']=None
            self.h.b.store.save(db,s)
        self.bind();self.assertEqual(self.request()['action']['kind'],'inspect_cards')

    def test_expired_inspect_effect_never_records_policy_fact(self):
        self.build();op=self.returned(self.request());self.latency=1501;f=self.effect(op)
        with self.assertRaisesRegex(DeviceError,'expired'):self.consume(f)
        self.assertIsNone(self.h.state().get('native_v2_initial_card_gate'))
        self.assertEqual(self.h.state()['pending_operation'],op['operation_id'])

    def test_policy_computation_cannot_commit_after_frame_expires(self):
        self.build();op=self.returned(self.request());f=self.effect(op);original=self.h.b._match
        def delayed(*args,**kwargs):
            value=original(*args,**kwargs);self.ms+=250;return value
        with patch.object(self.h.b,'_match',side_effect=delayed):
            with self.assertRaisesRegex(DeviceError,'expired'):self.consume(f)
        self.assertIsNone(self.h.state().get('native_v2_initial_card_gate'))
        self.assertEqual(self.h.state()['pending_operation'],op['operation_id'])

    def test_stop_after_inspection_cannot_back_or_start_skill(self):
        self.build();self.inspect();fact=deepcopy(self.h.state().get('native_v2_initial_card_gate'));self.r.stop()
        with self.assertRaises(DeviceError):self.request('battle_cards')
        self.assertEqual(self.h.state().get('native_v2_initial_card_gate'),fact)
        self.assertEqual(self.h.state()['used_actions'],[])

    def test_receipt_mismatch_and_changed_visible_hand_are_rejected(self):
        self.build();self.inspect();f=self.frame(scene='battle_cards');f['cards'][0]['color']='B'
        with self.assertRaisesRegex(ValueError,'layout_or_entity_changed'):self.consume(f)
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s['native_v2_initial_card_gate']['effect_frame_sha256']='0'*64
            self.h.b.store.save(db,s)
        with self.assertRaisesRegex(ValueError,'receipt_mismatch'):self.request('battle_cards')

    def test_snapshot_ttl_stays_1500_even_with_committed_policy_fact(self):
        self.build();self.inspect();f=self.frame(scene='battle_cards')
        with self.assertRaisesRegex(ValueError,'v2_card_snapshot_expired'):
            v2.planning_view(self.r,self.h.state(),f)
        # Policy fact does not qualify as an attack/current hand snapshot.
        self.assertIsNotNone(self.h.state().get('native_v2_initial_card_gate'))


if __name__=='__main__':
    r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ClockChainTests))
    (HERE/(variant+'-summary.json')).write_text(json.dumps(dict(variant=variant,tests=r.testsRun,
        failures=[x.id() for x,_ in r.failures],errors=[x.id() for x,_ in r.errors],
        passed=r.testsRun-len(r.failures)-len(r.errors),latency_ms_per_frame=1300,
        no_frame_timestamp_rewrite=True,synthetic_only=True,real_device_connections=0,current_store_access=False),indent=2)+'\n',encoding='utf8')
    raise SystemExit(0 if r.wasSuccessful() else 1)
