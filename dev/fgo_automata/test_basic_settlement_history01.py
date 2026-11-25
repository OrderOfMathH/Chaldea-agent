"""Historical Finish/settlement pixels with explicit offline receipt/clock fixtures."""
from copy import deepcopy
from pathlib import Path
import unittest

from basic_battle_pixels03 import BasicBattlePixels03
from t1_event_evidence03 import basic_attack_result,get
from test_t1_gap03 import frame,op

VIDEO=Path(__file__).resolve().parent/'evidence/basicpath01/video'


class BasicSettlementHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.reader=BasicBattlePixels03()

    def pixels(self,index,time):
        value=frame('historical-'+str(index),time)
        read=self.reader.read(VIDEO/f'f{index}.png',frame_id=value['frame_id'],stage='result',
            context=value['context'],reference_viewport=[519,33,681,383])
        value.update(read)
        value['evidence_kind']='historical_pixels_with_explicit_synthetic_clock_and_receipt'
        return value

    def example(self):
        before=self.pixels(1590,10);finish=self.pixels(2880,80000);after=self.pixels(3000,90000)
        action=dict(kind='attack',group_id='fixture-basic-group',slots=[1,3,2])
        operation=op(before,['card_1','card_2','card_3'],[11,21,31],
            [before['frame_id'],'fixture-second','fixture-third'],action)
        operation.update(status='returned',attack_origin_scene='battle_cards',attack_inspection_id='fixture-inspect',
            native_timing=dict(created_ms=10,deadline_ms=120010))
        for i,step in enumerate(operation['native_steps']):step['binding']={'entity_id':'fixture-card-'+str(i)}
        after['operation_id']=finish['operation_id']=operation['operation_id']
        return before,finish,after,operation

    def test_actual_reference_scenes_retain_current_anchor_evidence(self):
        for index,scene in ((1215,'target_selection'),(1410,'special_option_selection'),
                            (1590,'battle_cards'),(2880,'battle_animation'),(3000,'battle_result')):
            with self.subTest(index=index):
                result=self.pixels(index,100)
                self.assertEqual(get(result,'scene'),scene)
                self.assertIn(result['evidence']['scene']['derived_from'],result['evidence'])
                self.assertEqual(result['domain'],'historical_scaled_video')
                self.assertFalse(result['native_source_acceptance'])

    def test_separate_finish_and_settlement_allow_90_second_original_attack(self):
        before,finish,after,operation=self.example()
        self.assertIsNone(get(after,'battle.finished'))
        self.assertIsNone(get(after,'attack.finished'))
        result=basic_attack_result(before,after,operation,history=[finish])
        self.assertEqual(result['reasons'],[])
        observed=result['fields']['attack_result']
        self.assertTrue(observed['attack_finished']);self.assertTrue(observed['settlement_observed'])
        self.assertEqual(observed['actual_critical'],[None]*3)
        self.assertIsNone(observed['played_card_entities']);self.assertIsNone(observed['extra_finished'])
        self.assertEqual(result['evidence_frames'],[finish['frame_id'],after['frame_id']])
        self.assertFalse(result['accepted'])

    def test_missing_finish_and_different_operation_cannot_complete(self):
        before,finish,after,operation=self.example()
        self.assertFalse(basic_attack_result(before,after,operation)['fields'])
        finish['operation_id']='other-operation'
        self.assertFalse(basic_attack_result(before,after,operation,history=[finish])['fields'])
        finish['operation_id']=operation['operation_id'];after['operation_id']='other-operation'
        self.assertIn('settlement_operation_changed',basic_attack_result(before,after,operation,history=[finish])['reasons'])

    def test_cross_session_and_stale_finish_evidence_cannot_complete(self):
        before,finish,after,operation=self.example()
        changed=deepcopy(finish);changed['context']['session_id']='another-session'
        self.assertIn('attempt_or_identity_card_context_changed',basic_attack_result(before,after,operation,history=[changed])['reasons'])
        changed=deepcopy(finish);changed['evidence']['battle.finished']['frame_id']='old-frame'
        self.assertIn('battle_finish_frame_missing_for_original_attack',basic_attack_result(before,after,operation,history=[changed])['reasons'])

    def test_finish_must_follow_last_return_and_precede_settlement(self):
        before,finish,after,operation=self.example()
        for time in (20,90000,90001):
            with self.subTest(time=time):
                changed=deepcopy(finish);changed['clock']['captured_ms']=time
                self.assertFalse(basic_attack_result(before,after,operation,history=[changed])['fields'])
        operation['native_steps'][-1]['status']='uncertain'
        self.assertIn('returned_original_leaf_missing',basic_attack_result(before,after,operation,history=[finish])['reasons'])

    def test_original_120_second_or_shorter_authorization_window_still_applies(self):
        before,finish,after,operation=self.example()
        after['clock']['captured_ms']=120011
        self.assertIn('frame_gap_or_order_invalid',basic_attack_result(before,after,operation,history=[finish])['reasons'])
        after['clock']['captured_ms']=90000;operation['native_timing']['deadline_ms']=30010
        self.assertIn('frame_gap_or_order_invalid',basic_attack_result(before,after,operation,history=[finish])['reasons'])


if __name__=='__main__':unittest.main()
