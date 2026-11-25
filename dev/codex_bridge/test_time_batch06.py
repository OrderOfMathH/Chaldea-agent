"""Offline one-batch ledger amendment; no owner/model/device."""
import unittest
from task_runs import CONTROL_TIME_BATCH_ID,summary,usage
from test_task_bootstrap import BootstrapTests,BUDGET
from task_bootstrap import write
from store import Store


class TimeBatchTests(unittest.TestCase):
    def setUp(self):
        self.f=BootstrapTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.s=self.f.service;self.t=self.f.trial(budget=dict(BUDGET,timeout_ms=1200000));self.id=self.t['task_id']
        with self.s.registry.transaction() as db:
            t=self.s._row(db,self.id);t['session_reserved_ms']=927471;self.s._save(db,t)
        self.s.stop_task(self.id)
    def add(self,**changes):
        args=dict(task_id=self.id,batch_id=CONTROL_TIME_BATCH_ID,expected_total_ms=1200000,expected_used_ms=927471,
            additional_ms=1200000,operator='OFFLINE',authorization_ref='synthetic-scope')
        args.update(changes);return self.s.append_control_time_batch(**args)
    def test_one_batch_preserves_frozen_usage_STOP_and_resources(self):
        before=self.s.task_status(self.id);stop=Store(self.s.path(self.id)).stop_file.stat().st_mtime_ns
        a=self.add();self.assertEqual(a,self.add());v=self.s.task_status(self.id)
        self.assertEqual(v['frozen_budget'],before['frozen_budget'])
        self.assertEqual(v['shared_budget']['used'],before['shared_budget']['used'])
        self.assertEqual(v['shared_budget']['remaining']['timeout_ms'],1472529)
        for key,value in before['shared_budget']['total'].items():
            self.assertEqual(v['shared_budget']['total'][key],2400000 if key=='timeout_ms' else value)
        self.assertEqual(stop,Store(self.s.path(self.id)).stop_file.stat().st_mtime_ns)
        self.assertEqual(len(v['shared_budget']['time_batches']),1)
    def test_CAS_conflict_and_unknown_extra_rejected(self):
        with self.assertRaisesRegex(ValueError,'CAS'):self.add(expected_used_ms=927470)
        self.add()
        for kwargs in [dict(batch_id='unknown'),dict(additional_ms=-1),dict(additional_ms=1200001),dict(expected_total_ms=2400000),dict(authorization_ref='changed')]:
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):self.add(**kwargs)
    def test_active_owner_and_host_lock_block(self):
        folder=self.s.directory/'session-host'
        with Store(folder).owner():
            with self.assertRaises(OSError):self.add()
        write(folder/'state.json',dict(phase='active',owner_released=False,device_connected=True,lease_held=True))
        with self.assertRaisesRegex(ValueError,'owner_release'):self.add()
    def test_summary_and_future_reservations_use_effective_time(self):
        self.add()
        with self.s.registry.transaction() as db:
            t=self.s._row(db,self.id);t['session_reserved_ms']+=30000;self.s._save(db,t)
        self.assertEqual(summary(self.s,t)['remaining']['timeout_ms'],1442529)
        self.assertEqual(usage(self.s,[t],t['frozen_budget'])['remaining']['timeout_ms'],1442529)
        self.assertEqual(self.add()['additional_ms'],1200000)
    def test_changed_frozen_plan_rejected(self):
        p=self.s.path(self.id)/'frozen-plan.json';p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'frozen_plan_changed'):self.add()

if __name__=='__main__':unittest.main()
