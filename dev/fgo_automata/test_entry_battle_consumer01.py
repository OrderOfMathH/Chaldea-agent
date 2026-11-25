"""Synthetic contract joins only. Mocked pixels do not certify battle vision."""
import threading,unittest
from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock,patch
from execution_pages import digest
from device_session import DeviceError
import owned_task_loop as loop


class EntryBattleConsumerTests(unittest.TestCase):
    def test_original_loop_routes_only_returned_enter_to_fixed_effect_adapter(self):
        self.fixture();runtime=self.runtime
        runtime.capture=Mock(return_value=self.raw);runtime._state=lambda:{'phase':'entry'}
        runtime.session.clock=lambda:{'now_ms':1,'unit':'ms','domain_id':'OFFLINE'}
        host=SimpleNamespace(stopping=threading.Event(),phase='active',_pause=Mock())
        scope=dict(permission='supervised_t1_local',max_frames=1,device_config={'capture_encoding':'mumu_native_rgba_v1'})
        with patch('task_bootstrap.prepare_local_grants',return_value={'trial':{'leaf_limits':{'enter_quest':1},'stop_at':{'kind':'scope_success'}}}),\
             patch('task_bootstrap.validate_scope'),patch.object(loop,'setup'),patch.object(loop,'record'),\
             patch.object(loop,'load_reader_pins'),patch.object(loop,'load_native_support'),\
             patch.object(loop,'warm_support_reader'),\
             patch.object(loop,'load_native_battle_marker') as preload,\
             patch.object(loop,'capture_context_reason',return_value=None),\
             patch.object(loop,'project_entry_battle',return_value={'synthetic':'effect'}) as project,\
             patch.object(loop,'project_support') as support,\
             patch.object(loop,'consume_native',return_value={'stage':'entry'}) as consume:
            loop.run(runtime,host,None,'OFFLINE-task',scope,Mock())
        preload.assert_called_once();project.assert_called_once_with(runtime,self.raw)
        support.assert_not_called();consume.assert_called_once_with(runtime,{'synthetic':'effect'})
        host._pause.assert_called_once_with('local_frame_budget_exhausted')

    def fixture(self):
        slots={f'm{i}':i for i in range(1,7)}
        party=[dict(party_member_id=m,slot=i,svt_id=100+i) for m,i in slots.items()]
        action=dict(action_id='OFFLINE-enter',kind='enter_quest',dispatch_state='uncertain',frame_id='OFFLINE-team')
        before=dict(frame_id='OFFLINE-team',owned_frame={'sha256':'a'*64},scene='team_confirmation',
            native_evidence_kind='supervised_owned',party=party,mystic_code={'id':210,'level':10},
            selected_support={'candidate_id':'OFFLINE-friend'},quest_identity='OFFLINE-quest',
            quest_identity_source={'visual_verified':False,'kind':'player_selected_initial_entry'})
        payload=dict(action=action,observation=before)
        state=dict(entry_effect_baselines={'OFFLINE-enter':dict(payload=payload,sha256=digest(payload),status='pre_dispatch_not_effect')})
        pending=dict(action,dispatch_state='awaiting_effect')
        event={'kind':'entry_navigation'}
        runtime=SimpleNamespace(mode='production',session=SimpleNamespace(mutex=threading.RLock()),
            event=event,entry_session=SimpleNamespace(state={'pending':pending,'last_support':{'candidate_id':'OFFLINE-friend'}}),
            _check=lambda:deepcopy(state),validate_frame=Mock(),_pin_native=Mock(),
            cost_span=lambda *a:nullcontext(),hotpath_spans=[],
            verified_native_frame=Mock(side_effect=DeviceError('native_collector_directory_unbound')))
        value=dict(pinned=False,production_accepted=False,scene='battle_attack_marker',battle_context={'wave':1,'turn':1},
            controls=[],frame_id='OFFLINE-after',party_continuity=dict(party_slots=slots,enter_action=action,
                source_team_report=dict(frame_sha256='a'*64,slots=[{'slot':i,'atlas_id':100+i} for i in range(1,7)])))
        self.runtime=runtime;self.state=state;self.value=value
        self.raw={'frame_id':'OFFLINE-after','capture_started':{'now_ms':1,'unit':'ms','domain_id':'OFFLINE'}}
        self.project=Mock(side_effect=lambda *a,**kw:deepcopy(value))
        return runtime

    def invoke(self):
        with patch('execution_trial.check'),patch.object(loop,'load_native_battle_marker',
            return_value=(self.project,object(),{'code_sha256':'OFFLINE','assets_sha256':'OFFLINE'})):
            return loop.project_entry_battle(self.runtime,self.raw)

    def test_sealed_reader_and_assets_load_without_device(self):
        fn,reader,pins=loop.load_native_battle_marker()
        self.assertEqual(fn.__module__,'battle_marker03_v1');self.assertEqual(reader.assets_sha256,pins['assets_sha256'])

    def test_effect_alias_preserves_sources_without_battle_authority(self):
        self.fixture();before=deepcopy(self.state);out=self.invoke()
        self.assertEqual(out['scene'],'battle_command');self.assertEqual(out['controls'],[])
        self.assertEqual(out['purpose'],'enter_quest_effect_only');self.assertFalse(out['production_accepted'])
        self.assertNotIn('battle_rebind_projection',out)
        self.assertFalse(out['entry_effect_basis']['current_costume_pixels_verified'])
        self.assertEqual(out['quest_identity_source']['visual_verified'],False)
        self.runtime._pin_native.assert_called_once_with(out)
        self.assertEqual(self.state,before);self.assertEqual(self.runtime.event,{'kind':'entry_navigation'})
        self.assertIsNone(self.project.call_args.kwargs['role'])

    def test_original_field_api_attaches_separate_projection_to_sealed_entry(self):
        self.fixture()
        projection={'source':'ISOLATED-source-seam-only','frame_id':self.raw['frame_id']}
        self.runtime.verified_native_frame=Mock(return_value=projection)
        out=self.invoke()
        self.runtime.verified_native_frame.assert_called_once_with(self.raw,
            required_fields=['scene','battle_context','party_slots','controls'])
        self.assertEqual(out['battle_rebind_projection'],projection)
        self.assertEqual(out['source'],'owned_entry_battle_continuity')
        self.runtime._pin_native.assert_called_once_with(out)
        # Actual prepare/rebind validates all nested fields in FinishTests.

    def test_unexpected_source_failure_is_not_hidden_as_missing_fields(self):
        self.fixture()
        self.runtime.verified_native_frame.side_effect=DeviceError('STOP_or_source_changed')
        with self.assertRaisesRegex(DeviceError,'STOP_or_source_changed'):self.invoke()
        self.runtime._pin_native.assert_not_called()

    def test_missing_or_changed_baseline_and_wrong_source_refuse(self):
        for mode in ('missing','changed','source'):
            self.fixture()
            if mode=='missing':self.state['entry_effect_baselines'].clear()
            if mode=='changed':self.state['entry_effect_baselines']['OFFLINE-enter']['payload']['observation']['mystic_code']['id']=999
            if mode=='source':self.value['party_continuity']['source_team_report']['frame_sha256']='b'*64
            with self.subTest(mode=mode),self.assertRaises(ValueError):self.invoke()
            self.runtime._pin_native.assert_not_called()

    def test_unknown_party_changed_identity_borrowed_support_or_clock_pause(self):
        for mode in ('party','atlas','candidate','wave','stop'):
            self.fixture()
            if mode=='party':self.value['party_continuity']=None
            if mode=='atlas':self.value['party_continuity']['source_team_report']['slots'][0]['atlas_id']=999
            if mode=='candidate':self.runtime.entry_session.state['last_support']['candidate_id']='OTHER'
            if mode=='wave':self.value['battle_context']['turn']=2
            if mode=='stop':self.runtime.validate_frame.side_effect=[None,ValueError('STOP_or_expired')]
            with self.subTest(mode=mode),self.assertRaises(ValueError):self.invoke()
            self.runtime._pin_native.assert_not_called()

    def test_unknown_costume_stays_unknown_not_from_plan(self):
        self.fixture();row=self.state['entry_effect_baselines']['OFFLINE-enter']
        row['payload']['observation']['mystic_code']=None;row['sha256']=digest(row['payload'])
        with self.assertRaisesRegex(ValueError,'costume_unknown'):self.invoke()
        self.runtime._pin_native.assert_not_called()


if __name__=='__main__':unittest.main()
