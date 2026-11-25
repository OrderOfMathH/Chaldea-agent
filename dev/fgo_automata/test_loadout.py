import ast
import json
from copy import deepcopy
from pathlib import Path
import tempfile
import tkinter as tk
import unittest

from loadout import choose_skill, choose_master, selected_skill, skill_summary
from visual_model import read_catalog, set_servant, execution_preview
from turn_plan import new_plan, save_plan, load_plan
from plan_editor import PlanEditor
from test_visual_workbench import widgets, button

ROOT = Path(__file__).parent


class LoadoutTests(unittest.TestCase):
    def setUp(self):
        self.catalog = read_catalog(ROOT)
        self.record = self.catalog[100100]
        self.plan = set_servant(new_plan(1), 'member1', self.record)
        self.variants = [s for s in self.record['skills'] if s['number'] == 1]
        self.masters = json.loads((ROOT/'catalog'/'atlas-local.json').read_text(encoding='utf-8'))['mystic_codes']

    def test_versions_roundtrip_and_reference_cooldown(self):
        for variant in self.variants:
            plan = choose_skill(self.plan, 'member1', self.record, 1, variant['skill_id'], 10)
            self.assertNotIn('skill_config', self.plan['party'][0])
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory)/'plan.json'
                save_plan(plan, path)
                self.assertEqual(load_plan(path), plan)
            description = skill_summary(plan['party'][0], self.record, 1)
            self.assertIn('资料冷却%s' % variant['cool_down'][9], description)
            self.assertFalse(plan['executable'])

    def test_reject_wrong_slot_region_and_level(self):
        wrong_region = dict(self.record, region='NA')
        for record, number, sid, level in [(wrong_region,1,self.variants[0]['skill_id'],1),
                (self.record,2,self.variants[0]['skill_id'],1),
                (self.record,1,self.variants[0]['skill_id'],True),
                (self.record,1,self.variants[0]['skill_id'],11)]:
            with self.assertRaises(ValueError):
                choose_skill(self.plan, 'member1', record, number, sid, level)

    def test_unknown_and_stale_are_not_battle_observations(self):
        plan = choose_skill(self.plan,'member1',self.record,1,None,None)
        self.assertEqual(selected_skill(plan['party'][0],self.record,1),(None,None,False))
        updated = dict(self.record,source_sha256='changed')
        self.assertIn('需复核',skill_summary(plan['party'][0],updated,1))
        self.assertNotIn('资料冷却',skill_summary(plan['party'][0],updated,1))

    def test_identity_change_clears_and_duplicate_members_are_independent(self):
        plan = set_servant(self.plan,'member2',self.record)
        plan = choose_skill(plan,'member1',self.record,1,self.variants[0]['skill_id'],6)
        self.assertNotIn('skill_config',plan['party'][1])
        same = set_servant(plan,'member1',self.record)
        self.assertEqual(same['party'][0]['skill_config'],plan['party'][0]['skill_config'])
        changed = set_servant(plan,'member1',self.catalog[605200])
        self.assertNotIn('skill_config',changed['party'][0])

    def test_master_source_order_and_no_bbc_mapping(self):
        raw = json.loads((ROOT.parents[1]/'atlas'/'nice_mystic_code.json').read_text(encoding='utf-8'))
        self.assertEqual(len(self.masters),len(raw))
        for record, source in zip(self.masters,raw):
            self.assertEqual([s['number'] for s in record['skills']],[s['num'] for s in source['skills']])
            self.assertEqual([s['display_order'] for s in record['skills']],list(range(1,len(source['skills'])+1)))
        plan = choose_master(self.plan,self.masters[0],True,10)
        self.assertIsNone(plan['mystic_code']['bbc_ref'])
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'master.json';save_plan(plan,path)
            self.assertEqual(load_plan(path),plan)
        with self.assertRaises(ValueError):choose_master(plan,self.masters[0],True,11)

    def test_real_skill_and_master_controls_persist_explicit_choices(self):
        root=tk.Tk();root.withdraw()
        try:
            editor=PlanEditor(root,ROOT,self.plan)
            editor.visual.target('member1',1)
            dialog=next(w for w in editor.winfo_children() if isinstance(w,tk.Toplevel))
            combos=[w for w in widgets(dialog) if w.winfo_class()=='TCombobox']
            combos[0].current(2);combos[1].set('10')
            button(dialog,'只保存版本 / 等级').invoke()
            self.assertEqual(editor.plan['party'][0]['skill_config']['1']['skill_id'],self.variants[1]['skill_id'])
            self.assertEqual(editor.plan['turns'][0]['regular_actions'],[])
            editor.visual.target('member1',1)
            button(editor,'追加到动作列表').invoke()
            action=editor.plan['turns'][0]['regular_actions'][0]
            self.assertEqual(action['skill'],1);self.assertNotIn('skill_id',action)
            editor.visual.master_code()
            dialog=next(w for w in editor.winfo_children() if isinstance(w,tk.Toplevel))
            combos=[w for w in widgets(dialog) if w.winfo_class()=='TCombobox']
            combos[0].current(1);combos[1].set('10')
            button(dialog,'保存御主礼装').invoke()
            self.assertEqual(editor.plan['mystic_code']['id'],self.masters[0]['id'])
            preview=execution_preview(editor.plan,self.catalog)
            self.assertIn('非现场剩余冷却',preview)
            self.assertIn('BBC映射未验证',preview)
        finally:
            root.update_idletasks();root.destroy()

    def test_bbc_loader_is_valid_python36(self):
        ast.parse((ROOT/'load_plan.txt').read_text(encoding='utf-8'),feature_version=(3,6))


if __name__ == '__main__':unittest.main()
