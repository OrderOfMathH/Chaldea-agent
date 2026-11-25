from copy import deepcopy
from pathlib import Path
import os
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
from plan_editor import PlanEditor
from turn_plan import load_plan
from card_rules import match_groups,evaluate_result,RetryCursor
from card_picker import automatic_gate

ROOT=Path(__file__).parent
BASE=ROOT/'plans/alice-max-t1-test-1.0.json'

class CardPickerTests(unittest.TestCase):
    def setUp(self):
        self.raw=BASE.read_bytes();self.offline=patch.dict(os.environ,{'FGO_UI_OFFLINE':'1'});self.offline.start()
        self.win=tk.Tk();self.win.withdraw();self.e=PlanEditor(self.win,ROOT,load_plan(BASE))
    def tearDown(self):
        self.win.destroy();self.offline.stop();self.assertEqual(BASE.read_bytes(),self.raw)
    def nab(self):
        picker=self.e.visual.cards();self.assertEqual(picker.rows['member2'],['Q','Q','A','A','B'])
        self.assertEqual(picker.tiles[('member2',0)][0].cget('text'),'宝具 N · Q')
        picker.pick(('member2',0));picker.pick(('member2',3));picker.pick(('member2',5));picker.pick(('member2',5))
        return picker
    def test_nab_gate_and_per_card_critical_save_reload_undo(self):
        before=deepcopy(self.e.plan);p=self.nab()
        self.assertEqual(p.gate.get(),'AB');self.assertEqual(p.owner.get(),'member2')
        self.assertEqual([c.get('require_critical') for c in p.seq],[None,False,True])
        self.assertIn('3rd ★',p.tiles[('member2',5)][1].cget('text'));p.apply()
        group=deepcopy(self.e.plan['turns'][0]['groups'][-1])
        self.assertEqual(group['required_counts'],{'A':1,'B':1})
        self.e.undo(-1);self.assertEqual(self.e.plan,before);self.e.undo(1)
        with tempfile.TemporaryDirectory() as temp:
            f=Path(temp)/'nab.json'
            with patch('plan_editor.filedialog.asksaveasfilename',return_value=str(f)):self.e.save()
            with patch('plan_editor.filedialog.askopenfilename',return_value=str(f)):self.e.open()
            self.assertEqual(self.e.plan['turns'][0]['groups'][-1],group)
        self.assertEqual(self.e.plan['turns'][0]['sl_actions'],before['turns'][0]['sl_actions'])
    def test_actual_shared_missing_gate_critical_and_sl_semantics(self):
        p=self.nab();p.apply();g=self.e.plan['turns'][0]['groups'][-1]
        cards=[dict(slot=i+1,owner='member2' if i<2 else 'member3',color=c) for i,c in enumerate('ABQQQ')]
        self.assertEqual(match_groups(cards,[g])['status'],'available')
        cards[1]['owner']='member3';self.assertEqual(match_groups(cards,[g])['status'],'missing')
        cards[1]['owner']=None;self.assertEqual(match_groups(cards,[g])['status'],'unknown')
        required=[False]+[c['require_critical'] for c in g['attack_sequence'][1:]]
        for a in (False,True,None):self.assertEqual(evaluate_result(required,[None,a,True],False,None,True),'passed')
        self.assertEqual(evaluate_result(required,[None,True,False],False,None,True),'failed')
        self.assertEqual(evaluate_result(required,[None,False,None],False,None,True),'unknown')
        cursor=RetryCursor([g['group_id']],[a['action_id'] for a in self.e.plan['turns'][0]['sl_actions']])
        cursor.acknowledge('attack','failed');self.assertEqual(cursor.next_action()[0],'restore')
    def test_deck_duplicate_click_marks_critical_not_extra_copy_and_np_not_critical(self):
        p=self.nab();p.pick(('member2',0));self.assertEqual(len(p.seq),3)
        self.assertNotIn('require_critical',p.seq[0]);p.pick(('member2',5));self.assertFalse(p.seq[2]['require_critical'])
        p.remove(('member2',3));self.assertEqual(len(p.seq),2)
        self.assertEqual(p.tiles[('member2',5)][1].cget('text'),'2nd')
        p.pick(('member2',4));self.assertEqual(p.gate.get(),'BA')
    def test_legacy_group_no_change_preserves_all_metadata_and_unknown(self):
        original=deepcopy(self.e.plan);group=deepcopy(original['turns'][0]['groups'][0])
        p=self.e.edit_group(0,group);p.apply();self.assertEqual(self.e.plan,original)
    def test_unknown_deck_and_multiple_owners_not_invented(self):
        with self.assertRaises(ValueError):automatic_gate([dict(card_kind='np',owner_ref='member2')])
        p=self.nab();p.clear();p.pick(('member2',3))
        other=next(k for k,c in p.definitions.items() if k[0]!='member2' and c['card_kind']=='normal')
        p.pick(other);p.pick(('member2',0))
        with patch.object(self.e,'error') as error:p.apply();self.assertIn('自动门槛',str(error.call_args))
        self.assertTrue(p.win.winfo_exists())

if __name__=='__main__':unittest.main()
