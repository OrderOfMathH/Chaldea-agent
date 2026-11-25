"""Explicit synthetic six-slot semantics; no physical swap acceptance."""
from copy import deepcopy
import unittest
from team_formation03_delta import compare_requested_swap_1_2

class DeltaTests(unittest.TestCase):
    def before(self):
        return dict(slots=[dict(slot=i,atlas_id=n,support=True if i==4 else None)
            for i,n in enumerate([505500,605200,1001800,205400,106500,1102200],1)])
    def after(self):
        b=self.before();b['slots'][0]['atlas_id']=605200;b['slots'][1]['atlas_id']=505500;return b
    def test_exact_swap_requires_all_six(self):
        result=compare_requested_swap_1_2(self.before(),self.after())
        self.assertTrue(result['requested_layout_candidate']);self.assertFalse(result['accepted'])
    def test_wrong_backline_not_success(self):
        b=self.after();b['slots'][4]['atlas_id'],b['slots'][5]['atlas_id']=1102200,106500
        self.assertFalse(compare_requested_swap_1_2(self.before(),b)['requested_layout_candidate'])
    def test_unknown_slot_cannot_use_expected_party(self):
        b=self.after();b['slots'][4]['atlas_id']=None;b['expected_party']=[505500,605200]
        self.assertEqual(compare_requested_swap_1_2(self.before(),b)['status'],'unknown')
    def test_support_moved_not_success(self):
        b=self.after();b['slots'][3]['support']=None;b['slots'][0]['support']=True
        self.assertFalse(compare_requested_swap_1_2(self.before(),b)['requested_layout_candidate'])
    def test_no_swap_is_not_success(self):
        self.assertFalse(compare_requested_swap_1_2(self.before(),self.before())['requested_layout_candidate'])

if __name__=='__main__':unittest.main()
