"""Archived-pixel regression and synthetic owner boundaries; no device IO."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
import threading
from unittest.mock import Mock
from alice_t1_vision import AliceT1Vision, support_fields, validate_support_generation, consume_owned, PROFILE
from execution_entry import advance_vision_generation, vision_generation, note_vision_panels
from test_alice_t1_vision import T1VisionTests

APP=Path(__file__).resolve().parent

class SupportRouteTests(unittest.TestCase):
    def test_original_PNG_without_generation_still_detects_page(self):
        old=json.loads((APP/'evidence/coordinator_support_stall_20261030/replay-fixed-r0.json').read_text(encoding='utf-8'))
        reader=AliceT1Vision()
        try:p=reader.analyze(old['frame']['path'])
        finally:reader.close()
        d=p['diagnostics']['t1']
        self.assertEqual(p['fields']['scene']['value'],'support_list')
        self.assertAlmostEqual(d['support']['scene_score'],.9852685332298279,places=6)
        self.assertEqual(d['support_route']['reason'],'entry_list_generation_missing')
        self.assertIsNone(d['support']['captured_ms'])
        self.assertEqual(len(d['support_fields']),1)
        row=d['support_fields'][0]
        self.assertEqual(row['panel'],'append');self.assertEqual(row['fields']['np_level']['value'],5)
        self.assertEqual(row['requirement_result'],'unknown')
        self.assertIsNone(p['fields']['support_list']['value'])
        self.assertEqual(validate_support_generation(p,None),[])
        self.assertTrue(any(not r['complete'] for r in d['support']['row_coverage']))

    def test_clipped_row_cannot_supply_even_contained_NP(self):
        report=T1VisionTests.row(self,dict(np_level=5))
        report['support_rows'][0]['box']=[0,0,1281,720]
        self.assertIsNone(support_fields(report)[0]['fields']['np_level']['value'])

    def test_not_MLB_is_failure_hidden_MLB_unknown(self):
        report=T1VisionTests.row(self,dict(mlb=False))
        self.assertEqual(support_fields(report)[0]['requirement_result'],'fail')
        report['evidence'].clear()
        self.assertEqual(support_fields(report)[0]['requirement_result'],'unknown')

    def test_entry_generation_advances_and_does_not_use_frame_or_plan(self):
        entry=SimpleNamespace(state=dict(context=dict(run_id='synthetic-session',quest_attempt_id='attempt')),directory=Path('synthetic-entry'),save=lambda:None)
        runtime=SimpleNamespace(entry_session=entry,task_binding=dict(session_id='synthetic-session',quest_attempt_id='attempt'))
        seen=set()
        for event in ('begin_entry','refresh_support','support_scroll','support_details','support_return','skill_panel_changed'):
            advance_vision_generation(entry,event)
            token=vision_generation(runtime);self.assertNotIn(token,seen);seen.add(token)
        runtime.task_binding['quest_attempt_id']='another'
        with self.assertRaisesRegex(ValueError,'context_mismatch'):vision_generation(runtime)

    def test_panel_switch_requires_new_observation(self):
        entry=SimpleNamespace(state=dict(context=dict(run_id='s',quest_attempt_id='a')),directory=Path('synthetic'),save=lambda:None)
        runtime=SimpleNamespace(entry_session=entry,task_binding=dict(session_id='s',quest_attempt_id='a'))
        advance_vision_generation(entry,'begin_entry');old=vision_generation(runtime)
        note_vision_panels(runtime,old,['append'])
        with self.assertRaisesRegex(ValueError,'fresh_observation'):note_vision_panels(runtime,old,['owned'])
        self.assertNotEqual(old,vision_generation(runtime))

    def test_owned_route_uses_entry_and_rejects_diagnostic_or_old_generation(self):
        entry=SimpleNamespace(state=dict(context=dict(run_id='s',quest_attempt_id='a')),directory=Path('synthetic'),save=lambda:None)
        runtime=SimpleNamespace(entry_session=entry,task_binding=dict(session_id='s',quest_attempt_id='a'),
            session=SimpleNamespace(mutex=threading.RLock()),validate_frame=Mock())
        advance_vision_generation(entry,'begin_entry')
        reader=SimpleNamespace(analyze=Mock(return_value=dict(diagnostics=dict(t1={}))))
        frame=dict(runtime_event=dict(layout_id=PROFILE),task_binding=runtime.task_binding,original_path='synthetic-unused',
            frame_id='synthetic',source='synthetic_test_double',capture_started={},consumer_readable={})
        token=vision_generation(runtime);out=consume_owned(runtime,frame,reader)
        self.assertEqual(reader.analyze.call_args.kwargs['list_generation'],token)
        self.assertFalse(out['execution_eligible']);self.assertEqual(runtime.validate_frame.call_count,2)
        advance_vision_generation(entry,'support_scroll')
        for bad in (token,'r0-diagnostic:synthetic'):
            with self.assertRaisesRegex(ValueError,'generation_mismatch'):consume_owned(runtime,frame,reader,list_generation=bad)

if __name__=='__main__':unittest.main()
