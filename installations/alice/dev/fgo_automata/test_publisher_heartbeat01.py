"""Controlled synchronous publisher clocks; no real owner, device or registry change."""
from contextlib import ExitStack
from copy import deepcopy
import json,sys,tempfile,threading,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

APP=Path(__file__).resolve().parent
sys.path.insert(0,str(APP.parent/'codex_bridge'))
import current_t1_adapter03 as adapter
import observation_contract as contract
from current_t1_fields03 import put,sha
from test_current_t1_fields03 import fixture


class PublisherHeartbeatTests(unittest.TestCase):
    def setUp(self):
        temp=APP/'evidence/supportresume01_20261110/tmp';temp.mkdir(parents=True,exist_ok=True)
        self.folder=tempfile.TemporaryDirectory(dir=temp);self.addCleanup(self.folder.cleanup)
        self.runtime,self.frame,self.state,self.header,self.clock=fixture(Path(self.folder.name)/'case')
        self.runtime.frame_max_age_ms=lambda:5000
        self.state['handoff']['plan']=json.loads((APP/'plans/bbc-basic-np-np-q-20261105.draft.json').read_bytes())
        self.delays=[900,900];self.blocked=None;self.calls=0
        validate=self.runtime.validate_frame
        def check():
            if self.blocked:raise ValueError(self.blocked)
            return deepcopy(self.state)
        def current(frame):
            check()
            return validate(frame)
        self.runtime._check=check;self.runtime.validate_frame=current
        self.reader=SimpleNamespace(analyze=self.analyze,join_original_continuity=lambda *args:None)
        accepted={adapter.VERSION:dict(adapter_sha256=sha(adapter.__file__),verifier_id=adapter.VERIFIER_ID,
            acceptance_evidence_sha256='a'*64,evidence_kind='synthetic_test_double',fields=['scene'])}
        for p in (patch.object(adapter,'_require_owned',lambda r:None),patch.object(adapter,'_fixed',lambda r:None),
                patch.object(adapter,'_source',lambda *a:{'explicit_fixture_source':True}),
                patch.object(adapter,'join_owned_events',lambda *a,**k:None),
                patch.dict(contract.ACCEPTED_VISUAL_SOURCES,accepted,clear=True)):
            p.start();self.addCleanup(p.stop)

    def analyze(self,path,*,frame_id,stage,context,**kwargs):
        self.calls+=1;self.clock['now_ms']+=self.delays.pop(0)
        packet=dict(stage=stage,frame=dict(frame_id=frame_id,sha256=sha(path),width=2560,height=1440),
            context=deepcopy(context),resources_sha256='9'*64,status='candidate',
            diagnostics={'support_fields':[]},reasons={},
            fields={k:dict(status='unknown',value=None,evidence=[],verified_by=None)
                for k in adapter.ENVELOPE_V2['properties']['fields']['properties']})
        put(packet,'scene','support_list','explicit_fixture_not_pixels')
        return packet

    def publish(self,capture=None,stage='support'):
        return adapter.publish_owned(self.runtime,self.frame,self.reader,
            capture=capture or self.header,stage=stage)

    def test_registered_team_single_read_records_real_synchronous_activity(self):
        contract.ACCEPTED_VISUAL_SOURCES[adapter.VERSION]['stage_fields']={'team':['scene']}
        before=deepcopy(self.header)
        result=self.publish(stage='team')
        self.assertEqual(self.calls,1)
        self.assertEqual(result['envelope']['lifecycle']['heartbeat_ms'],2000)
        self.assertEqual(result['envelope']['clock'],before['clock'])
        self.assertEqual(result['envelope']['binding'],before['binding'])
        self.assertEqual(self.header,before)

    def test_single_slow_team_read_still_uses_original_five_second_frame_age(self):
        contract.ACCEPTED_VISUAL_SOURCES[adapter.VERSION]['stage_fields']={'team':['scene']}
        self.delays=[1600,900]
        result=self.publish(stage='team')
        self.assertEqual(result['envelope']['lifecycle']['heartbeat_ms'],2700)
        self.assertEqual(result['envelope']['clock'],self.header['clock'])

    def test_registered_duplicate_verification_still_rereads_and_rejects_changed_fields(self):
        contract.ACCEPTED_VISUAL_SOURCES[adapter.VERSION]['stage_fields']={'team':['scene']}
        result=self.publish(stage='team');changed=deepcopy(result['envelope'])
        changed['fields']['scene']['value']='battle_cards'
        saved={k:deepcopy(result['envelope'][k]) for k in ('binding','clock','lifecycle','frame')}
        with self.assertRaisesRegex(ValueError,'publication_differs_from_fixed_pixels_or_context'):
            adapter.verify_owned(self.runtime,self.frame,self.reader,changed,capture=saved,stage='team')
        self.assertEqual(self.calls,2)  # One original read and one duplicate-verification read.

    def test_stop_during_single_team_read_prevents_publication(self):
        contract.ACCEPTED_VISUAL_SOURCES[adapter.VERSION]['stage_fields']={'team':['scene']}
        original=self.reader.analyze
        def stopped(*args,**kwargs):
            result=original(*args,**kwargs);self.blocked='STOP';return result
        self.reader.analyze=stopped
        with self.assertRaisesRegex(ValueError,'STOP'):self.publish(stage='team')
        self.assertEqual(self.calls,1)
        self.assertFalse((Path(self.runtime.bridge.monitor_directory)/'observation.json').exists())

    def test_two_reads_over_heartbeat_limit_publish_with_actual_activity_only(self):
        before=deepcopy(self.header);result=self.publish();envelope=result['envelope']
        self.assertEqual(self.calls,2)
        self.assertEqual(self.clock['now_ms'],2900)
        self.assertEqual(envelope['lifecycle']['heartbeat_ms'],2900)
        self.assertEqual(envelope['clock'],before['clock'])
        self.assertEqual(envelope['binding'],before['binding'])
        self.assertEqual(envelope['frame'],before['frame'])
        self.assertEqual(self.header,before)
        review=contract.inspect_envelope(envelope,self.header['binding'],self.state['collector_binding']['identity'],
            self.clock,required_fields=['scene'],max_age_ms=5000)
        self.assertTrue(review['fresh'],review['blockers'])
        self.assertEqual(review['frame_age_ms'],1900)

    def test_stale_duplicate_verification_does_not_refresh_or_rewrite(self):
        result=self.publish();path=Path(result['publication_path']);original=path.read_bytes()
        saved={k:deepcopy(result['envelope'][k]) for k in ('binding','clock','lifecycle','frame')}
        self.clock['now_ms']=4600
        with self.assertRaisesRegex(ValueError,'collector_heartbeat_expired'):
            adapter.verify_owned(self.runtime,self.frame,self.reader,result['envelope'],capture=saved,stage='support')
        self.assertEqual(self.calls,2)
        self.assertEqual(saved['lifecycle']['heartbeat_ms'],2900)
        self.assertEqual(path.read_bytes(),original)

    def test_direct_duplicate_publication_cannot_restamp_existing_watermark(self):
        result=self.publish();path=Path(result['publication_path']);original=path.read_bytes()
        saved={k:deepcopy(result['envelope'][k]) for k in ('binding','clock','lifecycle','frame')}
        self.delays=[0,0];self.clock['now_ms']=3000
        with self.assertRaisesRegex(ValueError,'out_of_order_or_conflicting_frame'):
            self.publish(saved)
        self.assertEqual(path.read_bytes(),original)

    def test_initial_expired_heartbeat_is_not_revived(self):
        self.clock['now_ms']=2700
        with self.assertRaisesRegex(ValueError,'collector_heartbeat_expired'):self.publish()
        self.assertEqual(self.calls,0)

    def test_five_second_frame_limit_still_rejects_after_two_reads(self):
        self.delays=[900,4300]
        with self.assertRaisesRegex(ValueError,'frame_expired'):self.publish()
        self.assertFalse((Path(self.runtime.bridge.monitor_directory)/'observation.json').exists())

    def test_stop_or_owner_loss_during_second_read_prevents_publication(self):
        original=self.reader.analyze
        def stopped(*args,**kwargs):
            result=original(*args,**kwargs)
            if self.calls==2:self.blocked='STOP'
            return result
        self.reader.analyze=stopped
        with self.assertRaisesRegex(ValueError,'STOP'):self.publish()
        self.assertFalse((Path(self.runtime.bridge.monitor_directory)/'observation.json').exists())
        self.blocked='owner_lost'
        with self.assertRaisesRegex(ValueError,'owner_lost'):self.publish()


