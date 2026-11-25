"""Offline launch/budget boundary. Injected device only."""
from copy import deepcopy
import unittest
import subprocess
from pathlib import Path
import json
import sys
from unittest.mock import patch
from test_task_bootstrap import BootstrapTests, BUDGET
from task_bootstrap import validate_scope
from t1_admission import check_budget
import task_owner_host as owner

class CalibrationTests(unittest.TestCase):
    setUp=BootstrapTests.setUp
    cleanup=BootstrapTests.cleanup
    trial=BootstrapTests.trial
    grant=BootstrapTests.grant
    request=BootstrapTests.request
    factory=BootstrapTests.factory

    def test_total_twenty_minutes_two_hundred_no_reset(self):
        b=dict(BUDGET,timeout_ms=1200000,max_inputs=200,close=5,launch=5,entries=2,retreats=1,support_refreshes=10)
        t=self.trial(budget=b)
        self.assertEqual(t['shared_budget']['remaining'],b)
        self.assertEqual(self.trial(budget=b)['task_id'],t['task_id'])
        for bad in (dict(b,max_inputs=201),dict(b,timeout_ms=1200001),dict(b,refills=1)):
            with self.assertRaises(ValueError):check_budget(bad)

    def test_calibration_original_host_no_fabricated_event(self):
        t=self.trial();req,scope=self.request(t,frames=1)
        scope['permission']='capture_calibration_only'
        scope['device_config']['binding_query']='bundled_v1'
        from task_bootstrap import write
        write(self.root/'scope.json',scope)
        # FakeDevice supports old command shape; this verifies host calls the
        # one session probe, not a replacement factory/vision/accepted flag.
        def probe(s,grant):
            self.assertIsNone(s.runtime_holder.event)
            self.assertEqual(grant['max_frames'],1)
            self.assertEqual(grant['binding_query'],'bundled_v1')
            return dict(status='captured_readonly',frames=[dict(fresh_at_readable=False,
                capture_to_readable_ms=1700)],stop_reason='frame_expired_at_consumer_readable')
        with patch('device_session.DeviceSession.capture_probe',probe):
            owner.run(req,session_factory=self.factory)
        status=self.service.task_status(t['task_id'])
        self.assertEqual(status['startup']['reason'],'frame_expired_at_consumer_readable')
        self.assertFalse(self.s.lease.held())
        state=self.service._bridge(t['task_id']).get_state()
        self.assertEqual(state['capture_calibration']['frames'][0]['capture_to_readable_ms'],1700)
        self.assertFalse(any('tap' in x or 'control' in x for x in self.c.fake.calls))

    def test_calibration_rejects_invented_context_and_multiframe(self):
        t=self.trial();_,scope=self.grant(t,frames=1)
        scope.update(permission='capture_calibration_only')
        scope['device_config']['binding_query']='bundled_v1'
        validate_scope(self.service,t['task_id'],scope)
        for changes in [dict(runtime_event={}),dict(collector={}),dict(max_frames=3),dict(permission='supervised_all')]:
            with self.assertRaises(ValueError):validate_scope(self.service,t['task_id'],dict(scope,**changes))

    def test_partial_boot_output_timeout_never_accepts_binding(self):
        from device_session import DeviceError
        s=self.c.session(); original=s.runner
        def runner(args,timeout=5):
            if '--cmd' in args:
                raise subprocess.TimeoutExpired(args,timeout,output=self.c.fake.boot.encode(),stderr=b'pending child pipe')
            return original(args,timeout)
        s.runner=runner
        with self.assertRaisesRegex(DeviceError,'device_command_timeout'):s.connect()
        rows=[json.loads(x) for x in (s.directory/'events.jsonl').read_text(encoding='utf-8').splitlines()]
        e=next(x for x in rows if x['event']=='command_timeout')
        self.assertFalse(e['partial_is_success']);self.assertIsNone(s.binding)
        self.assertEqual(Path(e['partial_output']['stdout']['path']).read_bytes(),self.c.fake.boot.encode())
        self.assertFalse(s.lease.held())

    def test_failed_connection_paused_in_original_store_no_retry(self):
        from device_session import DeviceError
        t=self.trial();req,scope=self.request(t)
        with self.assertRaisesRegex(DeviceError,'device_command_timeout'):
            owner.run(req,session_factory=lambda:(_ for _ in ()).throw(DeviceError('device_command_timeout')))
        status=self.service.task_status(t['task_id'])
        self.assertTrue(status['requires_reconciliation'])
        self.assertEqual(status['startup']['error']['error'],'device_command_timeout')

    def test_noninteractive_runner_closes_stdin_and_checks_exit(self):
        from mumu_lifecycle import command
        result=command([sys.executable,'-c','import sys; print(len(sys.stdin.read()))'],timeout=2)
        self.assertEqual(result.strip(),b'0')
        with self.assertRaisesRegex(RuntimeError,'Command failed'):
            command([sys.executable,'-c','import sys; sys.exit(2)'],timeout=2)

    def failed_readonly_run(self):
        from device_session import DeviceError
        from task_bootstrap import write
        t=self.trial();req,_=self.request(t)
        d=self.service.path(t['task_id'])/'owner01';d.mkdir()
        events=[dict(event='command_requested',argv=['manager','info','-v','all']),
                dict(event='command_timeout'),dict(event='disconnected')]
        (d/'events.jsonl').write_text('\n'.join(json.dumps(x) for x in events),encoding='utf-8')
        with self.assertRaisesRegex(DeviceError,'device_command_timeout'):
            owner.run(req,session_factory=lambda:(_ for _ in ()).throw(DeviceError('device_command_timeout')))
        return t

    def test_retire_preserves_failure_and_cumulative_budget(self):
        from task_runs import retire_readonly_connection_failure
        t=self.failed_readonly_run();before=self.service.task_status(t['task_id'])['shared_budget']['used']
        r=retire_readonly_connection_failure(self.service,t['task_id'],'offline explicit continuation')
        self.assertFalse(r['failure_resolved']);self.assertTrue(r['task_status']['stop_latched'])
        self.assertTrue(r['task_status']['requires_reconciliation'])
        nxt=self.trial(1,t['task_id'])
        self.assertEqual(nxt['shared_budget']['used'],before)

    def test_retire_rejects_unknown_command_without_clearing_task(self):
        from task_runs import retire_readonly_connection_failure
        t=self.failed_readonly_run();p=self.service.path(t['task_id'])/'owner01/events.jsonl'
        p.write_text(json.dumps(dict(event='command_requested',argv=['adb','shell','input','tap','1','1']))+'\n'+json.dumps(dict(event='disconnected')))
        with self.assertRaisesRegex(ValueError,'command_not_proven_readonly'):
            retire_readonly_connection_failure(self.service,t['task_id'],'offline')
        self.assertFalse(self.service.task_status(t['task_id'])['stop_latched'])

if __name__=='__main__': unittest.main()
