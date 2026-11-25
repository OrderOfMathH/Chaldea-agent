"""Stopped original inspect -> explicit synthetic read-only review -> original child."""
from copy import deepcopy
from pathlib import Path
import json,uuid
from unittest.mock import patch
import test_battle_continuation01 as base
from execution_pages import digest
import execution_inspect_reconcile as review


class InspectReviewTests(base.BattleContinuationTests):
    def stopped_inspect(self):
        self.build();op=self.dispatch(self.request('inspect_cards'));self.visible=self.effect(op)
        with self.h.b.store.transaction() as db:
            state=self.h.b.store.state(db);state['local_execution_receipt']=dict(event='fixture_observation_wait')
            self.h.b.store.save(db,state)
        self.stop_parent();self.op=self.parent_bridge.get_operation(op['operation_id'])
        self.reason=self.h.state()['reason'];self.cost=self.service.family_budget(self.parent_id)
        self.request_value=self.service.request_inspect_effect_reconciliation(self.parent_id,'inspect-review',
            op['operation_id'],digest(self.op),'fixture','synthetic-new-readonly-window')
        return self.op

    def pixels(self,bridge,session,raw,state,op):
        fields={k:deepcopy(self.visible[k]) for k in ('scene','battle_context','party_slots','cards','np')}
        fields['card_selection']=[]
        if getattr(self,'change',None):self.change(fields)
        return dict(frame=dict(frame_id=raw['frame_id'],sha256=raw['sha256']),fields={k:dict(status='candidate',value=v,
            evidence=[dict(frame_id=raw['frame_id'],frame_sha256=raw['sha256'])]) for k,v in fields.items()},
            accepted=False,device_dispatch=False)

    def fresh(self):
        s=self.session();s.connect();self.review_session=s
        raw=s.capture();now=s.clock();return s,raw,dict(now,now_ms=now['now_ms']+30000)

    def test_formal_inspect_commits_same_operation_then_original_child_backs_once(self):
        op=self.stopped_inspect();s,raw,expiry=self.fresh();before_calls=len(self.fake.calls)
        result=review.review_and_commit(self.parent_bridge,s,raw,'inspect-review',expiry,fixture_reader=self.pixels)
        self.assertEqual(result['status'],'inspect_effect_committed');self.assertFalse(result['registry_acceptance_changed'])
        state=self.h.state();self.assertEqual(state['phase'],'stopped');self.assertEqual(state['reason'],self.reason)
        self.assertEqual(state['cursor'],0);self.assertEqual(state['used_actions'],[]);self.assertIsNone(state['pending_operation'])
        self.assertEqual(state['native_v2_initial_card_gate']['status'],'available')
        self.assertFalse(any('tap' in call for call in self.fake.calls[before_calls:]))
        committed=self.parent_bridge.get_operation(op['operation_id'])
        self.assertEqual(committed['native_steps'],op['native_steps']);self.assertEqual(committed['native_timing'],op['native_timing'])
        self.assertEqual(self.service.family_budget(self.parent_id),self.cost)
        self.before=deepcopy(state)
        s.disconnect();out=self.create();self.new_owner(out,generation=2)
        from owned_task_loop import consume_native
        back=consume_native(self.r,self.current('battle_cards'))['result']
        self.assertEqual(back['action']['kind'],'back_from_cards');self.assertEqual(back['inspection_operation_id'],op['operation_id'])
        count=len([c for c in self.fake.calls if 'tap' in c]);self.dispatch(back)
        self.assertEqual(len([c for c in self.fake.calls if 'tap' in c])-count,1)
        self.assertEqual(self.parent_bridge.store.stop_file.stat().st_mtime_ns,self.old_stop)

    def test_unknown_selected_changed_page_boot_or_missing_return_never_commits(self):
        op=self.stopped_inspect()
        changes=[lambda f:f.update(card_selection=[dict(kind='normal',slot=1,owner='member3')]),
            lambda f:f.update(scene='battle_attack_marker'),lambda f:f['cards'][0].update(owner=None),
            lambda f:f.update(np={}),lambda f:f.update(battle_context=dict(wave=2,turn=1))]
        for change in changes:
            self.change=change;s,raw,expiry=self.fresh()
            with self.assertRaises(ValueError):review.review_and_commit(self.parent_bridge,s,raw,'inspect-review',expiry,fixture_reader=self.pixels)
            self.assertEqual(self.parent_bridge.get_operation(op['operation_id']),op)
            self.assertEqual(self.h.state()['pending_operation'],op['operation_id']);s.disconnect()
        self.change=None;s,raw,expiry=self.fresh()
        with patch.dict(s.binding,android_boot_id='changed'):
            with self.assertRaisesRegex(ValueError,'device_binding_changed'):
                review.review_and_commit(self.parent_bridge,s,raw,'inspect-review',expiry,fixture_reader=self.pixels)
        s.disconnect()
        with self.parent_bridge.store.transaction() as db:
            changed=deepcopy(op);changed['native_steps'][0]['status']='uncertain';self.parent_bridge.store.save_operation(db,changed)
        with self.assertRaisesRegex(ValueError,'context_or_party_changed'):review.original(self.parent_bridge)

    def test_existing_readonly_host_scope_reserves_time_and_never_dispatches(self):
        self.stopped_inspect()
        from test_capture_cost import BundleDevice
        bundled=BundleDevice();bundled.__dict__.update(self.fake.__dict__);self.fake=bundled
        from task_owner_host import capture_entry_poststate
        now=self.now();scope=dict(schema=review.SCHEMA,scope_id=uuid.uuid4().hex,root=str(self.service.directory),
            task_id=self.parent_id,operation_id=self.op['operation_id'],operation_sha256=digest(self.op),
            binding=self.service.task_status(self.parent_id)['binding'],device_config=dict(install=str(self.root),instance=2,
                command_timeout_seconds=5,binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1'),
            operator='fixture',authorization_ref='synthetic-new-readonly-window',issued=now,
            expires=dict(now,now_ms=now['now_ms']+30000),max_frames=2,reconciliation_request_id='inspect-review')
        health=self.service.directory/'session-host/state.json';health.parent.mkdir(exist_ok=True)
        health.write_text(json.dumps(dict(task_id=self.parent_id,phase='stopped',owner_released=True,lease_held=False,device_connected=False)),encoding='utf8')
        path=self.root/'inspect-scope.json';path.write_text(json.dumps(scope),encoding='utf8')
        def factory(**kwargs):s=self.session();s.connect();return s
        before=len([c for c in self.fake.calls if 'tap' in c])
        with patch('clock_contract.read_clock',side_effect=self.now):
            result=capture_entry_poststate(path,session_factory=factory,fixture_reader=self.pixels)
        self.assertTrue(result['effect_committed']);self.assertEqual(len(result['frames']),2)
        self.assertEqual(len([c for c in self.fake.calls if 'tap' in c]),before)
        budget=self.service.family_budget(self.parent_id)
        self.assertEqual(budget['used']['timeout_ms']-self.cost['used']['timeout_ms'],30000)
        self.assertEqual(budget['used']['max_inputs'],self.cost['used']['max_inputs'])
