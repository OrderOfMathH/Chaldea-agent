"""Policy routing only; mocked owner evidence is explicitly not a live frame."""
import sys,threading,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
APP=Path(__file__).resolve().parent
sys.path[:0]=[str(APP.parent),str(APP.parent/'codex_bridge')]
from alice_t1_vision import consume_owned,PROFILE

class PolicyRouteTests(unittest.TestCase):
    def setup_route(self,phase='entry',kind='entry_navigation',scene='support_list'):
        state=dict(phase=phase,temporary_support_policy={'expired':True})
        runtime=SimpleNamespace(session=SimpleNamespace(mutex=threading.RLock()),
            validate_frame=Mock(),_state=lambda:state)
        reader=SimpleNamespace(analyze=Mock(return_value=dict(diagnostics=dict(t1={}))))
        frame=dict(runtime_event=dict(layout_id=PROFILE,kind=kind,scene=scene),task_binding={},
            original_path='synthetic-not-read',frame_id='synthetic',source='synthetic_test_double',
            capture_started={},consumer_readable={})
        return runtime,reader,frame

    def test_battle_T2_does_not_consume_expired_support_policy(self):
        for phase in ('regular','succeeded','completed'):
            runtime,reader,frame=self.setup_route(phase,kind='ordinary_attack',scene='battle_command')
            with patch('support_debug_scope.effective',side_effect=ValueError('expired')) as effective:
                result=consume_owned(runtime,frame,reader)
                effective.assert_not_called()
            self.assertNotIn('support_snapshot',reader.analyze.call_args.kwargs)
            self.assertFalse(result['execution_eligible']);self.assertFalse(result['native_effect_commit'])
            self.assertEqual(runtime.validate_frame.call_count,2)

    def test_terminal_stale_navigation_kind_does_not_request_override(self):
        for phase in ('succeeded','completed','failed','stopped','uncertain'):
            runtime,reader,frame=self.setup_route(phase)
            with patch('support_debug_scope.effective',side_effect=ValueError('terminal')) as effective:
                consume_owned(runtime,frame,reader);effective.assert_not_called()

    def test_active_support_navigation_still_requires_valid_effective(self):
        for scene in ('support_list','support_details','team_confirmation'):
            runtime,reader,frame=self.setup_route(scene=scene)
            with patch('support_debug_scope.effective',return_value={'synthetic':'policy'}) as effective:
                consume_owned(runtime,frame,reader);effective.assert_called_once_with(runtime)
            self.assertEqual(reader.analyze.call_args.kwargs['support_snapshot'],{'synthetic':'policy'})
            runtime,reader,frame=self.setup_route(scene=scene)
            with patch('support_debug_scope.effective',side_effect=ValueError('expired')):
                with self.assertRaisesRegex(ValueError,'expired'):consume_owned(runtime,frame,reader)
            reader.analyze.assert_not_called()

    def test_STOP_and_expired_original_frame_still_reject(self):
        for reason in ('STOP','frame_expired'):
            runtime,reader,frame=self.setup_route('succeeded',kind='read_only',scene='battle_command')
            runtime.validate_frame.side_effect=ValueError(reason)
            with self.assertRaisesRegex(ValueError,reason):consume_owned(runtime,frame,reader)
            reader.analyze.assert_not_called()

    def test_late_frame_expiration_still_rejects_after_read(self):
        runtime,reader,frame=self.setup_route('succeeded',kind='read_only',scene='battle_command')
        runtime.validate_frame.side_effect=[None,ValueError('frame_expired_after_read')]
        with self.assertRaisesRegex(ValueError,'expired_after_read'):consume_owned(runtime,frame,reader)
        reader.analyze.assert_called_once()

if __name__=='__main__':unittest.main()
