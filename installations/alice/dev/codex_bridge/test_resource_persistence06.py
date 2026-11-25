"""Persistent resource amendments, no device factory, model or game calls."""
import hashlib
import json
import unittest
import shutil
import subprocess
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from task_service import TaskService
from task_bootstrap import write
from test_local_scope06 import ScopeTests

ARCHIVE=None


class ResourcePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.f=ScopeTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.s=self.f.s;self.t=self.f.t;self.id=self.t['task_id']
        self.addCleanup(self.archive)
    def archive(self):
        if ARCHIVE is None:return
        out=Path(ARCHIVE)/self._testMethodName;out.mkdir(parents=True);mapping={}
        for n,p in enumerate(sorted(self.s.directory.rglob('*'))):
            if p.is_file() and p.name!='endpoint.json':
                target=f'{n:04d}'+p.suffix;shutil.copyfile(p,out/target)
                mapping[p.relative_to(self.s.directory).as_posix()]=dict(file=target,sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        (out/'archive-map.json').write_text(json.dumps(mapping,indent=2),encoding='utf-8')
    def amend(self,**kwargs):return self.f.amend(**kwargs)
    def test_restart_preserves_reserved_costs_time_STOP_and_snapshot(self):
        frozen=self.s.path(self.id)/'frozen-plan.json';before=hashlib.sha256(frozen.read_bytes()).hexdigest()
        b=self.s._bridge(self.id)
        with b.store.transaction() as db:
            b.store.event(db,'trial_leaf_reserved',request_id='synthetic-persistent-reservation',
                receipt=dict(role='offline_apple_example'),costs=dict(ap=20,refills=1))
        with self.s.registry.transaction() as db:
            t=self.s._row(db,self.id);t['session_reserved_ms']=230000;self.s._save(db,t)
        self.amend();self.s.stop_task(self.id)
        restarted=TaskService(self.s.directory);view=restarted.task_status(self.id)
        self.assertEqual(view['shared_budget']['used'],dict(self.s.family_budget(self.id)['used']))
        self.assertEqual(view['shared_budget']['remaining']['ap'],60)
        self.assertEqual(view['shared_budget']['remaining']['refills'],1)
        self.assertEqual(view['shared_budget']['used']['timeout_ms'],230000)
        self.assertTrue(view['stop_latched']);self.assertEqual(view['frozen_budget'],self.t['frozen_budget'])
        self.assertEqual(hashlib.sha256(frozen.read_bytes()).hexdigest(),before)
        script='import json,sys;from task_service import TaskService;print(json.dumps(TaskService(sys.argv[1]).task_status(sys.argv[2])))'
        child=subprocess.run([sys.executable,'-c',script,str(self.s.directory),self.id],cwd=str(Path(__file__).parent),
            capture_output=True,timeout=15,check=True)
        durable=json.loads(child.stdout)
        self.assertEqual(durable['shared_budget'],view['shared_budget']);self.assertTrue(durable['stop_latched'])
        write(self.s.directory/'subprocess-resource-readback.json',durable)
    def test_registry_commit_survives_missing_TaskStore_event(self):
        with patch.object(self.s,'_event',side_effect=RuntimeError('simulated_after_commit_failure')):
            with self.assertRaises(RuntimeError):self.amend()
        restarted=TaskService(self.s.directory);self.f.s=restarted
        self.assertEqual(restarted.family_budget(self.id)['total']['ap'],80)
        receipt=restarted.amend_family_resources(self.id,'a',0,80,0,2,'offline-test','synthetic-ref')
        self.assertEqual(receipt['id'],'a')
        self.assertEqual(len(restarted.family_budget(self.id)['resource_amendments']),1)
    def test_two_writers_do_not_both_accept_same_version(self):
        def attempt(n):
            try:return self.amend(ident='writer-'+str(n),ap=80+n)
            except (OSError,ValueError) as exc:return dict(error=str(exc))
        with ThreadPoolExecutor(2) as workers:results=list(workers.map(attempt,[0,1]))
        accepted=[r for r in results if 'error' not in r]
        self.assertEqual(len(accepted),1)
        self.assertEqual(self.s.family_budget(self.id)['total']['ap'],accepted[0]['ap_total'])
    def test_new_generation_shares_amendment_without_budget_reset(self):
        self.amend();self.s.stop_task(self.id)
        new=self.f.f.trial(1,self.id)
        self.assertNotEqual(new['task_id'],self.id)
        self.assertEqual(new['shared_budget']['total']['ap'],80)
        self.assertEqual(new['shared_budget']['total']['refills'],2)
        self.assertEqual(new['frozen_budget'],self.t['frozen_budget'])
        self.assertTrue((self.s.path(self.id)/'STOP').exists())
    def test_inconsistent_release_claim_blocked(self):
        folder=self.s.directory/'session-host'
        write(folder/'state.json',dict(owner_released=True,lease_held=False,device_connected=True,phase='stopped'))
        with self.assertRaisesRegex(ValueError,'owner_release'):self.amend()
    def test_amendment_rejects_tampered_frozen_version(self):
        (self.s.path(self.id)/'frozen-plan.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'frozen_plan'):self.amend()
    def test_no_quartz_or_input_ceiling_amendment_API(self):
        for forbidden in ('quartz','command_spells','max_inputs','timeout_ms'):
            with self.assertRaises(TypeError):self.s.amend_family_resources(self.id,'a',0,80,0,2,'offline','ref',**{forbidden:1})
        self.assertEqual(self.s.family_budget(self.id)['total'],self.t['frozen_budget'])
    def test_05_public_apple_and_T2_are_only_original_receipts(self):
        view=self.s.task_status(self.id)
        self.assertIsNone(view['resource_amendment'])
        for field in ('post_stop_observation','ap_recovery'):self.assertIsNone(view['progress'][field])
        receipt=dict(evidence_kind='offline_fixture',frame_id='synthetic-original-receipt',actual_arrival=None)
        original=self.s._bridge(self.id).store
        with original.transaction() as db:
            state=original.state(db);state['post_stop_observation']=receipt;state['ap_recovery']=dict(receipt,inventory_before=None,ap_after=None)
            original.save(db,state)
        amended=self.amend();view=TaskService(self.s.directory).task_status(self.id)
        self.assertEqual(view['resource_amendment'],amended)
        self.assertEqual(view['progress']['post_stop_observation'],receipt)
        self.assertIsNone(view['progress']['ap_recovery']['ap_after'])


if __name__=='__main__':unittest.main()
