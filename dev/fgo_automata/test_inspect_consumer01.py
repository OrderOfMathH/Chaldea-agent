"""Current-source consumer contracts with explicit synthetic pixel/Store doubles."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock,patch
import threading,unittest
import owned_task_loop as loop


class InspectConsumerTests(unittest.TestCase):
    def fixture(self):
        self.state={'cursor':0,'used_actions':[]};self.op={'action':{'kind':'inspect_cards'},'status':'returned'}
        self.raw={'frame_id':'OFFLINE-frame','sha256':'a'*64}
        self.result=dict(continuity={'frame_id':self.raw['frame_id'],'frame_sha256':self.raw['sha256'],
            'inspect_operation_id':'OFFLINE-op'},cards=[dict(slot=i,owner=None,color='Q',selectable=None,entity_id=None) for i in range(1,6)],
            pinned=False,accepted=False,production_accepted=False,physical_entities_created=False,device_dispatch=False,unknown=[])
        self.runtime=SimpleNamespace(mode='production',session=SimpleNamespace(mutex=threading.RLock(),clock=lambda:{'unit':'ms','now_ms':100}),
            _check=lambda:deepcopy(self.state),event={'event_id':'OFFLINE-event'},validate_frame=Mock(),_pin_native=Mock(),
            bridge=SimpleNamespace(get_operation=lambda op:deepcopy(self.op)))
        self.fn=Mock(side_effect=lambda *a,**k:deepcopy(self.result));self.log=Mock()
    def invoke(self,stage='inspect_effect'):
        with patch('execution_trial.check'),patch.object(loop,'load_initial_inspect_reader',
            return_value=(self.fn,object(),{'inspect_card_skill03_v2':'OFFLINE'},{})),patch.object(loop,'record',self.log):
            return loop.read_initial_inspect(self.runtime,self.raw,'OFFLINE-op',stage=stage)
    def test_pins_load_actual_modules_without_devices(self):
        fn,reader,pins,battle=loop.load_initial_inspect_reader()
        self.assertEqual(fn.__module__,'inspect_card_skill03_v2');self.assertEqual(len(pins),4)
        self.assertEqual(reader.assets_sha256,battle['assets_sha256'])
    def test_once_only_candidate_preserves_null_and_original_operation(self):
        self.fixture();before=deepcopy(self.state);op=deepcopy(self.op);r=self.invoke()
        self.fn.assert_called_once();self.runtime._pin_native.assert_not_called()
        self.assertEqual(r['status'],'blocked');self.assertFalse(r['effect_committed']);self.assertFalse(r['game_input'])
        self.assertTrue(all(c['entity_id'] is None and c['selectable'] is None for c in r['candidate']['cards']))
        self.assertEqual(self.state,before);self.assertEqual(self.op,op);self.log.assert_called_once()
    def test_bad_source_or_invented_selectability_rejected_before_log(self):
        for field in ('frame','sha','accepted','selected','entity'):
            self.fixture()
            if field=='frame':self.result['continuity']['frame_id']='other'
            if field=='sha':self.result['continuity']['frame_sha256']='other'
            if field=='accepted':self.result['accepted']=True
            if field=='selected':self.result['cards'][0]['selectable']=True
            if field=='entity':self.result['cards'][0]['entity_id']='guessed'
            with self.subTest(field=field),self.assertRaises(ValueError):self.invoke()
            self.log.assert_not_called();self.runtime._pin_native.assert_not_called()
    def test_back_requires_original_commit_and_has_no_input(self):
        self.fixture()
        with self.assertRaisesRegex(ValueError,'original_operation'):self.invoke('back')
        self.fn.assert_not_called();self.op['status']='effect_confirmed'
        self.assertEqual(self.invoke('back')['status'],'blocked')
        self.assertEqual(self.fn.call_args.kwargs['stage'],'back')
    def test_STOP_stale_or_changed_state_never_logs_candidate(self):
        for why in ('STOP','stale','state'):
            self.fixture()
            if why=='state':
                def changed(*a,**kw):self.state['cursor']=1;return deepcopy(self.result)
                self.fn.side_effect=changed
            else:self.runtime.validate_frame.side_effect=ValueError(why)
            with self.subTest(why=why),self.assertRaises(ValueError):self.invoke()
            self.log.assert_not_called();self.runtime._pin_native.assert_not_called()


if __name__=='__main__':unittest.main()
