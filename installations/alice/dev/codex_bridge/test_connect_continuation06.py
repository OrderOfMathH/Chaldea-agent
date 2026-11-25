"""Offline fixtures only; native 01 review and continuation, no DeviceSession."""
import json
import unittest
from unittest.mock import patch
from test_unissued_continuation06 import UnissuedTests
from task_bootstrap import write


class ConnectContinuationTests(unittest.TestCase):
    def setUp(self):
        self.f=UnissuedTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.s=self.f.s;self.b=self.f.b;self.parent=self.f.parent
        # Construct only the temporary fixture's never-bound paused state.
        self.b.store.stop_file.unlink()
        self.f.entry.update(pending=None,retreat_count=0,reentry_count=0)
        self.f.entry['contract']['support_snapshot']={'sha256':'offline-test'}
        write(self.f.entry_folder/'state.json',self.f.entry)
        with self.b.store.transaction() as db:
            st=self.b.store.state(db)
            for key in ('owned_runtime','supervised_trial'):st.pop(key,None)
            st.update(phase='paused',reason='pause_at_boundary')
            st['continuation_checkpoint']['verified_checkpoint']['entry_state']=self.f.entry
            self.b.store.save(db,st)
        self.events=[dict(event='command_requested',sequence=1,argv=['manager','info','-v','all']),
            dict(event='command_timeout',sequence=1),dict(event='connect_failed'),dict(event='disconnected')]
        self.log()
    def log(self):
        self.f.log.write_text(''.join(json.dumps(dict(e,session_id='offline-owner'))+'\n' for e in self.events))
    def create(self):return self.s.create_unissued_entry_continuation(self.parent,'connect-once','OFFLINE-connect-failure')
    def test_native_continuation_and_duplicate_preserve_source(self):
        r=self.create();self.assertTrue(r['task_created']);self.assertEqual(r['target_task_id'],self.create()['target_task_id'])
        view=self.s.task_status(r['target_task_id'])
        self.assertEqual(view['progress']['game_actions'],1)
        self.assertEqual(view['progress']['quest_attempt_id'],self.s.task_status(self.parent)['progress']['quest_attempt_id'])
        self.assertFalse(self.b.store.stop_file.exists())
        self.assertEqual(self.s.task_status(self.parent)['progress']['status'],'paused')
    def test_lost_reply_inspects_without_second_initializer(self):
        original=self.s.executor.start_unissued_entry_continuation
        def lost(*args):original(*args);raise TimeoutError('offline reply lost')
        with patch.object(self.s.executor,'start_unissued_entry_continuation',side_effect=lost) as call:
            a=self.create();self.create();self.assertEqual(call.call_count,1)
        self.assertTrue(self.s.inspect_entry_continuation('connect-once')['task_created'])
        self.assertEqual(self.create()['target_task_id'],a['target_task_id'])
    def test_missing_journal_command_blocks(self):
        self.events[0]['sequence']=2;self.log()
        with self.assertRaisesRegex(ValueError,'complete_connect_journal'):self.create()
    def test_input_event_blocks(self):
        self.events.insert(-1,dict(event='input_dispatch'));self.log()
        with self.assertRaises(ValueError):self.create()
    def test_current_reservation_blocks(self):
        with self.b.store.transaction() as db:self.b.store.event(db,'trial_leaf_reserved',request_id='current')
        with self.assertRaisesRegex(ValueError,'reserved_input'):self.create()
    def test_new_STOP_invalidates_reuse(self):
        self.create();self.b.store.stop_file.touch()
        with self.assertRaises(ValueError):self.create()

    def test_already_verified_configuration_checkpoint_is_preserved(self):
        self.f.entry['phase']='team_preparation';write(self.f.entry_folder/'state.json',self.f.entry)
        with self.b.store.transaction() as db:
            st=self.b.store.state(db)
            st['continuation_checkpoint']['verified_checkpoint']['entry_state']=self.f.entry
            self.b.store.save(db,st)
        r=self.create();child=self.s._bridge(r['target_task_id']).get_state()
        from pathlib import Path
        entry=json.loads((Path(child['entry_session_path'])/'state.json').read_bytes())
        self.assertEqual(entry['phase'],'team_preparation');self.assertIsNone(entry['pending'])
        self.assertEqual(child['quest_attempt_id'],self.b.get_state()['quest_attempt_id'])

    def test_changed_configuration_phase_cannot_replace_verified_checkpoint(self):
        self.f.entry['phase']='team_preparation';write(self.f.entry_folder/'state.json',self.f.entry)
        with self.assertRaisesRegex(ValueError,'original_team_checkpoint'):self.create()

    def test_battle_checkpoint_cannot_enter_connect_continuation(self):
        self.f.entry['phase']='battle';write(self.f.entry_folder/'state.json',self.f.entry)
        with self.b.store.transaction() as db:
            st=self.b.store.state(db);st['continuation_checkpoint']['verified_checkpoint']['entry_state']=self.f.entry
            self.b.store.save(db,st)
        with self.assertRaisesRegex(ValueError,'uncertain_entry_ticket'):self.create()

if __name__=='__main__':unittest.main()
