from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from turn_plan import (new_plan, resize_turns, make_group, validate, missing_fields,
                       save_plan, load_plan, migrate, preview_turn, retry_for_turn)
from card_preview import preview


def skill(aid, actor='member1', number=1):
    return dict(action_id=aid, kind='skill', actor_ref=actor, skill=number, target_ref=None)


def group(owner='member1'):
    g = make_group(owner, 'AA')
    g['attack_sequence'] = [dict(card_kind='np', owner_ref=owner)] + [
        dict(card_kind='normal', owner_ref=owner, color='A', require_critical=True),
        dict(card_kind='normal', owner_ref=owner, color='A', require_critical=False)]
    return g


def observation(turn=6):
    return dict(source='manual_annotation', wave=1, turn=turn, cards=[
        dict(slot=i+1, owner='member1', color=c) for i, c in enumerate('QAABB')])


class TurnPlanTests(unittest.TestCase):
    def test_n_turns_independent(self):
        p = new_plan(8)
        for i, t in enumerate(p['turns']):
            t['regular_actions'].append(skill('regular%d' % i, number=i % 3 + 1))
            t['sl_actions'].append(skill('sl%d' % i))
            t['groups'].append(group())
        validate(p)
        p['turns'][7]['groups'][0]['attack_sequence'][1]['require_critical'] = False
        self.assertTrue(p['turns'][0]['groups'][0]['attack_sequence'][1]['require_critical'])
        self.assertEqual([t['turn'] for t in p['turns']], list(range(1, 9)))

    def test_resize_preserves_tail_after_save(self):
        p = new_plan(7); p['turns'][6]['sl_actions'] = [skill('last')]
        before = deepcopy(p['turns'])
        resize_turns(p, 3)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / '中文剧本.json'; save_plan(p, path); p = load_plan(path)
        resize_turns(p, 5); resize_turns(p, 2); resize_turns(p, 7)
        self.assertEqual(p['turns'], before)
        self.assertEqual(p['inactive_turns'], [])

    def test_large_and_invalid_count(self):
        self.assertEqual(len(new_plan(150)['turns']), 150)
        for value in [0, -1, True, 2.5, '5']:
            with self.assertRaises(ValueError): new_plan(value)

    def test_draft_migration_keeps_unknowns(self):
        path = Path(__file__).resolve().parents[2] / 'docs/design/turn-plan.draft.json'
        original = json.loads(path.read_text(encoding='utf-8'))
        p = migrate(original)
        self.assertIsNone(p['turns'][0]['regular_actions'])
        self.assertIsNone(p['turns'][0]['sl_actions'])
        self.assertIsNone(p['turns'][0]['groups'][0]['attack_sequence'][0]['require_critical'])
        self.assertEqual(p['turns'][1]['groups'][0]['attack_sequence'], [])
        self.assertIn('attack_order', original['turns'][0]['groups'][0])
        resize_turns(p, 6); validate(p)

    def test_np_and_aa_roundtrip_and_preview_turn_six(self):
        p = new_plan(6); p['turns'][5]['groups'] = [group()]
        p['turns'][5]['regular_actions'] = [skill('main', number=3)]
        p['turns'][5]['sl_actions'] = [skill('sl-six', actor='member2')]
        with tempfile.TemporaryDirectory() as d:
            planpath, obspath = Path(d)/'plan.json', Path(d)/'obs.json'
            save_plan(p, planpath)
            obspath.write_text(json.dumps(observation()), encoding='utf-8')
            self.assertEqual(load_plan(planpath), p)
            r = preview(planpath, obspath, 5)
        self.assertEqual(r['turn'], 6)
        self.assertEqual(r['match']['status'], 'available')
        self.assertFalse(r['executable'])

    def test_turn_identity_not_wave(self):
        p = new_plan(5); p['turns'][4]['groups'] = [group()]
        with self.assertRaises(ValueError): preview_turn(p, observation(1), 4)
        self.assertEqual(preview_turn(p, observation(5), 4)['status'], 'available')

    def test_retry_uses_only_selected_turn_skills(self):
        p = new_plan(6)
        p['turns'][0]['sl_actions'] = [skill('sl-first')]
        p['turns'][5]['sl_actions'] = [skill('sl-sixth')]
        p['turns'][5]['groups'] = [group()]
        cursor = retry_for_turn(p, 5, preview_turn(p, observation(), 5))
        cursor.acknowledge('attack', 'failed'); cursor.acknowledge('restore', 'passed')
        self.assertEqual(cursor.next_action(), ('skill', 'sl-sixth'))
        self.assertEqual(cursor.sl_count, 0)

    def test_partial_configuration_is_saved_but_reported(self):
        p = new_plan(4); p['turns'][3]['groups'] = [make_group('member1', 'AA')]
        issues = missing_fields(p)
        self.assertTrue(any('T4' in x and '三位置' in x for x in issues))
        self.assertEqual(p['turns'][3]['groups'][0]['attack_sequence'], [])

    def test_target_swap_and_identity_validation(self):
        p = new_plan(4)
        p['turns'][3]['regular_actions'] = [dict(action_id='s', kind='swap', out_ref='member1', in_ref='member6')]
        p['turns'][3]['sl_actions'] = [skill('m', actor='master')]
        validate(p)
        p['turns'][3]['regular_actions'][0]['in_ref'] = 'screen_slot_1'
        with self.assertRaises(ValueError): validate(p)

    def test_invalid_save_does_not_replace_valid_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'p.json'; p = new_plan(4); save_plan(p, path)
            before = path.read_bytes(); p['executable'] = True
            with self.assertRaises(ValueError): save_plan(p, path)
            self.assertEqual(path.read_bytes(), before)

    def test_retry_rejects_other_turn_groups(self):
        p = new_plan(6)
        p['turns'][0]['groups'] = [group()]
        p['turns'][5]['groups'] = [group()]
        match = preview_turn(p, observation(1), 0)
        with self.assertRaises(ValueError): retry_for_turn(p, 5, match)

    def test_duplicate_np_and_missing_color_rejected(self):
        p = new_plan(1); g = group(); p['turns'][0]['groups'] = [g]
        g['attack_sequence'][1] = deepcopy(g['attack_sequence'][0])
        with self.assertRaises(ValueError): validate(p)
        g['attack_sequence'][1] = dict(card_kind='normal', owner_ref='member1', require_critical=False)
        with self.assertRaises(ValueError): validate(p)


class EditorTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from plan_editor import PlanEditor
        self.window = tk.Tk(); self.window.withdraw()
        self.editor = PlanEditor(self.window, Path(__file__).parent)
        self.window.update_idletasks()

    def tearDown(self):
        self.window.destroy()

    def test_resize_switch_save_and_reload(self):
        e = self.editor
        e.count_var.set('6'); e.resize()
        self.assertEqual(e.turn_list.size(), 6)
        e.turn_list.selection_clear(0, 'end'); e.turn_list.selection_set(5); e.select_turn()
        e.wave_var.set('2'); e.break_var.set('要求'); e.enemy_var.set('enemy2')
        e.commit(); e.store_item('regular_actions', None, skill('six'))
        e.store_item('sl_actions', None, skill('sl-six'))
        e.store_item('groups', None, group())
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d)/'六回合.json')
            with patch('plan_editor.filedialog.asksaveasfilename', return_value=path):
                self.assertTrue(e.save())
            e.count_var.set('2'); e.resize(); e.count_var.set('6'); e.resize()
            with patch('plan_editor.messagebox.askyesnocancel', return_value=False), patch('plan_editor.filedialog.askopenfilename', return_value=path):
                e.open()
            self.assertEqual(e.plan['turns'][5]['wave'], 2)
            self.assertEqual(e.plan['turns'][5]['sl_actions'][0]['action_id'], 'sl-six')
            self.assertEqual(e.plan['turns'][0]['sl_actions'], [])

    def test_host_install_singleton_no_device_needed(self):
        from plan_editor import install
        class Menu:
            pass
        menu = Menu(); menu.bb = self.window
        editor = install(menu, Path(__file__).parent)
        win = menu._automata_plan_window
        install(menu, Path(__file__).parent)
        self.assertIs(menu._automata_plan_window, win)
        self.assertIsNotNone(editor)
        win.destroy()

    def test_break_icon_option_saved_and_reopened_in_original_editor(self):
        e = self.editor
        e.break_var.set('要求'); e.enemy_var.set('enemy2')
        e.break_method_var.set('Break图标或血条变化'); e.commit()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'break-option.json'; save_plan(e.plan, path)
            e.plan = load_plan(path); e.show_turn()
        self.assertEqual(e.break_method_var.get(), 'Break图标或血条变化')
        self.assertEqual(e.plan['turns'][0]['result_requirements']['break_detection'], 'icon_or_bar')

    def test_group_and_skill_dialogs_commit_user_choices(self):
        import tkinter as tk
        from tkinter import ttk
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        e = self.editor
        e.edit_item('groups')
        win = next(w for w in e.winfo_children() if isinstance(w, tk.Toplevel))
        widgets = list(descendants(win))
        entry = next(w for w in widgets if isinstance(w, ttk.Entry) and not isinstance(w, ttk.Combobox))
        entry.insert(0, 'AA')
        combos = [w for w in widgets if isinstance(w, ttk.Combobox)]
        combos[2].set('宝具'); combos[5].set('A'); combos[6].set('要求'); combos[8].set('A')
        next(w for w in widgets if isinstance(w, ttk.Button) and w.cget('text') == '保存本组').invoke()
        seq = e.plan['turns'][0]['groups'][0]['attack_sequence']
        self.assertEqual([x['card_kind'] for x in seq], ['np', 'normal', 'normal'])
        self.assertTrue(seq[1]['require_critical'])
        e.edit_item('sl_actions')
        win = next(w for w in e.winfo_children() if isinstance(w, tk.Toplevel))
        widgets = list(descendants(win)); combos = [w for w in widgets if isinstance(w, ttk.Combobox)]
        combos[1].current(1); combos[2].set('3'); combos[3].current(0)
        next(w for w in widgets if isinstance(w, ttk.Button) and w.cget('text') == '保存动作').invoke()
        action = e.plan['turns'][0]['sl_actions'][0]
        self.assertEqual((action['actor_ref'], action['skill'], action['target_ref']), ('member2', 3, 'member1'))


if __name__ == '__main__':
    unittest.main()
