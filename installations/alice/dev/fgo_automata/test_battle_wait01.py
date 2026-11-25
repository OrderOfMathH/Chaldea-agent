"""Bounded ordinary-battle waits on the original Store with simulated captures."""
from copy import deepcopy
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import tempfile,threading,unittest
from unittest.mock import patch,Mock
import test_basic_demo01 as basic
import owned_task_loop as loop
from device_session import DeviceError

APP=Path(basic.__file__).parent

class BattleWaitTests(unittest.TestCase):
    now=basic.BasicTests.now
    session=basic.BasicTests.session
    build=basic.BasicTests.build
    bind=basic.BasicTests.bind
    frame=basic.BasicTests.frame
    request=basic.BasicTests.request
    dispatch=basic.BasicTests.dispatch
    gate=basic.BasicTests.gate
    effect=basic.BasicTests.effect

    def setUp(self):
        folder=APP/'evidence/battleprepare01/tmp';folder.mkdir(parents=True,exist_ok=True)
        setting=patch.object(tempfile,'tempdir',str(folder.resolve()));setting.start();self.addCleanup(setting.stop)
        basic.BasicTests.setUp(self)

    def missing(self,required=None):
        required=required or ['scene','battle_context','party_slots']
        return dict(required_fields=required,field_review={k:dict(status='unknown',reasons=['unknown']) for k in required})

    def test_original_projection_only_fresh_plain_unknown_can_wait(self):
        self.build();raw=self.r.capture('synthetic-unknown')
        for mode in ('unknown','unaccepted','unbound','expired','uncertain'):
            detail=self.missing();reason='trusted_current_v2_fields_unavailable'
            if mode=='unaccepted':detail['field_review']['scene']['reasons']=['producer_not_accepted']
            if mode=='unbound':reason='native_collector_directory_unbound';detail=None
            if mode=='expired':reason='trusted_current_v2_observation_not_fresh';detail=['frame_expired']
            with patch.object(self.r,'mode','production'),patch('current_t1_publication01.publish',return_value={'synthetic':True}), \
                 patch.object(self.r,'verified_native_frame',side_effect=DeviceError(reason,detail)):
                if mode=='uncertain':
                    state=self.h.state();state['pending_operation']='uncertain-op'
                    with patch.object(self.r,'_check',return_value=state),patch.object(self.h.b,'get_operation',return_value=dict(status='uncertain',action={'kind':'skill'})):
                        self.assertEqual(loop.project_current_battle_frame(self.r,raw)['status'],'blocked')
                elif mode=='expired':
                    with self.assertRaisesRegex(DeviceError,'not_fresh'):loop.project_current_battle_frame(self.r,raw)
                else:self.assertEqual(loop.project_current_battle_frame(self.r,raw)['status'],'observation_wait' if mode=='unknown' else 'blocked')
        self.assertEqual(self.h.state()['cursor'],0)
        self.assertFalse(any('tap' in c for c in self.fake.calls))

    def start_pending(self):
        self.build();self.gate();op=self.dispatch(self.request())
        return op

    def run_loop(self,op,projections,on_publish=None):
        host=SimpleNamespace(stopping=threading.Event(),phase='active',_pause=Mock())
        scope=dict(max_frames=len(projections),permission='supervised_t1_local',device_config={})
        original_capture=self.r.capture;current=[];remaining=iter(projections)
        def fresh_capture(request_id):
            with patch.object(self.r,'capture',original_capture):native=self.effect(op)
            current.append(native);return native['owned_frame']
        def projection(raw):
            result=deepcopy(next(remaining))
            if result['status']=='projected':result['native_frame']=current[-1]
            return result
        events=[]
        def publish(service,task,name,**kw):
            events.append((name,deepcopy(kw)))
            if on_publish:on_publish(host,name)
        with ExitStack() as stack:
            for name in ('load_reader_pins','setup','record'):
                stack.enter_context(patch.object(loop,name,return_value={}))
            stack.enter_context(patch.object(loop,'capture_context_reason',return_value=None))
            stack.enter_context(patch('task_bootstrap.prepare_local_grants',return_value={'trial':{}}))
            stack.enter_context(patch('task_bootstrap.validate_scope'))
            capture=stack.enter_context(patch.object(self.r,'capture',side_effect=fresh_capture))
            stack.enter_context(patch.object(self.r,'project_current_battle_frame',side_effect=projection))
            loop._run(self.r,host,None,'synthetic-task',scope,publish)
        return host,events,capture.call_count

    def wait(self):return dict(status='observation_wait',reason='trusted_current_v2_fields_unavailable',missing_fields=self.missing())

    def test_unknown_then_fresh_original_effect_commits_once_without_repeating_input(self):
        op=self.start_pending();before=self.h.state();count=sum('tap' in c for c in self.fake.calls)
        def current(host,name):
            if name=='battle_observation_wait':
                self.assertEqual(self.h.state()['cursor'],before['cursor'])
                self.assertEqual(self.h.b.get_operation(op['operation_id']),op)
        host,events,captures=self.run_loop(op,[self.wait(),dict(status='projected')],current)
        self.assertEqual(captures,2);self.assertEqual(sum('tap' in c for c in self.fake.calls),count)
        self.assertEqual(self.h.state()['cursor'],1)
        self.assertEqual(self.h.state()['used_actions'],[op['action']['source_action_id']])
        self.assertEqual(host._pause.call_args.args,('local_frame_budget_exhausted',))

    def test_exhaustion_retains_pending_cursor_and_requires_review(self):
        op=self.start_pending();before=self.h.state();count=sum('tap' in c for c in self.fake.calls)
        host,events,captures=self.run_loop(op,[self.wait(),self.wait()])
        self.assertEqual(captures,2);self.assertEqual(self.h.b.get_operation(op['operation_id']),op)
        for key in ('cursor','used_actions','pending_operation'):self.assertEqual(self.h.state()[key],before[key])
        self.assertEqual(sum('tap' in c for c in self.fake.calls),count)
        host._pause.assert_called_once_with('local_frame_budget_exhausted_pending_effect',reconcile=True)

    def test_stop_after_unknown_prevents_further_capture_or_input(self):
        op=self.start_pending();before=self.h.state()
        count=sum('tap' in c for c in self.fake.calls)
        def stop(host,name):
            if name=='battle_observation_wait':host.stopping.set()
        host,events,captures=self.run_loop(op,[self.wait(),self.wait()],stop)
        self.assertEqual(captures,1);self.assertEqual(self.h.state()['cursor'],before['cursor'])
        self.assertEqual(self.h.b.get_operation(op['operation_id']),op)
        self.assertEqual(sum('tap' in c for c in self.fake.calls),count)
        host._pause.assert_not_called()

if __name__=='__main__':unittest.main()
