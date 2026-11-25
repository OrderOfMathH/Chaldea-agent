"""Original Store/native executor across released synthetic device owners."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json,tempfile,unittest
from unittest.mock import patch
import test_basic_demo01 as basic
from test_execution_entry_trial import EntryTrialTests
from execution_owned_runtime import OwnedRuntime
from owned_task_loop import consume_native
import execution_battle_continue as continuation


class BattleContinuationTests(unittest.TestCase):
    now=basic.BasicTests.now
    session=basic.BasicTests.session
    build=basic.BasicTests.build
    def setup_grants(self):
        def battle_grant(runtime,grants):
            runtime.authorize_trial(dict(grants['trial'],initial_scene='battle_attack_marker'))
        with patch('owned_task_loop.setup',side_effect=battle_grant):
            basic.BasicTests.setup_grants(self)
    bind=basic.BasicTests.bind
    frame=basic.BasicTests.frame
    request=basic.BasicTests.request
    def dispatch(self,op):
        while op['status']!='returned':
            op=self.r.native_step(self.frame(op))
            self.assertNotEqual(op['status'],'uncertain',op)
        return op
    effect=basic.BasicTests.effect
    gate=basic.BasicTests.gate
    authorization=EntryTrialTests.authorization
    good=EntryTrialTests.good
    nav=EntryTrialTests.nav

    def setUp(self):
        folder=Path(basic.__file__).parent/'evidence/battleprepare01/tmp';folder.mkdir(parents=True,exist_ok=True)
        p=patch.object(tempfile,'tempdir',str(folder.resolve()));p.start();self.addCleanup(p.stop)
        basic.BasicTests.setUp(self);self.service_trial=True

    def committed(self,card_page=False):
        self.build();self.bind()  # Explicit isolated battle fixture after generic entry grant setup.
        if card_page:
            op=self.dispatch(self.request('inspect_cards'));self.r.check_effect(op['operation_id'],self.effect(op))
        else:
            self.gate();op=self.dispatch(self.request());self.r.check_effect(op['operation_id'],self.effect(op))
        return self.h.b.get_operation(op['operation_id'])

    def stop_parent(self):
        self.parent_id=self.tid;self.parent_bridge=self.h.b;self.before=deepcopy(self.h.state())
        self.service.stop_task(self.tid);self.s.disconnect()
        self.service.task_status(self.tid)
        self.old_stop=self.parent_bridge.store.stop_file.stat().st_mtime_ns

    def create(self):return self.service.create_battle_continuation(self.parent_id,'continue-battle','synthetic-explicit-new-window')

    def new_owner(self,result,generation=0):
        self.tid=result['target_task_id'];bridge=self.service._bridge(self.tid)
        self.s=self.session();self.s.connect();self.s.lifecycle_generation=generation
        self.r=OwnedRuntime(bridge,self.s,self.r.scope,mode='offline')
        def state():
            with bridge.store.connect() as db:return bridge.store.state(db)
        self.h=SimpleNamespace(b=bridge,state=state,plan=self.plan)
        self.r.authorize_trial(self.authorization((self.before.get('native_v2_observation') or {}).get('scene') or
            self.h.state()['battle_continuation_checkpoint']['scene']))
        continuation.bind_context(self.r)

    def current(self,scene='battle_attack_marker',changes=None):
        f=self.frame(scene=scene,changes=changes)
        f['field_evidence'].update(scene=f['frame_id'],battle_context=f['frame_id'],party_slots=f['frame_id'],cards=f['frame_id'])
        return f

    def test_committed_skill_continues_at_second_skill_without_copying_cost_events(self):
        first=self.committed();self.stop_parent();budget=self.service.family_budget(self.parent_id)
        out=self.create();self.assertEqual(out,self.create())
        self.assertEqual(out,self.service.inspect_battle_continuation('continue-battle'))
        child=self.service._bridge(out['target_task_id'])
        with child.store.connect() as db:
            s=child.store.state(db);events=[json.loads(r[0]) for r in db.execute('SELECT body FROM events')]
            copies=[json.loads(r[0]) for r in db.execute('SELECT body FROM operations')]
        for k in continuation.PROGRESS:self.assertEqual(s.get(k),self.before.get(k),k)
        self.assertFalse(any(e['event'] in ('trial_leaf_reserved','t1_lifecycle_intent') for e in events))
        self.assertTrue(any(o['operation_id']==first['operation_id'] and o==self.parent_bridge.get_operation(first['operation_id']) for o in copies))
        self.assertIsNone(s['native_v2_observation']);self.assertIsNone(s['native_v2_snapshot'])
        self.assertNotIn('owned_runtime',s);self.assertNotIn('supervised_trial',s)
        self.assertEqual(self.service.family_budget(out['target_task_id']),budget)
        self.new_owner(out);f=self.current()
        with self.assertRaisesRegex(ValueError,'current_observation_required'):self.r.request_native('no-bypass',f)
        op=consume_native(self.r,f)['result']
        self.assertEqual(op['action']['source_action_id'],self.plan['turns'][0]['regular_actions'][1]['action_id'])
        self.assertEqual(self.h.state()['cursor'],1)
        count=len([c for c in self.fake.calls if 'tap' in c]);self.dispatch(op)
        self.assertEqual(len([c for c in self.fake.calls if 'tap' in c])-count,1)
        self.assertEqual(self.parent_bridge.store.stop_file.stat().st_mtime_ns,self.old_stop)
        self.assertEqual(self.parent_bridge.get_operation(first['operation_id'])['status'],'effect_confirmed')

    def test_current_party_context_unknown_stale_and_stop_cannot_activate(self):
        self.committed();self.stop_parent();self.new_owner(self.create())
        for mode in ('party','wave','unknown','attempt','stale'):
            f=self.current()
            if mode=='party':
                f['party_slots']['member1'],f['party_slots']['member2']=2,1;f['front']=deepcopy(f['party_slots'])
            elif mode=='wave':f['battle_context']['wave']=2
            elif mode=='unknown':f['field_evidence']['party_slots']=None
            elif mode=='attempt':f['binding']['quest_attempt_id']='other'
            else:self.ms+=5001
            with self.assertRaises((ValueError,RuntimeError)):continuation.activate(self.r,f)
            self.assertNotIn('battle_continuation_verified',self.h.state())
            self.assertIsNone(self.h.state()['pending_operation'])
        f=self.current();self.r.bridge.store.stop_file.touch()
        with self.assertRaises((ValueError,RuntimeError)):continuation.activate(self.r,f)

    def test_returned_uncertain_intent_or_hidden_unsettled_operation_blocks_child(self):
        original=self.committed();self.stop_parent()
        for status in ('returned','uncertain','intent','dispatched'):
            with self.parent_bridge.store.transaction() as db:
                op=deepcopy(original);op['status']=status;self.parent_bridge.store.save_operation(db,op)
            with self.assertRaisesRegex(ValueError,'unsettled_operation'):self.create()
        with self.parent_bridge.store.transaction() as db:self.parent_bridge.store.save_operation(db,original)
        self.assertEqual(self.parent_bridge.store.stop_file.stat().st_mtime_ns,self.old_stop)

    def test_current_card_page_keeps_original_inspect_but_uses_new_card_entities(self):
        inspected=self.committed(card_page=True);self.stop_parent();out=self.create();self.new_owner(out,generation=3)
        f=self.current('battle_cards')
        for card in f['cards']:card['entity_id']='new-owner-'+str(card['slot'])
        op=consume_native(self.r,f)['result']
        self.assertEqual(op['action']['kind'],'back_from_cards')
        self.assertEqual(op['inspection_operation_id'],inspected['operation_id'])
        self.assertEqual(self.h.state()['cursor'],0)
        self.dispatch(op)
        self.assertEqual(self.h.b.get_operation(inspected['operation_id']),self.parent_bridge.get_operation(inspected['operation_id']))

    def test_changed_current_hand_is_not_original_inspect(self):
        self.committed(card_page=True);self.stop_parent();self.new_owner(self.create())
        f=self.current('battle_cards');f['cards'][0]['color']='B'
        with self.assertRaisesRegex(ValueError,'current_hand_changed'):consume_native(self.r,f)
        self.assertIsNone(self.h.state()['pending_operation'])

    def test_new_owner_device_or_clock_changed_rejects_attach(self):
        self.committed();self.stop_parent();out=self.create();bridge=self.service._bridge(out['target_task_id'])
        s=self.session();s.connect()
        with patch.dict(s.binding,android_boot_id='other'):
            with self.assertRaisesRegex(ValueError,'device_changed'):OwnedRuntime(bridge,s,self.r.scope,mode='offline')
        with patch.object(s,'clock',return_value=dict(self.now(),boot_id='other')):
            with self.assertRaisesRegex(ValueError,'clock_changed'):OwnedRuntime(bridge,s,self.r.scope,mode='offline')

    def test_lost_reply_inspects_existing_child_without_reinitializing(self):
        self.committed();self.stop_parent();original=continuation.start
        def lost(*args):original(*args);raise TimeoutError('synthetic lost reply')
        with patch.object(continuation,'start',side_effect=lost) as call:
            with self.assertRaisesRegex(TimeoutError,'lost reply'):self.create()
            uncertain=self.create();self.assertEqual(uncertain['status'],'uncertain');self.assertEqual(call.call_count,1)
        result=self.service.inspect_battle_continuation('continue-battle')
        self.assertTrue(result['task_created']);self.assertEqual(result['target_task_id'],uncertain['target_task_id'])
        self.assertEqual(self.parent_bridge.store.stop_file.stat().st_mtime_ns,self.old_stop)

    def test_revalidated_boundary_can_stop_again_without_replaying_committed_input(self):
        self.committed(card_page=True);self.stop_parent();self.new_owner(self.create(),generation=2)
        current=self.current('battle_cards')
        for c in current['cards']:c['entity_id']='second-owner-'+str(c['slot'])
        continuation.activate(self.r,current)
        self.stop_parent()
        result=self.service.create_battle_continuation(self.parent_id,'continue-again','synthetic-next-window')
        self.new_owner(result,generation=4)
        current=self.current('battle_cards')
        for c in current['cards']:c['entity_id']='third-owner-'+str(c['slot'])
        op=consume_native(self.r,current)['result']
        self.assertEqual(op['action']['kind'],'back_from_cards')
        self.assertEqual(self.h.state()['cursor'],0)

    def test_committed_entry_before_first_inspect_preserves_attempt_and_starts_inspect(self):
        with patch.object(self,'setup_grants',side_effect=lambda:basic.BasicTests.setup_grants(self)):
            self.build()
        self.fake.size=(2560,1440)
        self.r.begin_entry(self.nav('support_list'),initial=True)
        a=self.r.observe_entry(self.nav('support_list','select_support'))['action'];self.r.dispatch_entry(a['action_id'])
        a=self.r.observe_entry(self.nav('team_confirmation','enter_quest'))['action'];self.r.dispatch_entry(a['action_id'])
        f=self.nav('battle_command');projection=deepcopy(f);projection['scene']='battle_attack_marker'
        projection['controls']=[dict(role='inspect_cards',binding={'purpose':'card_gate'},frame_id=f['frame_id'],
            enabled=True,evidence_id='synthetic-layout',rect=[10,20,30,40])]
        projection['field_evidence'].update(scene=f['frame_id'],controls=f['frame_id'])
        f['battle_rebind_projection']=projection;self.r.observe_entry(f)
        self.assertIsNone(self.r.event)  # Stop before the old owner rebind; the enter effect is already committed.
        self.assertIsNone(self.h.state()['native_v2_observation'])
        self.stop_parent();self.new_owner(self.create())
        op=consume_native(self.r,self.current())['result']
        self.assertEqual(op['action']['kind'],'inspect_cards')
        self.assertEqual(self.h.state()['quest_attempt_id'],self.before['quest_attempt_id'])
        self.assertEqual(self.h.state()['cursor'],0)

    def test_other_six_member_scope_is_explicitly_unsupported(self):
        from test_execution_t1_v2 import T1V2Tests
        case=T1V2Tests();case.setUp();self.addCleanup(case.doCleanups);case.build()
        case.h.b.store.stop();case.h.b.get_state()
        with self.assertRaisesRegex(ValueError,'three_member_basic_scope_only'):continuation.review(case.h.b)
