"""Exactly one second time-only addition; all stores are offline fixtures."""
import hashlib,json,unittest
from unittest.mock import patch
from pathlib import Path
from store import Store
from test_time_batch06 import TimeBatchTests as LegacyFixture
from task_runs import CONTROL_TIME_SECOND_BATCH_ID,summary,usage,ensure_time_batch_table


class SecondTimeBatchTests(unittest.TestCase):
    def setUp(self):
        self.f=LegacyFixture();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.s=self.f.s;self.id=self.f.id;self.first=self.f.add()
        # Reproduce the real old UNIQUE(family) schema, preserving its body.
        with self.s.registry.transaction() as db:
            self.original=db.execute('SELECT id,family,body FROM family_time_batches').fetchone()
            db.execute('DROP TABLE family_time_batches')
            db.execute('CREATE TABLE family_time_batches(id TEXT PRIMARY KEY,family TEXT UNIQUE NOT NULL,body TEXT NOT NULL)')
            db.execute('INSERT INTO family_time_batches VALUES(?,?,?)',self.original)

    def add(self,**kwargs):
        args=dict(task_id=self.id,batch_id=CONTROL_TIME_SECOND_BATCH_ID,expected_total_ms=2400000,
            expected_used_ms=927471,additional_ms=600000,operator='OFFLINE',authorization_ref='offline second explicit batch')
        args.update(kwargs);return self.s.append_control_time_batch(**args)

    def snapshot(self):
        with self.s.registry.connect() as db:task=db.execute('SELECT body FROM tasks WHERE id=?',(self.id,)).fetchone()[0]
        with Store(self.s.path(self.id)).connect() as db:state=db.execute('SELECT body FROM state').fetchone()[0]
        files={}
        for name in ('STOP','frozen-plan.json'):
            p=self.s.path(self.id)/name;files[name]=(p.read_bytes(),p.stat().st_mtime_ns)
        return task,state,files

    def test_migrates_exact_old_body_and_preserves_all_non_time_data(self):
        before=self.snapshot();usage_before=self.s.family_budget(self.id)
        self.add();self.assertEqual(self.snapshot(),before)
        after=self.s.family_budget(self.id)
        self.assertEqual(after['used'],usage_before['used']);self.assertEqual(after['total']['timeout_ms'],3000000)
        self.assertEqual(after['frozen_timeout_ms'],1200000)
        self.assertEqual({k:v for k,v in after['total'].items() if k!='timeout_ms'},
                         {k:v for k,v in usage_before['total'].items() if k!='timeout_ms'})
        with self.s.registry.connect() as db:
            self.assertEqual(db.execute('SELECT id,family,body FROM family_time_batches ORDER BY rowid LIMIT 1').fetchone(),self.original)
            audit=json.loads(db.execute('SELECT body FROM control_time_schema_audit').fetchone()[0])
        raw=Path(audit['backup_path']).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),audit['backup_sha256'])
        self.assertEqual(json.loads(raw)['rows'][0][1:],list(self.original))

    def test_both_IDs_idempotent_after_later_usage(self):
        second=self.add()
        with self.s.registry.transaction() as db:
            row=self.s._row(db,self.id);row['session_reserved_ms']+=30000;self.s._save(db,row)
        self.assertEqual(self.add(),second);self.assertEqual(self.f.add(),self.first)
        budget=self.s.family_budget(self.id)
        self.assertEqual(len(budget['time_batches']),2);self.assertEqual(budget['used']['timeout_ms'],957471)
        self.assertEqual(budget['remaining']['timeout_ms'],2042529)

    def test_wrong_amount_ID_total_CAS_and_third_addition_rejected(self):
        for kw in (dict(additional_ms=600001),dict(additional_ms=-1),dict(additional_ms=True),
                   dict(batch_id='third-batch'),dict(expected_total_ms=2400001),dict(expected_used_ms=927470)):
            with self.subTest(kw=kw),self.assertRaises(ValueError):self.add(**kw)
        with self.s.registry.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM family_time_batches').fetchone()[0],1)
        self.add()
        for kw in (dict(batch_id='third-batch',expected_total_ms=3000000),dict(authorization_ref='changed'),
                   dict(additional_ms=600000,expected_total_ms=3000000)):
            with self.subTest(kw=kw),self.assertRaises(ValueError):self.add(**kw)
        self.assertEqual(self.s.family_budget(self.id)['total']['timeout_ms'],3000000)

    def test_active_owner_or_OS_lock_prevents_second_addition(self):
        folder=self.s.directory/'session-host'
        with Store(folder).owner():
            with self.assertRaises(OSError):self.add()
        (folder/'state.json').write_text(json.dumps(dict(phase='active',owner_released=False,device_connected=True,lease_held=True)),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'owner_release'):self.add()

    def test_second_without_first_rejected(self):
        with self.s.registry.transaction() as db:db.execute('DELETE FROM family_time_batches')
        with self.assertRaisesRegex(ValueError,'CAS'):self.add()

    def test_all_existing_consumers_share_time_total(self):
        self.add()
        with self.s.registry.connect() as db:task=self.s._row(db,self.id)
        for result in (self.s.family_budget(self.id),summary(self.s,task),usage(self.s,[task],task['frozen_budget'])):
            self.assertEqual(result['total']['timeout_ms'],3000000)
            self.assertEqual(result['remaining']['timeout_ms'],2072529)

    def test_consumer_rejects_tampered_second_or_third_row(self):
        self.add()
        with self.s.registry.transaction() as db:
            raw=db.execute('SELECT body FROM family_time_batches WHERE id=?',(CONTROL_TIME_SECOND_BATCH_ID,)).fetchone()[0]
            value=json.loads(raw);value['additional_ms']=600001
            db.execute('UPDATE family_time_batches SET body=? WHERE id=?',(json.dumps(value),CONTROL_TIME_SECOND_BATCH_ID))
        with self.assertRaisesRegex(ValueError,'unknown_control_time_batch'):self.s.family_budget(self.id)
        with self.s.registry.transaction() as db:
            db.execute('UPDATE family_time_batches SET body=? WHERE id=?',(raw,CONTROL_TIME_SECOND_BATCH_ID))
            db.execute('INSERT INTO family_time_batches VALUES(?,?,?)',('third',self.original[1],raw))
        with self.assertRaisesRegex(ValueError,'unknown_control_time_batch'):self.s.family_budget(self.id)

    def test_migration_failure_rolls_back_and_backup_is_reusable(self):
        def fail(db,folder):ensure_time_batch_table(db,folder);raise RuntimeError('after migration before commit')
        with patch('task_runs.ensure_time_batch_table',side_effect=fail):
            with self.assertRaisesRegex(RuntimeError,'before commit'):self.add()
        with self.s.registry.connect() as db:
            self.assertEqual(db.execute('SELECT id,family,body FROM family_time_batches').fetchall(),[self.original])
            self.assertIn('UNIQUE',db.execute("SELECT sql FROM sqlite_master WHERE name='family_time_batches'").fetchone()[0])
            self.assertFalse(db.execute("SELECT name FROM sqlite_master WHERE name='control_time_schema_audit'").fetchone())
        self.add();self.assertEqual(self.s.family_budget(self.id)['total']['timeout_ms'],3000000)

    def test_frozen_file_change_blocks_before_migration(self):
        p=self.s.path(self.id)/'frozen-plan.json';p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'frozen_plan_changed'):self.add()

    def test_backup_fsync_failure_keeps_legacy_table_and_no_second_row(self):
        with patch('task_runs.os.fsync',side_effect=OSError('backup sync failed')):
            with self.assertRaisesRegex(OSError,'backup sync failed'):self.add()
        with self.s.registry.connect() as db:
            self.assertEqual(db.execute('SELECT id,family,body FROM family_time_batches').fetchall(),[self.original])
            self.assertIn('UNIQUE',db.execute("SELECT sql FROM sqlite_master WHERE name='family_time_batches'").fetchone()[0])
        self.add();self.assertEqual(self.s.family_budget(self.id)['total']['timeout_ms'],3000000)


if __name__=='__main__':unittest.main()
