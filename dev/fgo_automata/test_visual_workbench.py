import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
from plan_editor import PlanEditor
from turn_plan import save_plan, load_plan
from visual_model import read_catalog, video_sample, set_servant, execution_preview

ROOT=Path(__file__).parent


def widgets(parent):
    for widget in parent.winfo_children():
        yield widget
        yield from widgets(widget)


def button(parent, text):
    return next(w for w in widgets(parent) if w.winfo_class() in ('TButton','Button') and w.cget('text')==text)


class VisualTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.withdraw()
        self.catalog=read_catalog(ROOT)
        self.editor=PlanEditor(self.root,ROOT,video_sample(self.catalog))

    def tearDown(self):self.root.destroy()

    def test_choose_keeps_identity_and_persists_metadata(self):
        e=self.editor;e.visual.choose('member1');button(e,'使用此从者').invoke()
        self.assertEqual(e.plan['party'][0]['party_member_id'],'member1')
        self.assertEqual(e.plan['party'][0]['data_ref']['svt_id'],605200)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'roundtrip.json';save_plan(e.plan,path)
            self.assertEqual(load_plan(path),e.plan)

    def test_target_popup_appends_and_reorder(self):
        e=self.editor;e.visual.target('member2',1)
        choice=next(w for w in widgets(e) if w.winfo_class()=='TRadiobutton' and w.cget('value')=='member3')
        choice.invoke();button(e,'追加到动作列表').invoke()
        e.visual.target('member1',2);button(e,'追加到动作列表').invoke()
        e.visual.timeline.selection_set(1);e.visual.move(-1)
        actions=e.plan['turns'][0]['regular_actions']
        self.assertEqual(actions[0]['actor_ref'],'member1');self.assertEqual(actions[1]['target_ref'],'member3')

    def test_visual_cards_np_and_two_red_and_separate_gate(self):
        e=self.editor;e.plan['turns'][0]['regular_actions']=[]
        picker=e.visual.cards();picker.pick(('member1',0))
        red=[k for k,c in picker.definitions.items() if c.get('owner_ref')=='member1' and c.get('color')=='B']
        self.assertEqual(len(red),2)
        picker.pick(red[0]);picker.pick(red[1]);picker.pick(red[0]);picker.apply()
        group=e.plan['turns'][0]['groups'][-1]
        self.assertEqual(group['gate_order'],'BB');self.assertEqual(len(group['attack_sequence']),3)
        self.assertEqual(group['attack_sequence'][0]['card_kind'],'np')
        self.assertTrue(group['attack_sequence'][1]['require_critical'])
        self.assertFalse(group['attack_sequence'][2]['require_critical'])

    def test_save_open_real_controls_and_preview(self):
        e=self.editor;e.visual.target('member2',1);button(e,'追加到动作列表').invoke()
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'ui.json')
            with patch('plan_editor.filedialog.asksaveasfilename',return_value=path):self.assertTrue(e.save())
            with patch('plan_editor.filedialog.askopenfilename',return_value=path):e.open()
            self.assertIn('久远寺有珠[推算位置 2] 技能 1',execution_preview(e.plan))
            e.visual.preview()
            self.assertTrue(any(w.winfo_class()=='Text' for w in widgets(e)))

    def test_preview_updates_identity_after_swap(self):
        plan=video_sample(self.catalog)
        plan['turns'][0]['regular_actions']=[dict(action_id='swap',kind='swap',out_ref='member1',in_ref='member6'),dict(action_id='s',kind='skill',actor_ref='member6',skill=1,target_ref=None)]
        preview=execution_preview(plan)
        self.assertIn('终结的伊丽莎白[推算位置 1] 技能 1',preview)
        self.assertFalse(plan['executable'])


if __name__=='__main__':unittest.main()
