from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from alice_t1_test import build,TITLE,ROOT
from turn_plan import save_plan,load_plan,missing_fields
from execution_handoff import build_request,preflight,offline_review
from support_policy import freeze_support


class AliceT1Tests(unittest.TestCase):
    def test_named_single_turn_full_contract_roundtrip(self):
        p=build();self.assertEqual(p['title'],TITLE);self.assertEqual(len(p['turns']),1)
        self.assertNotIn('archived_turns',p)
        self.assertFalse(any(k.startswith('t2_') for k in p['scenario_review']))
        self.assertEqual(freeze_support(p)['blockers'],[])
        for k in ['ascension','relation','servant_level']:
            self.assertEqual(p['support_conditions'][k]['mode'],'any')
        t=p['turns'][0]
        self.assertEqual([g['gate_order'] for g in t['groups']],['QAB','BAA'])
        self.assertTrue(all(c['require_critical'] for g in t['groups'] for c in g['attack_sequence']))
        self.assertEqual([(a['actor_ref'],a['skill']) for a in t['sl_actions']],[('member2',3),('member3',2)])
        self.assertEqual(len(t['regular_actions']),10)
        self.assertEqual(p['execution_scope']['on_success'],'stop')
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'plan.json';save_plan(p,f);self.assertEqual(load_plan(f),p)
        req=build_request(p);steps=offline_review(req)['ordered_steps']
        self.assertEqual(len(steps),10)
        self.assertEqual(sum(s['action']['kind']=='swap' for s in steps),1)
        self.assertFalse(req['device_dispatch']);self.assertEqual(preflight(req,None)['status'],'pause')
        self.assertFalse(any(x.startswith(('T2：','T3：','T4：')) for x in missing_fields(p)))

    def test_original_editor_commits_single_turn_without_losing_scope_or_conditions(self):
        import tkinter as tk
        from plan_editor import PlanEditor
        root=tk.Tk();root.withdraw()
        try:
            p=build();before=deepcopy(p);editor=PlanEditor(root,ROOT,p)
            self.assertEqual(editor.turn_list.size(),1)
            self.assertEqual(editor.lists['regular_actions'].size(),10)
            self.assertEqual(editor.lists['groups'].size(),2)
            self.assertEqual(editor.lists['sl_actions'].size(),2)
            editor.commit();self.assertEqual(editor.plan['execution_scope'],before['execution_scope'])
            self.assertEqual(editor.plan['support_conditions'],before['support_conditions'])
            self.assertEqual(editor.plan['turns'],before['turns'])
        finally:root.destroy()


if __name__=='__main__':unittest.main()
