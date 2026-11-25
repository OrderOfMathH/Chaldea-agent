"""Presentation-only regression for returned selection, not a game fixture."""
from copy import deepcopy
import unittest
from editor_task_view import entry_receipt_view,task_text,budget_summary

class Gen11ViewTests(unittest.TestCase):
    def setUp(self):
        self.data=dict(task_id='a'*32,status='stopped',stop_latched=True,requires_reconciliation=True,
            startup=dict(owner_released=True,device_connected=False),
            shared_budget=dict(remaining=dict(timeout_ms=491311,max_inputs=199)),progress={})
        a=dict(kind='select_support',action_id='old-ticket',dispatch_state='awaiting_effect',
               context=dict(run_id='s',quest_attempt_id='q'))
        self.store=dict(status='read_only_snapshot',state=dict(session_id='s',quest_attempt_id='q',
            native_v2_dispatches=1,local_execution_receipt=dict(action=a,effect_verified=False),
            entry_readonly_poststates=dict(post=dict(task_id='a'*32,action_id='old-ticket',correlation_only=True,
                effect_verified=False,frames=[dict(frame=dict(frame_id='old1',original_path='history-1.png'),capture_to_readable_ms=1000),
                    dict(frame=dict(frame_id='old2',original_path='history-2.png'),capture_to_readable_ms=797)]))),
            entry_state=dict(pending=a,game_dispatch_count=1,entry_count=0))
    def test_pending_not_lost_when_battle_operation_and_entry_action_null(self):
        self.data['progress'].update(pending_operation=None,entry_progress=dict(action=None))
        v=entry_receipt_view(self.data,self.store)
        self.assertEqual(v['status'],'awaiting_effect');self.assertEqual(v['action_id'],'old-ticket')
        text=task_text(self.data,self.store)
        self.assertIn('记录的输入尝试/预留计数：1',text);self.assertIn('不得重发选择',text)
        self.assertIn('导航尝试/预留累计1次',text);self.assertIn('491311ms / 199次输入额度',text)
    def test_old_frames_never_effect_or_current_scene(self):
        v=entry_receipt_view(self.data,self.store)
        self.assertFalse(v['effect_verified']);self.assertEqual(len(v['poststate_frames']),2)
        self.assertTrue(all('非当前帧' in f['evidence_scope'] for f in v['poststate_frames']))
        self.assertFalse(v['automatic_retry']);self.assertEqual(v['counters']['entry_count'],0)
    def test_mismatched_receipt_context_and_other_action_frames_rejected(self):
        changed=deepcopy(self.store);changed['entry_state']['pending']['context']['quest_attempt_id']='other'
        self.assertEqual(entry_receipt_view(self.data,changed)['status'],'unknown')
        self.store['state']['entry_readonly_poststates']['post']['action_id']='other'
        self.assertEqual(entry_receipt_view(self.data,self.store)['poststate_frames'],[])
    def test_public_continuation_and_reconciliation_only_display(self):
        self.data['progress'].update(entry_pending=self.store['entry_state']['pending'],
            entry_effect_reconciliations=dict(r=dict(status='pending_01')),
            continuation_parent=dict(task_id='parent',status='not_started'))
        before=deepcopy(self.data);v=entry_receipt_view(self.data,self.store)
        self.assertEqual(v['effect_reconciliations']['r']['status'],'pending_01')
        self.assertEqual(v['continuation']['task_id'],'parent');self.assertEqual(before,self.data)
        self.assertIn('未知',budget_summary({}))
        self.data['progress']['entry_pending']=None
        self.assertEqual(entry_receipt_view(self.data,self.store)['status'],'no_pending')

    def test_precommand_reservation_and_old_success_never_claim_real_aggregate(self):
        # One focused presentation check: gen31-style precommand failure and
        # the old returned selection both retain counters, never grant truth.
        for count,receipt in [(17,dict(actual_device_dispatch=True,native_commands=0,reason='frame_expired')),
                              (1,dict(kind='native_call_returned',effect_confirmed=False))]:
            with self.subTest(count=count):
                data=deepcopy(self.data);store=deepcopy(self.store)
                data['progress'].update(native_v2_dispatches=count,game_actions=count,receipt=receipt)
                store['state']['native_v2_dispatches']=count
                store['entry_state']['game_dispatch_count']=count
                before=deepcopy(data);text=task_text(data,store)
                self.assertIn('记录的输入尝试/预留计数：'+str(count),text)
                self.assertIn('导航尝试/预留累计%d次（不等于真实命令次数）'%count,text)
                self.assertIn('真实ADB输入总数："未知',text)
                self.assertNotIn('真实游戏输入%d'%count,text)
                self.assertEqual(before,data)

if __name__=='__main__':unittest.main()
