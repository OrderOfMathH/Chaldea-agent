"""Import review is configuration review, never game execution permission."""
from copy import deepcopy
from pathlib import Path
import unittest

from execution_handoff import build_request, preflight
from script_input import analyze, apply_review, confirm_imported_draft, import_confirmation_valid
from turn_plan import new_plan, missing_fields
from visual_model import read_catalog, read_master_catalog


ROOT = Path(__file__).parent


class ChaldeaHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = read_catalog(ROOT)
        cls.masters = read_master_catalog(ROOT)

    def draft(self):
        base = new_plan(1)
        source = (ROOT / 'fixtures/chaldea-share-synthetic.json').read_text(encoding='utf-8')
        result = analyze(source, self.catalog, base, self.masters)
        self.assertEqual(result['errors'], [])
        return apply_review(result, base)

    def test_explicit_review_replaces_permanent_import_block_only(self):
        draft = self.draft()
        original = deepcopy(draft['chaldea_import']['source'])
        self.assertTrue(any('分享映射' in item for item in missing_fields(draft)))
        reviewed = confirm_imported_draft(draft)
        pending = missing_fields(reviewed)
        self.assertFalse(any('分享映射' in item for item in pending))
        self.assertTrue(any('源攻击候选' in item for item in pending))
        self.assertTrue(any('SL 技能待确认' in item for item in pending))
        self.assertTrue(any('Wave' in item for item in pending))
        self.assertEqual(reviewed['chaldea_import']['source'], original)
        self.assertFalse(import_confirmation_valid(draft))

    def test_editing_reviewed_plan_requires_review_again(self):
        reviewed = confirm_imported_draft(self.draft())
        self.assertTrue(import_confirmation_valid(reviewed))
        reviewed['turns'][0]['wave'] = 2
        self.assertFalse(import_confirmation_valid(reviewed))
        self.assertTrue(any('分享映射' in item for item in missing_fields(reviewed)))

    def test_unknown_skill_target_survives_global_review(self):
        draft = self.draft()
        action = draft['turns'][0]['regular_actions'][0]
        action.update(target_ref=None, source_target_status='源友方目标缺失')
        reviewed = confirm_imported_draft(draft)
        self.assertTrue(any('分享技能目标待确认' in item for item in missing_fields(reviewed)))
        reviewed['turns'][0]['regular_actions'][0]['target_ref'] = 'member3'
        reviewed = confirm_imported_draft(reviewed)
        self.assertFalse(any('分享技能目标待确认' in item for item in missing_fields(reviewed)))

    def test_reviewed_import_still_waits_for_current_observation(self):
        reviewed = confirm_imported_draft(self.draft())
        request = build_request(reviewed)
        result = preflight(request, None)
        self.assertFalse(request['device_dispatch'])
        self.assertFalse(result['device_dispatch'])
        self.assertEqual(result['status'], 'pause')
        self.assertIn('等待当前回合实时观测', result['blockers'])
        self.assertEqual(request['plan']['chaldea_import']['source'], reviewed['chaldea_import']['source'])


if __name__ == '__main__':
    unittest.main()
