import json
from copy import deepcopy
from pathlib import Path
import tempfile
import tkinter as tk
import unittest

from atlas_catalog import search_records, describe_record
from visual_model import read_catalog, set_servant
from turn_plan import new_plan, save_plan, load_plan
from plan_editor import PlanEditor
from test_visual_workbench import widgets, button

ROOT = Path(__file__).parent


class AtlasCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = read_catalog(ROOT)

    def test_real_snapshot_versions_cooldown_and_provenance(self):
        raw = json.loads((ROOT.parents[1] / 'atlas' / 'nice_servant.json').read_text(encoding='utf-8'))
        self.assertEqual(set(self.catalog), {s['id'] for s in raw})
        for servant in raw:
            record = self.catalog[servant['id']]
            self.assertEqual(record['cards'], [{'1':'A','2':'B','3':'Q'}.get(str(c),str(c)) for c in servant['cards']])
            self.assertEqual([(s['skill_id'], s['number'], s['cool_down'], s['detail']) for s in record['skills']],
                             [(s['id'], s['num'], s.get('coolDown', []), s.get('detail', '')) for s in servant['skills']])
        self.assertEqual(len([s for s in self.catalog[100100]['skills'] if s['number'] == 1]), 2)
        self.assertIn('5450', describe_record(self.catalog[100100], 1))
        self.assertIn('2695650', describe_record(self.catalog[100100], 1))
        self.assertEqual(self.catalog[100100]['cards'], ['Q', 'A', 'A', 'B', 'B'])
        self.assertEqual(self.catalog[9943610]['cards'], ['10'] * 5)

    def test_search_alias_and_class_disambiguates(self):
        self.assertEqual([r['svt_id'] for r in search_records(self.catalog, '205400')], [205400])
        matches = search_records(self.catalog, '提亚马特 archer')
        self.assertIn(205400, [r['svt_id'] for r in matches])
        self.assertNotIn(1001200, [r['svt_id'] for r in matches])
        self.assertEqual(search_records(self.catalog, 'definitely-no-such-servant'), [])

    def test_missing_image_is_valid_and_two_members_keep_identity(self):
        record = deepcopy(self.catalog[100100])
        record['faces'] = {'1': None}
        plan = new_plan(1)
        for mid in ('member1', 'member2'):
            plan = set_servant(plan, mid, record)
        self.assertNotEqual(plan['party'][0]['party_member_id'], plan['party'][1]['party_member_id'])
        self.assertIsNone(plan['party'][0]['recognition_ref'])
        self.assertEqual(plan['party'][0]['data_ref']['skill_selection_status'], 'candidates_only_unconfirmed')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'plan.json'
            save_plan(plan, path)
            self.assertEqual(load_plan(path), plan)

    def test_real_picker_search_apply_details_and_no_result(self):
        root = tk.Tk(); root.withdraw()
        try:
            editor = PlanEditor(root, ROOT, new_plan(1))
            editor.visual.choose('member1')
            dialog = next(w for w in editor.winfo_children() if isinstance(w, tk.Toplevel))
            query = next(w for w in widgets(dialog) if w.winfo_class() == 'TEntry')
            query.insert(0, 'no-such-servant')
            editor.visual.picker.search()  # flush the chooser's 160ms search debounce
            self.assertTrue(button(dialog, '使用此从者').instate(['disabled']))
            query.delete(0, 'end'); query.insert(0, '100100')
            editor.visual.picker.search()
            text = next(w for w in widgets(dialog) if w.winfo_class() == 'Text').get('1.0', 'end')
            self.assertIn('5450', text); self.assertIn('2695650', text)
            button(dialog, '使用此从者').invoke()
            self.assertEqual(editor.plan['party'][0]['data_ref']['svt_id'], 100100)
            editor.visual.target('member1', 1)
            button(editor, '追加到动作列表').invoke()
            action = editor.plan['turns'][0]['regular_actions'][0]
            self.assertEqual(action['skill'], 1)
            self.assertIsNone(action['target_ref'])
            self.assertNotIn('skill_id', action)
            self.assertFalse(editor.plan['executable'])
        finally:
            root.update_idletasks()
            root.destroy()


if __name__ == '__main__':
    unittest.main()