class SupportPreloadOrderTests(unittest.TestCase):
    def test_same_support_reader_preloads_before_capture_and_other_scene_does_not(self):
        import owned_task_loop as loop
        class CaptureReached(Exception):pass
        for support in (True,False):
            with self.subTest(support=support),ExitStack() as stack:
                order=[]
                vision=SimpleNamespace(_reader=Mock(side_effect=lambda name:order.append('support_loaded')))
                def capture(*args,**kwargs):
                    order.append('capture');raise CaptureReached()
                runtime=SimpleNamespace(event=dict(kind='entry_navigation' if support else 'battle',
                    scene='support_list' if support else 'battle_command'),
                    bridge=SimpleNamespace(monitor_directory='fixture'),_check=lambda:{'collector_binding':True},
                    session=SimpleNamespace(clock=lambda:{}),capture=capture)
                host=SimpleNamespace(stopping=threading.Event(),phase='active')
                scope=dict(device_config={'capture_encoding':'mumu_native_rgba_v1'},max_frames=1)
                for name in ('load_reader_pins','load_native_support','setup','warm_support_reader','record'):
                    stack.enter_context(patch.object(loop,name,return_value={}))
                stack.enter_context(patch.object(loop,'capture_context_reason',return_value=None))
                stack.enter_context(patch.object(loop,'capture_support',side_effect=capture))
                stack.enter_context(patch('task_bootstrap.prepare_local_grants',return_value={'trial':{'leaf_limits':{}}}))
                stack.enter_context(patch('task_bootstrap.validate_scope'))
                stack.enter_context(patch('current_t1_publication01.reader',return_value=vision))
                with self.assertRaises(CaptureReached):loop._run(runtime,host,None,'fixture',scope,None)
                self.assertEqual(order,['support_loaded','capture'] if support else ['capture'])
                if support:vision._reader.assert_called_once_with('support')
                else:vision._reader.assert_not_called()


if __name__=='__main__':unittest.main()
