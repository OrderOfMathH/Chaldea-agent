"""Explicit offline Store fixtures only; no device/model or grants installed."""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from editor_task_view import read_task_store,temporary_support_view,diagnostic_view,task_text,state_label
from turn_plan import load_plan
from support_policy import digest,freeze_support
from support_debug_scope import snapshot,SCHEMA

ROOT=Path(__file__).parent

class TemporarySupportViewTests(unittest.TestCase):
    def setUp(self):
        self.plan=load_plan(ROOT/'plans/alice-max-t1-independent-test-20261029.json')
        self.scope=dict(first_turn=1,last_turn=1,plan_sha256='p')
        self.binding=dict(plan_sha256='p',scope=self.scope)
        self.state=dict(task_id='a'*32,saved_binding=self.binding,plan_sha256='p',session_id='s',
            quest_attempt_id='q',requested_scope=self.scope,handoff=dict(plan=self.plan),phase='entry',
            native_v2_dispatches=0,entry_progress=None)
        self.now=dict(host_id='h',boot_id='b',domain_id='d',unit='ms',now_ms=1000)
        d=dict(schema=SCHEMA,task_binding=dict(session_id='s',plan_sha256='p',quest_attempt_id='q'),
            scope=self.scope,base_policy_sha256=freeze_support(self.plan)['sha256'],servant_id=205400,
            operator='OFFLINE_TEST',authorization_ref='SYNTHETIC_ONLY',clock={k:v for k,v in self.now.items() if k!='now_ms'},expires_ms=2000)
        self.state['temporary_support_policy']=dict(declaration=d,declaration_sha256=digest(d),snapshot=snapshot(self.plan),
            original_policy_sha256=freeze_support(self.plan)['sha256'],saved_plan_changed=False)
        self.data=dict(task_id='a'*32,binding=self.binding,status='trial_waiting_owner',mode='trial',
            deployment=dict(task_id='a'*32,owner_bound=True,device_connected=True,host_reachable=True),progress={})
        self.store=dict(status='read_only_snapshot',state=self.state,path='OFFLINE_STORE')

    def view(self):return temporary_support_view(self.data,self.store,self.now)
    def resign(self):
        row=self.state['temporary_support_policy'];row['declaration_sha256']=digest(row['declaration'])

    def test_valid_205400_only_and_no_plan_change(self):
        before=deepcopy(self.plan);v=self.view();self.assertTrue(v['active'])
        self.assertEqual(v['remaining_ms'],1000);self.assertIn('205400',v['message'])
        self.assertEqual(before,self.plan)
    def test_expired_reboot_and_missing_clock(self):
        for clock in (None,dict(self.now,now_ms=2001),dict(self.now,boot_id='changed')):
            self.assertFalse(temporary_support_view(self.data,self.store,clock)['active'])
    def test_stop_pause_and_released_owner_never_restore(self):
        for change in (dict(stop_latched=True),dict(requires_reconciliation=True),dict(deployment={})):
            self.assertFalse(temporary_support_view(dict(self.data,**change),self.store,self.now)['active'])
    def test_no_declaration_or_store_keeps_unknown(self):
        self.assertFalse(temporary_support_view(self.data,None,self.now)['active'])
        self.state.pop('temporary_support_policy');self.assertEqual(self.view()['status'],'not_declared')
    def test_task_attempt_scope_tamper_rejected(self):
        original=deepcopy(self.state['temporary_support_policy'])
        for key,val in [('task_binding',dict(session_id='s',plan_sha256='p',quest_attempt_id='old')),('scope',{}),('base_policy_sha256','old')]:
            self.state['temporary_support_policy']=deepcopy(original)
            self.state['temporary_support_policy']['declaration'][key]=val;self.resign()
            self.assertFalse(self.view()['active'])
    def test_extra_restriction_or_bad_snapshot_rejected(self):
        self.state['temporary_support_policy']['snapshot']['conditions']['np_level']=dict(mode='eq',value=5)
        self.assertFalse(self.view()['active'])
    def test_old_np_ce_diagnostics_annotated_not_identity_or_unknown(self):
        for field in ('np_level','craft_essence_id','mlb','skill1'):
            item=dict(path='support_conditions.'+field+'.value',message='old mismatch')
            self.assertIn('本次不适用',diagnostic_view(item,self.view())['display_layer'])
        identity=dict(path='support_conditions.servant_id',message='identity unknown')
        self.assertEqual(identity,diagnostic_view(identity,self.view()))
        item=dict(path='support_conditions.np_level',message='mismatch')
        self.assertEqual(item,diagnostic_view(item,dict(active=False)))
    def test_public_projection_preferred_but_mismatch_unknown(self):
        self.data['progress']['temporary_support_policy']=deepcopy(self.state['temporary_support_policy'])
        self.assertIn('TaskService',self.view()['source']);self.assertTrue(self.view()['active'])
        self.data['progress']['temporary_support_policy']=None
        self.assertEqual(self.view()['status'],'unknown')
    def test_actual_usage_entry_T2_and_apple_unknown_not_zero(self):
        text=task_text(self.data,self.store,self.now)
        self.assertIn('记录的输入尝试/预留计数：0',text);self.assertIn('苹果消耗/库存/前后AP：未知',text)
        self.assertIn('实际T2到达/仅观察记录：未知',text);self.assertIn('T2配牌不限',text)
    def test_paused_status_beats_stale_deployment_device_bound(self):
        d=dict(self.data,status='paused',deployment=dict(state='device_bound'))
        self.assertEqual(state_label(d),'暂停')
    def test_sqlite_readonly_binding_and_missing_no_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.assertEqual(read_task_store(root,self.data)['status'],'unavailable')
            self.assertEqual(list(root.iterdir()),[])
            path=root/'tasks'/self.data['task_id']/'bridge.sqlite3';path.parent.mkdir(parents=True)
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE state (id INTEGER PRIMARY KEY,body TEXT)')
                db.execute('INSERT INTO state VALUES(1,?)',(json.dumps(self.state),))
            db.close()
            before=path.read_bytes();view=read_task_store(root,self.data)
            self.assertEqual(view['status'],'read_only_snapshot');self.assertEqual(path.read_bytes(),before)
            changed=dict(self.data,binding=dict(plan_sha256='wrong'))
            self.assertEqual(read_task_store(root,changed)['status'],'unavailable')

if __name__=='__main__':unittest.main()
