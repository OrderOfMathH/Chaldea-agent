from copy import deepcopy
import tempfile
from pathlib import Path
import unittest
from execution_timing import STAGES, TimingReceiptLog, audit_trace


def fixture():
    binding={k:k+'-fixture' for k in ('owner_id','device_session_id','lease_id','plan_sha256','quest_attempt_id','event_id')}
    clock=dict(host_id='h',boot_id='b',domain_id='d',unit='ms',now_ms=1)
    details={k:dict(frame_id='f') for k in ('published','recognition_started','recognition_completed','decision','close_requested')}
    details['published']['sha256']='hash'
    details['decision'].update(value='fail',evidence_refs=['SYNTHETIC'])
    details['process_absent']=dict(query_success=True,pids=[],command_receipt_ref='SYNTHETIC-query')
    details['recovery_reconciled']=dict(verifier='execution_local.recovery_review',verified=True,
        evidence_ref='SYNTHETIC-review',progress_before={'cursor':2,'used_actions':['s1'],'retry':{}},
        progress_after={'cursor':2,'used_actions':['s1'],'retry':{}})
    return [dict(schema='automata-timing-receipt-1',stage=s,clock=dict(clock,now_ms=i*10),
        binding=deepcopy(binding),evidence_level='synthetic',details=details.get(s,{})) for i,s in enumerate(STAGES)]


class TimingTests(unittest.TestCase):
    def test_complete_never_accepts_sl(self):
        r=audit_trace(fixture());self.assertEqual(r['status'],'receipt_complete_unverified')
        self.assertFalse(r['close_window_accepted']);self.assertIsNone(r['latest_rollback_boundary_ms'])
        self.assertEqual(r['intervals_ms']['capture_to_absence_observation_upper_bound_ms'],100)

    def test_missing_is_not_zero_duration(self):
        r=audit_trace(fixture()[:4]);self.assertEqual(r['status'],'incomplete')
        self.assertIn('close_dispatched',r['missing_stages'])
        self.assertNotIn('close_requested__close_dispatched',r['intervals_ms'])

    def test_domains_seconds_pts_cannot_mix(self):
        for change in [dict(unit='s'),dict(domain_id='other'),dict(now_ms=float('nan')),dict(now_ms=-1)]:
            rows=fixture();rows[4]['clock'].update(change)
            self.assertEqual(audit_trace(rows)['status'],'invalid')

    def test_binding_reuse_rejected(self):
        for field in ('owner_id','device_session_id','lease_id','quest_attempt_id','event_id','plan_sha256'):
            rows=fixture();rows[5]['binding'][field]='other'
            self.assertEqual(audit_trace(rows)['status'],'invalid')

    def test_duplicate_and_reverse(self):
        for rows in [fixture()+[fixture()[-1]],list(reversed(fixture()))]:
            self.assertEqual(audit_trace(rows)['status'],'invalid')

    def test_old_frame_and_unknown_failure(self):
        rows=fixture();rows[6]['details']['frame_id']='old'
        self.assertEqual(audit_trace(rows)['status'],'invalid')
        rows=fixture();rows[6]['details']['value']='unknown'
        self.assertEqual(audit_trace(rows)['status'],'invalid')

    def test_empty_process_list_not_enough(self):
        for delta in [dict(query_success=False),dict(pids=None),dict(command_receipt_ref=None)]:
            rows=fixture();rows[11]['details'].update(delta)
            self.assertEqual(audit_trace(rows)['status'],'invalid')

    def test_launch_is_not_restore(self):
        self.assertEqual(audit_trace(fixture()[:14])['status'],'incomplete')
        rows=fixture();rows[-1]['details']['progress_after']={'cursor':3}
        self.assertEqual(audit_trace(rows)['status'],'invalid')

    def test_receipt_log_is_offline_and_durable(self):
        row=fixture()[0]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'receipts.jsonl'
            log=TimingReceiptLog(p,row['binding'],lambda:row['clock'])
            log.record('capture_requested',evidence_level='synthetic')
            self.assertEqual(len(p.read_text().splitlines()),1)
            with self.assertRaises(ValueError):log.record('published',evidence_level='video_pts')


if __name__=='__main__':unittest.main()
