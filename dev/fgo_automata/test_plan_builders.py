import unittest
from pathlib import Path
from turn_plan import new_plan, save_plan, load_plan
from plan_builders import planned_front, np_bb_group
import test_turn_plan


class BuildersTests(unittest.TestCase):
    def test_swap_identity_not_initial_position(self):
        p = new_plan(2)
        p['turns'][0]['regular_actions'] = [dict(action_id='swap',kind='swap',out_ref='member1',in_ref='member6')]
        self.assertEqual(planned_front(p,1), ['member6','member2','member3'])
        self.assertEqual(np_bb_group('member6')['attack_sequence'][0]['owner_ref'],'member6')
    def test_invalid_swap_not_guessed(self):
        p = new_plan(1)
        p['turns'][0]['regular_actions'] = [dict(action_id='swap',kind='swap',out_ref='member4',in_ref='member1')]
        with self.assertRaises(ValueError): planned_front(p,0)


class QuickEditorTests(unittest.TestCase):
    setUp = test_turn_plan.EditorTests.setUp
    tearDown = test_turn_plan.EditorTests.tearDown
    def test_nine_skill_click_order_targets_and_npbb(self):
        import tempfile
        e = self.editor
        order = [(2,3),(1,2),(3,1),(1,1),(2,2),(3,3),(1,3),(2,1),(3,2)]
        e.quick_target.set(e.member_names()['member2'])
        for slot, number in order: e.quick_skill('member%d'%slot,number)
        actions=e.plan['turns'][0]['regular_actions']
        self.assertEqual([(a['actor_ref'],a['skill']) for a in actions], [('member%d'%s,n) for s,n in order])
        self.assertTrue(all(a['target_ref']=='member2' for a in actions))
        e.store_item('groups',None,np_bb_group('member1'))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'nine.json';save_plan(e.plan,path);p=load_plan(path)
        self.assertEqual(p['turns'][0]['regular_actions'],actions)
        self.assertEqual([a.get('color', 'NP') for a in p['turns'][0]['groups'][0]['attack_sequence']],['NP','B','B'])
