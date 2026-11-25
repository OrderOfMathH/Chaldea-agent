"""Team/MC wiring: retained pixels and explicit isolated registry fixtures only."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

import current_t1_adapter03 as adapter
import current_t1_fields03 as fields
from observation_contract import ACCEPTED_VISUAL_SOURCES

APP=Path(__file__).resolve().parent
ROOT=APP.parents[1]
PLAN=json.loads((APP/'plans/bbc-basic-np-np-q-20261105.draft.json').read_text(encoding='utf8'))
TEAM=Path(json.loads((APP/'recognition/team_master_surface03_v1/manifest.json').read_text(encoding='utf8'))['source_path'])


class TeamStageWiringTests(unittest.TestCase):
    def test_retained_team_caption_reaches_entry_controls_without_equipment_claim(self):
        with fields.CurrentT1Fields03() as reader:
            packet=reader.analyze(TEAM,frame_id='retained-team-caption',stage='team',
                roster=PLAN['party'],context={},plan=PLAN)
        controls=packet['diagnostics']['entry_controls']
        self.assertEqual([c['role'] for c in controls],['team_open_master_equipment'])
        self.assertEqual(controls[0]['frame_id'],'retained-team-caption')
        self.assertTrue(controls[0]['enabled'])
        self.assertIsNone(controls[0]['binding'])
        self.assertIsNone(packet['fields']['controls']['value'])
        self.assertIsNone(packet['fields']['mystic_code']['value'])

    def test_blank_and_team_misrouted_as_detail_never_supply_equipment(self):
        with tempfile.TemporaryDirectory() as d,fields.CurrentT1Fields03() as reader:
            path=Path(d)/'explicit-synthetic-blank.png';Image.new('RGB',(2560,1440)).save(path)
            packet=reader.analyze(path,frame_id='synthetic-blank',stage='team',roster=PLAN['party'],context={},plan=PLAN)
            self.assertEqual(packet['diagnostics']['entry_controls'],[])
            self.assertIsNone(packet['fields']['mystic_code']['value'])
            detail=reader.analyze(TEAM,frame_id='wrong-detail-page',stage='master_detail',roster=PLAN['party'],context={},plan=PLAN)
            self.assertIsNone(detail['fields']['mystic_code']['value'])
            self.assertIsNone(detail['fields']['controls']['value'])

    def test_execution_scope_includes_one_open_and_return_without_more_inputs(self):
        spec=importlib.util.spec_from_file_location('basic_stage_scope_fixture',ROOT/'tools/run_basic_demo01.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        scope=module.execution_scope(PLAN,{'request_id':'fixture-only'},
            {'authorization_id':'fixture-normal-entry'},dict(max_inputs=50,support_refreshes=1))
        trial=scope['trial']
        self.assertEqual(trial['leaf_limits']['team_open_master_equipment'],1)
        self.assertEqual(trial['leaf_limits']['team_return_master_equipment'],1)
        self.assertEqual(trial['max_inputs'],50)
        self.assertEqual(trial['costs']['refills'],0)
        self.assertFalse(scope['entry']['allow_apples'])

    def result(self,stage='master_detail'):
        return dict(packet={'stage':stage},envelope=dict(frame={'evidence_kind':'synthetic_test_double'},fields={
            'scene':dict(status='candidate',value='team_master_equipment_details',evidence=[],verified_by=None),
            'mystic_code':dict(status='unknown',value=None,evidence=[],verified_by=None)}))

    def acceptance(self,**changes):
        value=dict(adapter_sha256=adapter.sha(adapter.__file__),verifier_id=adapter.VERIFIER_ID,
            acceptance_evidence_sha256='a'*64,evidence_kind='synthetic_test_double',fields=['scene','mystic_code'])
        value.update(changes);return value

    def test_support_registry_does_not_accept_other_stage(self):
        result=self.result()
        with patch.object(adapter,'_produce_locked',side_effect=AssertionError('unreviewed_stage_must_not_run')):
            value=adapter.verified_registered_fields(None,None,result,PLAN,None,self.acceptance())
        self.assertEqual(value,result['envelope'])

    def test_explicit_stage_review_uses_owned_result_and_keeps_unknown(self):
        result=self.result();original_registry=deepcopy(ACCEPTED_VISUAL_SOURCES)
        acceptance=self.acceptance(stage_fields={'master_detail':['scene','mystic_code']})
        runtime,frame,capture=object(),{},{}
        with patch.object(adapter,'_require_owned') as owned,patch.object(adapter,'_produce_locked') as recompute:
            value=adapter.verified_registered_fields(None,None,result,PLAN,None,acceptance,
                runtime=runtime,frame=frame,capture=capture,operation_id='fixture-operation')
        owned.assert_called_once_with(runtime)
        recompute.assert_not_called()
        self.assertEqual(value['fields']['scene']['status'],'verified')
        self.assertEqual(value['fields']['mystic_code']['status'],'unknown')
        self.assertEqual(result['envelope']['fields']['scene']['status'],'candidate')
        self.assertEqual(ACCEPTED_VISUAL_SOURCES,original_registry)

    def test_registered_stage_rejects_a_non_owned_runtime(self):
        with self.assertRaisesRegex(ValueError,'original_production_owner_required'):
            adapter.verified_registered_fields(None,None,self.result(),PLAN,None,
                self.acceptance(stage_fields={'master_detail':['scene']}),runtime=object(),frame={},capture={})

    def test_stage_review_cannot_accept_without_original_owner(self):
        with self.assertRaisesRegex(ValueError,'requires_owned_production'):
            adapter.verified_registered_fields(None,None,self.result(),PLAN,None,
                self.acceptance(stage_fields={'master_detail':['scene']}))


if __name__=='__main__':unittest.main()
