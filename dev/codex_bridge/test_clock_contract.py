"""Real saved Windows event regression; no host/device queries or task writes."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import clock_contract as clock


class ClockIdentity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt=json.loads(clock.CONTINUITY_RECEIPT.read_text(encoding='utf-8'))
        raw=Path(__file__).resolve().parents[1]/'fgo_automata/evidence/host_clock_drift_20261111/raw-host-events.json'
        events=json.loads(raw.read_text(encoding='utf-8'))['events_stdout'].splitlines()
        cls.boot_xml,cls.change_xml=events

    def setUp(self):
        clock.clock_identity.cache_clear()

    def tearDown(self):
        clock.clock_identity.cache_clear()

    def identify(self,boot_xml=None,change_xml=None,proc=None):
        def query(args, **kwargs):
            if proc is not None:return proc
            xml=(self.boot_xml if boot_xml is None else boot_xml) if 'EventID=12' in args[3] else (
                self.change_xml if change_xml is None else change_xml)
            return SimpleNamespace(returncode=0,stdout=xml.encode('utf-16'),stderr=b'')
        with patch.object(clock.platform,'node',return_value=self.receipt['computer']),patch.object(clock.subprocess,'run',side_effect=query) as run:
            identity=clock.clock_identity()
        return identity,run

    def test_exact_real_boot_retains_original_epoch(self):
        identity,run=self.identify()
        self.assertIsNone(identity['error'])
        self.assertEqual(identity['boot_id'],self.receipt['legacy_boot_id'])
        self.assertEqual(identity['domain_id'],self.receipt['legacy_domain_id'])
        self.assertEqual(identity['source'],'windows.GetTickCount64')
        self.assertEqual(set(identity),{'host_id','boot_id','source','unit','domain_id','error'})
        self.assertNotIn('text',run.call_args.kwargs)
        self.assertEqual(len(run.call_args_list),2)
        for call,event in zip(run.call_args_list,(12,1)):
            args=call.args[0]
            self.assertEqual(Path(args[0]),Path(clock.os.environ['SystemRoot'])/'System32/wevtutil.exe')
            self.assertEqual(args[1:3],['qe','System'])
            selector="Provider[@Name='%s'] and EventID=%d"%(clock.KERNEL_PROVIDER,event)
            if event==1:selector+=' and EventRecordID=%d'%self.receipt['adjustment']['record_id']
            self.assertEqual(args[3],'/q:*[System[%s]]'%selector)
            self.assertEqual(args[4:],['/rd:true','/c:1','/f:xml','/uni:true'])

    def test_real_adjustment_is_622_ticks_not_rounded_milliseconds(self):
        proof=self.receipt['proof'];event=self.receipt['adjustment']
        self.assertEqual(clock._utc_ticks(event['new'])-clock._utc_ticks(event['old']),622)
        self.assertEqual(clock._utc_ticks(proof['kernel_boot_after_utc'])-622,clock._utc_ticks(proof['kernel_boot_before_utc']))
        self.assertNotEqual(self.receipt['legacy_boot_id'],proof['current_cim_boot_id'])

    def test_future_boot_gets_new_epoch_without_migration_event(self):
        xml=self.boot_xml.replace('213082','216000').replace('2026-11-06','2026-11-11')
        identity,run=self.identify(boot_xml=xml,change_xml='')
        run.assert_called_once()
        self.assertIsNone(identity['error'])
        self.assertNotEqual(identity['boot_id'],self.receipt['legacy_boot_id'])
        self.assertNotEqual(identity['domain_id'],self.receipt['legacy_domain_id'])

    def test_same_record_changed_start_is_not_aliased(self):
        identity,_=self.identify(boot_xml=self.boot_xml.replace('08:44:54.5000000Z','08:44:54.5000001Z'))
        self.assertIsNone(identity['error'])
        self.assertNotEqual(identity['boot_id'],self.receipt['legacy_boot_id'])

    def test_missing_or_changed_adjustment_is_unavailable(self):
        for xml in ('',self.change_xml.replace('4028151Z','4028152Z'),self.change_xml.replace('215836','215837')):
            with self.subTest(xml=xml[-50:]):
                clock.clock_identity.cache_clear()
                identity,_=self.identify(change_xml=xml)
                self.assertEqual(identity['error'],'boot_clock_unavailable')
                self.assertIn('adjustment',identity['error_detail'])

    def test_invalid_receipt_cannot_authorize_original_label(self):
        for field,value in (('delta_100ns',621),('legacy_cim_utc','2026-11-06T08:44:58.6735580Z')):
            receipt=deepcopy(self.receipt);receipt['proof'][field]=value
            with tempfile.TemporaryDirectory() as directory:
                path=Path(directory)/'receipt.json';path.write_text(json.dumps(receipt),encoding='utf-8')
                with patch.object(clock,'CONTINUITY_RECEIPT',path):
                    clock.clock_identity.cache_clear()
                    identity,run=self.identify()
                self.assertEqual(identity['error'],'boot_clock_unavailable')
                self.assertIn('exact_math_or_hash_mismatch',identity['error_detail'])
                run.assert_not_called()

    def test_legacy_codepage_failure_is_explicit_not_thread_decode_error(self):
        proc=SimpleNamespace(returncode=1,stdout=b'',stderr='无法访问事件日志'.encode('gbk'))
        identity,_=self.identify(proc=proc)
        self.assertEqual(identity['error'],'boot_clock_unavailable')
        self.assertIn('boot_event_query_exit_1:',identity['error_detail'])
        self.assertIn('\\xce',identity['error_detail'])

    def test_missing_event_and_wrong_host_do_not_produce_clock(self):
        for xml in ('<Event/>',self.boot_xml.replace('<Computer>'+self.receipt['computer']+'</Computer>','<Computer>OTHER</Computer>')):
            clock.clock_identity.cache_clear()
            identity,_=self.identify(boot_xml=xml)
            self.assertEqual(identity['error'],'boot_clock_unavailable')
            self.assertIsNone(identity['domain_id'])
            self.assertTrue(identity['error_detail'])

    def test_timeout_is_explicit(self):
        with patch.object(clock.platform,'node',return_value=self.receipt['computer']),patch.object(clock.subprocess,'run',side_effect=subprocess.TimeoutExpired('wevtutil.exe',5)):
            identity=clock.clock_identity()
        self.assertEqual(identity['error'],'boot_clock_unavailable')
        self.assertIn('TimeoutExpired',identity['error_detail'])


if __name__=='__main__':unittest.main()
