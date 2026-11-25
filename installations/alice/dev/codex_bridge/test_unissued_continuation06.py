"""Original 01 unissued proof on offline logs, no session/device/model."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from pathlib import Path
from test_entry_continuation06 import ContinuationTests
from task_service import TaskService
from task_bootstrap import write
from store import Store
from legacy import digest


class UnissuedTests(unittest.TestCase):
    def setUp(self):
        self.f=ContinuationTests();self.f.setUp();self.addCleanup(self.f.doCleanups);self.s=self.f.s
        checkpoint=self.f.commit_fixture()
        with patch.object(self.s.executor,'start_entry_continuation',side_effect=self.f.initializer_fixture,create=True):self.parent=self.f.create()['target_task_id']
        self.b=self.s._bridge(self.parent)
        with self.b.store.transaction() as db:
            st=self.b.store.state(db);st['supervised_trial']={'used':0};st['owned_runtime']={'owner':{'device_session_id':'offline-owner'},'pending':None};st['entry_progress']={'reason':'dispatch_uncertain_no_retry: reentry_stop_or_expiry_at_native_boundary'}
            # The explicit substitute initializer must preserve the original
            # verified checkpoint, as the native 01 initializer does.
            st['continuation_checkpoint']=deepcopy(checkpoint)
            self.b.store.save(db,st);self.entry_folder=Path(st['entry_session_path'])
        self.entry=json.loads((self.entry_folder/'state.json').read_text())
        self.pending=dict(kind='team_change_formation',action_id='never-issued-team-button',dispatch_state='uncertain')
        self.entry['pending']=self.pending;write(self.entry_folder/'state.json',self.entry)
        write(self.s.path(self.parent)/'owner01/events.jsonl',{})
        self.log=self.s.path(self.parent)/'owner01/events.jsonl';self.log.write_text(json.dumps(dict(event='disconnected',session_id='offline-owner'))+'\n')
        self.s.stop_task(self.parent);self.calls=0
    def create(self):return self.s.create_unissued_entry_continuation(self.parent,'unissued-c-1','offline-same-button-new-frame')
    def initializer(self,parent,target,review):
        self.calls+=1
        with self.b.store.connect() as db:st=deepcopy(self.b.store.state(db))
        folder=self.s.path(target)/'entry';restored=deepcopy(self.entry);restored['pending']=None;restored['phase']='team';write(folder/'state.json',restored)
        st.update(task_id=target,phase='entry',entry_session_path=str(folder),continuation_parent=dict(task_id=parent,action_id=review['action_id'],
            reconciliation_request_id='unissued:'+digest(review),receipt_sha256=digest(review)))
        for key in ('owned_runtime','supervised_trial','t1_lifecycle_trial','temporary_support_policy','player_entry_declaration'):st.pop(key,None)
        dest=Store(self.s.path(target))
        with dest.transaction() as db:dest.save(db,st)
    def test_original_unissued_proof_allows_inherited_one_input(self):
        with patch.object(self.s.executor,'start_unissued_entry_continuation',side_effect=self.initializer,create=True):
            r=self.create();again=self.create()
        self.assertTrue(r['task_created']);self.assertEqual(r['target_task_id'],again['target_task_id']);self.assertEqual(self.calls,1)
        view=TaskService(self.s.directory).task_status(r['target_task_id'])
        self.assertEqual(view['progress']['game_actions'],1);self.assertEqual(view['shared_budget']['used']['max_inputs'],1)
        self.assertEqual(view['progress']['quest_attempt_id'],self.s.task_status(self.parent)['progress']['quest_attempt_id'])
        self.assertTrue(self.b.store.stop_file.exists());self.assertEqual(json.loads((self.entry_folder/'state.json').read_text())['pending'],self.pending)
    def test_added_current_dispatch_is_not_unissued(self):
        with self.b.store.transaction() as db:
            st=self.b.store.state(db);st['game_actions']=2;self.b.store.save(db,st)
        with self.assertRaisesRegex(ValueError,'reserved_input'):self.create()
    def test_any_input_dispatch_log_blocks(self):
        self.log.write_text(json.dumps(dict(event='input_dispatch',session_id='offline-owner'))+'\n'+json.dumps(dict(event='disconnected',session_id='offline-owner'))+'\n')
        with self.assertRaisesRegex(ValueError,'input_boundary'):self.create()
    def test_missing_initializer_no_fake_creation(self):
        with patch.object(self.s.executor,'start_unissued_entry_continuation',None,create=True):r=self.create()
        self.assertFalse(r['task_created']);self.assertEqual(r['status'],'blocked')
    def test_lost_reply_only_inspects_same_target(self):
        def lost(*args):self.initializer(*args);raise TimeoutError('offline lost reply')
        with patch.object(self.s.executor,'start_unissued_entry_continuation',side_effect=lost,create=True):
            a=self.create();b=self.create()
        self.assertEqual(self.calls,1);self.assertEqual(a['target_task_id'],b['target_task_id'])
        recovered=TaskService(self.s.directory).inspect_entry_continuation('unissued-c-1')
        self.assertTrue(recovered['task_created']);self.assertEqual(recovered['target_task_id'],a['target_task_id'])
    def test_changed_authority_same_request_rejected(self):
        with patch.object(self.s.executor,'start_unissued_entry_continuation',None,create=True):self.create()
        with self.assertRaisesRegex(ValueError,'authority_conflict'):
            self.s.create_unissued_entry_continuation(self.parent,'unissued-c-1','different-ref')
    def test_changed_owner_log_cannot_reuse_proof(self):
        with patch.object(self.s.executor,'start_unissued_entry_continuation',None,create=True):self.create()
        with self.log.open('a') as stream:stream.write(json.dumps(dict(event='late-record',session_id='offline-owner'))+'\n')
        with self.assertRaisesRegex(ValueError,'owner_log_changed'):self.create()


if __name__=='__main__':unittest.main()
