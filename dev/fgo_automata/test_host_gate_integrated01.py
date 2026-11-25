"""Targeted host routing tests in original injected runtime/temp Stores only."""
from pathlib import Path
from types import SimpleNamespace
from copy import deepcopy
import sys,json,threading,unittest
from unittest.mock import Mock,patch

APP=Path(__file__).resolve().parent
HERE=APP/'evidence/entry_continuation01_20261031/host-gate-integration'
variant='integrated01'
sys.path.insert(0,str(APP))
import owned_task_loop as hostloop
assert Path(hostloop.__file__).resolve()==(APP/'owned_task_loop.py').resolve()
from test_execution_t1_v2 import T1V2Tests as Fixture
from device_session import DeviceError


class HostProposalTests(unittest.TestCase):
    setUp=Fixture.setUp;now=Fixture.now;session=Fixture.session
    build=Fixture.build;bind=Fixture.bind;frame=Fixture.frame;effect=Fixture.effect

    def consume(self,f):return hostloop.consume_native(self.r,f)

    def request(self,scene='battle_attack_marker'):
        return self.consume(self.frame(scene=scene))['result']

    def commit(self,op):
        while op['status']!='returned':op=self.consume(self.frame(op))['result']
        receipt=self.consume(self.effect(op))['result']
        self.assertEqual(receipt['status'],'effect_committed')
        return op

    def initial_gate(self):
        op=self.request();self.assertEqual(op['action']['kind'],'inspect_cards');self.commit(op)
        op=self.request('battle_cards');self.assertEqual(op['action']['kind'],'back_from_cards');self.commit(op)

    def test_host_schedules_gate_then_two_skills_without_reinspection(self):
        self.build();self.initial_gate()
        for i in range(2):
            op=self.request()
            self.assertEqual(op['action']['source_action_id'],self.plan['turns'][0]['regular_actions'][i]['action_id'])
            self.commit(op)
        self.assertEqual(self.h.state()['cursor'],2)
        self.assertEqual(len(self.h.state()['used_actions']),2)

    def test_pending_attack_is_dispatched_never_backed_out(self):
        self.build()
        # Only test host pending precedence; original attack validation is not mocked into success.
        op=dict(operation_id='synthetic-existing-attack',status='intent',action=dict(kind='attack'))
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s['pending_operation']=op['operation_id'];self.h.b.store.save(db,s)
        with patch.object(self.r.bridge,'get_operation',return_value=op),patch.object(self.r,'native_step',return_value={'still_pending':True}) as step,patch.object(self.r,'request_native') as request:
            out=self.consume(self.frame(scene='battle_cards'))
        self.assertEqual(out['stage'],'native_leaf');step.assert_called_once();request.assert_not_called()

    def test_uncommitted_card_page_cannot_request_back(self):
        self.build()
        with self.assertRaisesRegex(ValueError,'committed_inspection'):
            self.request('battle_cards')

    def test_missing_cards_reaches_original_reentry_branch(self):
        self.build();self.colors='AAAAA';self.initial_gate()
        out=self.request();self.assertEqual(out['status'],'reentry_required')
        self.assertEqual(self.h.state()['cursor'],0)

    def test_inspect_and_back_need_real_effect_before_next(self):
        self.build();op=self.request()
        self.assertEqual(op['action']['kind'],'inspect_cards')
        with patch.object(self.r,'request_native') as request:
            self.consume(self.frame(op))
            request.assert_not_called()
        self.assertIsNone(self.h.state().get('native_v2_snapshot'))

    def test_after_swap_pause_then_existing_bind_event_keeps_cursor(self):
        self.build();self.initial_gate();completed=[]
        for _ in range(4):
            op=self.commit(self.request());completed.append(op['action']['source_action_id'])
        self.assertEqual(op['action']['kind'],'swap');self.assertIsNone(self.r.event)
        self.assertEqual(hostloop.capture_context_reason(self.r),'current_event_rebind_required_before_capture')
        progress=deepcopy({k:self.h.state()[k] for k in ('quest_attempt_id','cursor','used_actions','party_generation','card_generation')})
        self.bind()  # Original bind_event API, from this fixture's explicit synthetic identities.
        self.assertIsNone(hostloop.capture_context_reason(self.r))
        self.assertEqual(progress,{k:self.h.state()[k] for k in progress})
        nextop=self.request()
        self.assertEqual(nextop['action']['source_action_id'],self.plan['turns'][0]['regular_actions'][4]['action_id'])
        self.assertNotIn(nextop['action']['source_action_id'],completed)

    def test_run_pauses_before_capture_when_entry_invalidated_event(self):
        self.build();self.r.event=None
        host=SimpleNamespace(stopping=threading.Event(),phase='active',_pause=Mock())
        scope=dict(permission='supervised_t1_local',max_frames=1)
        with patch('task_bootstrap.prepare_local_grants',return_value={}),patch('task_bootstrap.validate_scope'),patch.object(hostloop,'setup'),patch.object(self.r,'capture',side_effect=AssertionError('must not capture')) as capture:
            hostloop.run(self.r,host,None,'synthetic-task',scope,Mock())
        capture.assert_not_called()
        host._pause.assert_called_once_with('current_event_rebind_required_before_capture',reconcile=False)

    def test_old_generation_context_cannot_capture_or_rewrite_itself(self):
        self.build();self.r.event['card_generation']-=1;old=deepcopy(self.r.event)
        self.assertEqual(hostloop.capture_context_reason(self.r),'current_event_generation_rebind_required_before_capture')
        self.assertEqual(old,self.r.event)

    def test_stop_rejected_before_any_capture(self):
        self.build();self.r.stop()
        with patch.object(self.r,'capture') as capture:
            with self.assertRaises(DeviceError):hostloop.capture_context_reason(self.r)
            capture.assert_not_called()

    def test_producer_missing_pauses_even_with_valid_context(self):
        self.build();self.r.mode='production'
        self.assertEqual(hostloop.capture_context_reason(self.r),'battle_native_producer_binding_required_before_capture')

    def test_new_attempt_does_not_inherit_trial(self):
        self.build();self.r.mode='production';self.r.bridge.monitor_directory=str(self.root/'synthetic-monitor')
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s['collector_binding']={'directory':self.r.bridge.monitor_directory};self.h.b.store.save(db,s)
        with self.assertRaisesRegex(ValueError,'supervised_trial_required'):hostloop.capture_context_reason(self.r)

    def test_expired_hand_pauses_without_reinspect_or_reusing_entities(self):
        self.build();self.initial_gate();self.ms+=1501
        with self.assertRaisesRegex(ValueError,'v2_card_snapshot_expired'):self.request()
        self.assertIsNone(self.h.state()['pending_operation'])


if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(HostProposalTests))
    (HERE/(variant+'-summary.json')).write_text(json.dumps(dict(variant=variant,source=str(Path(hostloop.__file__).resolve()),
        tests=result.testsRun,passed=result.testsRun-len(result.failures)-len(result.errors),
        failures=[x.id() for x,_ in result.failures],errors=[x.id() for x,_ in result.errors],
        synthetic_only=True,current_store_access=False,real_device_connections=0),indent=2)+'\n',encoding='utf8')
    sys.exit(0 if result.wasSuccessful() else 1)
