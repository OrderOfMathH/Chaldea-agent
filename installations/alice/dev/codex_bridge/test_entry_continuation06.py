"""Contract substitute only. No original game/owner or pixel acceptance calls."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest
import shutil
import os
from unittest.mock import patch
from legacy import digest
from store import Store
from task_bootstrap import write
from task_service import TaskService
from test_local_scope06 import ScopeTests

ARCHIVE=None


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        self.f=ScopeTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.s=self.f.s;self.t=self.f.t;self.parent=self.t['task_id'];self.b=self.s._bridge(self.parent)
        self.pending=dict(action_id='synthetic-selected-once',kind='select_support',dispatch_state='awaiting_effect')
        self.entry=dict(phase='support',pending=self.pending,context={'synthetic_attempt':'unchanged'},contract={'test_only':True},last_support={'candidate_id':'fixture-candidate'})
        self.entry_folder=self.s.path(self.parent)/'entry-test';write(self.entry_folder/'state.json',self.entry)
        with self.b.store.transaction() as db:
            st=self.b.store.state(db);st.update(entry_session_path=str(self.entry_folder),native_v2_dispatches=1,game_actions=1)
            self.b.store.save(db,st);self.b.store.event(db,'trial_leaf_reserved',request_id=self.pending['action_id'],receipt={'role':'select_support'},costs={})
        with self.s.registry.transaction() as db:
            t=self.s._row(db,self.parent);t['session_reserved_ms']=200000;self.s._save(db,t)
        self.s.stop_task(self.parent);self.calls=0
        self.addCleanup(self.archive)
    def archive(self):
        if ARCHIVE is None:return
        out=Path(ARCHIVE)/self._testMethodName;out.mkdir(parents=True);mapping={}
        for n,p in enumerate(sorted(self.s.directory.rglob('*'))):
            if p.is_file() and p.name!='endpoint.json':
                name=f'{n:04d}'+p.suffix;shutil.copyfile(p,out/name)
                mapping[p.relative_to(self.s.directory).as_posix()]=dict(file=name,sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        write(out/'archive-map.json',mapping)
    def request(self):
        return self.s.request_entry_effect_reconciliation(self.parent,'effect-1',self.pending['action_id'],digest(self.pending),'offline','synthetic-authority')
    def commit_fixture(self):
        request=self.request();verified_entry=deepcopy(self.entry);verified_entry.update(phase='team',pending=None)
        frame=self.s.path(self.parent)/'offline-frame.bin';frame.write_bytes(b'contract_fixture_not_game_image')
        stamp=self.f.f.c.now();clock=dict(stamp)
        receipt=dict(schema='automata-entry-effect-reconciliation01-1',**{k:request[k] for k in ('request_id','action_id','pending_sha256','task_binding','original_pending')},
            outcome='support_selected_team_verified',verified_checkpoint={'entry_state':verified_entry},
            evidence=dict(schema='automata-entry-effect-evidence01-1',source='owned_verified_team',owner={'test_only':True},
                verifier='offline_contract_substitute',frames=[dict(frame_id='synthetic',original_path=str(frame),sha256=hashlib.sha256(frame.read_bytes()).hexdigest(),
                    capture_started=clock,consumer_readable=clock,verified_at=clock)]))
        with self.b.store.transaction() as db:
            st=self.b.store.state(db);st['entry_effect_reconciliations']={'effect-1':receipt};self.b.store.save(db,st)
        return receipt
    def initializer_fixture(self,parent,target,receipt):
        self.calls+=1
        with self.b.store.connect() as db:st=deepcopy(self.b.store.state(db))
        folder=self.s.path(target)/'entry-continued';write(folder/'state.json',receipt['verified_checkpoint']['entry_state'])
        st.update(task_id=target,entry_session_path=str(folder),phase='entry',continuation_parent=dict(task_id=parent,
            action_id=receipt['action_id'],reconciliation_request_id=receipt['request_id'],receipt_sha256=digest(receipt)))
        for key in ('owned_runtime','pending_operation','collector_binding','observation','native_v2_observation','supervised_trial','t1_lifecycle_trial','card_snapshot','native_v2_snapshot','native_v2_active'):st[key]=None
        st.pop('owned_runtime',None)  # original 01 initialization omits the old owner entirely
        target_store=Store(self.s.path(target))
        with target_store.transaction() as db:target_store.save(db,st)
        return {'schema':'automata-entry-continuation01-1','task_id':target}
    def create(self):return self.s.create_entry_continuation(self.parent,'effect-1','continue-1')
    def test_request_is_persistent_CAS_and_does_not_clear_STOP(self):
        a=self.request();self.assertEqual(a,self.request());self.assertTrue(self.b.store.stop_file.exists())
        self.assertEqual(TaskService(self.s.directory).entry_reconciliation_request(self.parent,'effect-1'),a)
        with self.assertRaises(ValueError):self.s.request_entry_effect_reconciliation(self.parent,'effect-1','different',digest(self.pending),'offline','synthetic-authority')
    def test_pending_or_verified_parent_cannot_use_new_attempt_path(self):
        with self.assertRaisesRegex(ValueError,'entry_requires_effect'):self.f.f.trial(1,self.parent)
        self.commit_fixture()
        with self.assertRaisesRegex(ValueError,'explicit_continuation'):self.f.f.trial(1,self.parent)
    def test_correlated_poststate_does_not_confirm_effect(self):
        self.request()
        with self.assertRaisesRegex(ValueError,'receipt_missing'):self.create()
    def test_missing_01_consumer_blocks_without_fake(self):
        self.commit_fixture()
        with patch.object(self.s.executor,'start_entry_continuation',None,create=True):r=self.create()
        self.assertEqual(r['status'],'blocked');self.assertFalse(r['task_created'])
        self.assertFalse((self.s.path(r['target_task_id'])/'bridge.sqlite3').exists())
    def test_verified_continuation_preserves_attempt_cursor_input_and_family(self):
        self.commit_fixture()
        with patch.object(self.s.executor,'start_entry_continuation',side_effect=self.initializer_fixture,create=True):
            r=self.create();self.assertEqual(r,self.create())
        self.assertEqual(self.calls,1);target=r['target_task_id'];self.assertTrue(r['task_created'])
        view=TaskService(self.s.directory).task_status(target)
        self.assertEqual(view['progress']['quest_attempt_id'],self.s.task_status(self.parent)['progress']['quest_attempt_id'])
        self.assertEqual(view['shared_budget']['used']['max_inputs'],1);self.assertEqual(view['shared_budget']['used']['timeout_ms'],200000)
        self.assertEqual(view['progress']['game_actions'],1);self.assertEqual(view['progress']['cursor'],0)
        self.assertEqual(view['run_family'],self.t['run_family']);self.assertTrue(self.b.store.stop_file.exists())
    def test_lost_reply_inspects_same_target_never_calls_initializer_twice(self):
        self.commit_fixture()
        def lost(*args):self.initializer_fixture(*args);raise TimeoutError('synthetic lost receipt')
        with patch.object(self.s.executor,'start_entry_continuation',side_effect=lost,create=True):
            r=self.create();self.assertEqual(r['status'],'uncertain');again=self.create()
        self.assertEqual(r['target_task_id'],again['target_task_id']);self.assertEqual(self.calls,1)
        recovered=TaskService(self.s.directory).inspect_entry_continuation('continue-1')
        self.assertTrue(recovered['task_created']);self.assertEqual(recovered['target_task_id'],r['target_task_id'])
    def test_wrong_attempt_and_changed_evidence_rejected(self):
        self.commit_fixture();(self.s.path(self.parent)/'offline-frame.bin').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'bytes_changed'):self.create()
    def test_original_receipt_does_not_authorize_copying_old_owner(self):
        self.commit_fixture()
        def bad(*args):
            r=self.initializer_fixture(*args);store=Store(self.s.path(args[1]))
            with store.transaction() as db:
                st=store.state(db);st['owned_runtime']={'old_owner':True};store.save(db,st)
            return r
        with patch.object(self.s.executor,'start_entry_continuation',side_effect=bad,create=True):r=self.create()
        self.assertEqual(r['status'],'uncertain');self.assertIn('new_owner',r['last_error'])
    def test_new_STOP_after_effect_request_invalidates_continuation(self):
        self.commit_fixture();p=self.b.store.stop_file;st=p.stat();os.utime(p,ns=(st.st_atime_ns,st.st_mtime_ns+10000000))
        with self.assertRaisesRegex(ValueError,'new_STOP'):self.create()
    def test_historical_01_applied_commit_is_audited_not_rewritten(self):
        receipt=self.commit_fixture();request=self.s.entry_reconciliation_request(self.parent,'effect-1')
        text=json.dumps(self.entry);review=dict(request=request,action=self.pending,original_entry_text=text,status='effect_verified')
        review['sha256']=digest(review);receipt['evidence']['review_sha256']=review['sha256']
        verified=receipt['verified_checkpoint']['entry_state'];write(self.entry_folder/'state.json',verified)
        commit=dict(status='committed',before_sha256=hashlib.sha256(text.encode()).hexdigest(),after_state=verified,after_digest=digest(verified))
        with self.b.store.transaction() as db:
            st=self.b.store.state(db);st['entry_effect_reconciliations']['effect-1']=receipt
            st['entry_selection_commits']={'effect-1':commit};st['entry_selection_reviews']={'effect-1':review};self.b.store.save(db,st)
        before=(self.entry_folder/'state.json').read_bytes()
        with patch.object(self.s.executor,'start_entry_continuation',side_effect=self.initializer_fixture,create=True):r=self.create()
        self.assertTrue(r['task_created']);self.assertEqual((self.entry_folder/'state.json').read_bytes(),before)
    def test_unproved_parent_pending_clear_cannot_enable_continuation(self):
        receipt=self.commit_fixture();write(self.entry_folder/'state.json',receipt['verified_checkpoint']['entry_state'])
        with self.assertRaisesRegex(ValueError,'audited_01_commit'):self.create()


if __name__=='__main__':unittest.main()
