"""Public original APIs on isolated injected owners. Never a native producer."""
from copy import deepcopy
import json
import hashlib
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from test_execution_t1_v2 import T1V2Tests as Fixture
from test_device_session import DeviceTests
from test_execution_entry_trial import EntryTrialTests
from execution_owned_runtime import OwnedRuntime
from execution_pages import digest
from device_session import DeviceError
import owned_task_loop as host

OUTPUT=None


class CardSkillTests(unittest.TestCase):
    build=Fixture.build
    bind=Fixture.bind
    session=DeviceTests.session
    good=EntryTrialTests.good
    nav=EntryTrialTests.nav

    def setUp(self):
        assert OUTPUT is not None, 'use sealed offline runner'
        # Leave room for original frame/timing file names on Windows.
        self.root=OUTPUT/'fixtures'/('case-'+hashlib.sha256(self._testMethodName.encode()).hexdigest()[:12])
        self.root.mkdir(parents=True)
        (self.root/'nx_main').mkdir()
        for name in ('adb.exe','MuMuManager.exe'):(self.root/'nx_main'/name).touch()
        self.config=dict(install=str(self.root),instance=2)
        self.conflicts=[];self.counter=0;self.ms=1000;self.timeline=[];self.latency=1300
        self.build()

    def now(self):
        # Explicit simulated work only. Profiling clock reads do not advance it.
        return dict(host_id='a'*64,boot_id='b'*64,domain_id='c'*64,unit='ms',
            now_ms=self.ms,unix_ms=1793000000000+self.ms,error=None)

    def frame(self,op=None,scene='battle_attack_marker',changes=None):
        self.ms+=200
        f=Fixture.frame(self,op,scene,changes)
        f.setdefault('selected_entities',[])
        if f['scene']!='battle_cards':
            for k in ('cards','card_evidence_frame','np','np_evidence_frame'):f.pop(k,None)
        self.ms+=self.latency
        self.timeline.append(dict(frame=f['frame_id'],scene=f['scene'],operation=f.get('operation_id'),
            captured_ms=f['clock']['captured_ms'],consumed_ms=self.ms,
            current_age_ms=self.ms-f['clock']['captured_ms']))
        return f

    def count(self):return sum('tap' in c for c in self.fake.calls)

    def consume(self,frame):return host.consume_native(self.r,frame)['result']

    def dispatch(self,op):
        while op['status']!='returned':op=self.consume(self.frame(op))
        return op

    def effect(self,op):
        return Fixture.effect(self,op)

    def inspect(self,colors='QABAA',change=None):
        self.colors=colors
        op=self.consume(self.frame());self.assertEqual(op['action']['kind'],'inspect_cards')
        op=self.dispatch(op);f=self.effect(op)
        if change:change(f)
        result=self.consume(f)
        return op,f,result

    def back(self):
        op=self.consume(self.frame(scene='battle_cards'))
        self.assertEqual(op['action']['kind'],'back_from_cards')
        op=self.dispatch(op);self.consume(self.effect(op));return op

    def first(self):
        self.inspect();self.back();return self.consume(self.frame())

    def tearDown(self):
        s=self.h.state()
        trace=dict(test_name=self._testMethodName,synthetic_only=True,production_accepted=False,game_inputs=0,
            input_double_calls=self.count(),timeline=self.timeline,state=s,
            operations=self.h.b.store.directory.as_posix())
        (self.root/'trace.json').write_text(json.dumps(trace,ensure_ascii=False,indent=2),encoding='utf8')
        text=json.dumps(s)
        assert 'codex_bridge/runs/tasks' not in text.replace('\\','/')

    def test_positive_first_skill_once_no_hidden_hand_np(self):
        op=self.first()
        self.assertEqual(op['action']['source_action_id'],self.plan['turns'][0]['regular_actions'][0]['action_id'])
        self.assertEqual(op['action']['semantic']['target_ref'],'member2')
        self.assertEqual(op['action']['semantic']['skill'],3)
        op=self.dispatch(op);self.assertEqual(op['native_route'],['skill','target'])
        after=self.effect(op);receipt=self.consume(after)
        self.assertEqual(self.r.check_effect(op['operation_id'],after),receipt)
        self.assertEqual(self.h.state()['cursor'],1);self.assertEqual(self.count(),4)
        self.assertGreater(self.ms-self.timeline[0]['captured_ms'],10000)
        self.assertIsNone(self.h.state()['native_v2_snapshot'])
        next_op=self.consume(self.frame());self.assertNotEqual(next_op['action_id'],op['action_id'])
        self.assertEqual(self.count(),4)

    def test_qab_priority_and_baa_backup_policy(self):
        _,f,_=self.inspect('QABAA')
        match=self.h.b._match(dict(self.h.state(),observation=f),current_view=True)
        self.assertEqual([g['status'] for g in match['groups']],['available','available'])
        self.assertEqual(match['groups'][0]['group_id'],self.plan['turns'][0]['groups'][0]['group_id'])
        self.back();op=self.consume(self.frame());self.assertEqual(op['action']['kind'],'skill')

    def test_baa_only_still_first_skill(self):
        self.inspect('BAABB');self.back();op=self.consume(self.frame())
        self.assertEqual(op['action']['kind'],'skill');self.assertEqual(self.count(),2)

    def test_missing_routes_original_reentry_without_skill(self):
        _,_,result=self.inspect('QQQQQ')
        self.assertEqual(result['phase'],'reentry_required');self.assertEqual(self.count(),1)
        self.assertEqual(self.h.state()['cursor'],0);self.assertEqual(self.h.state()['used_actions'],[])

    def test_unknown_inspect_pauses(self):
        _,_,result=self.inspect(change=lambda f:f['cards'][0].update(selectable=None))
        self.assertEqual(result['phase'],'paused');self.assertEqual(self.count(),1)

    def test_two_a_same_entity_rejected(self):
        with self.assertRaisesRegex(ValueError,'physical_card_entities_not_unique'):
            self.inspect('BAABB',lambda f:f['cards'][2].update(entity_id=f['cards'][1]['entity_id']))
        self.assertEqual(self.h.state()['cursor'],0);self.assertEqual(self.count(),1)

    def test_public_back_requires_original_inspect(self):
        f=self.frame(scene='battle_cards')
        with self.assertRaisesRegex(ValueError,'committed_inspection'):
            self.r.request_native('manual-page',f,purpose='back_from_cards')
        self.assertEqual(self.count(),0)

    def test_skill_cannot_skip_back_effect(self):
        self.inspect()
        with self.assertRaisesRegex(ValueError,'initial_back_effect_required'):
            self.r.request_native('skip-back',self.frame())
        self.assertEqual(self.count(),1)

    def test_back_wrong_event(self):
        self.inspect();event=deepcopy(self.r.event);event['event_id']='other'
        self.r.bind_event(event)
        with self.assertRaisesRegex(ValueError,'inspection_event_changed'):
            self.r.request_native('changed-back',self.frame(scene='battle_cards'),'back_from_cards')
        self.assertEqual(self.count(),1)

    def test_target_wrong_and_effect_unknown_never_advance(self):
        op=self.first();op=self.consume(self.frame(op))
        bad=self.frame(op);bad['controls'][0]['binding']['member']='member3'
        with self.assertRaises(ValueError):self.consume(bad)
        self.assertEqual(self.count(),3)
        op=self.dispatch(op);f=self.effect(op);f.pop('target_effects')
        with self.assertRaisesRegex(ValueError,'target_effect'):self.consume(f)
        self.assertEqual(self.h.state()['cursor'],0);self.assertEqual(self.count(),4)

    def test_intent_response_loss_same_request_once(self):
        self.inspect();self.back();f=self.frame()
        op=self.r.request_native('lost-intent',f)
        self.assertEqual(self.r.request_native('lost-intent',f),op)
        self.assertEqual(self.count(),2)

    def test_input_timeout_no_replay(self):
        op=self.first()
        def timeout():raise TimeoutError('synthetic input return lost')
        self.fake.on_tap=timeout
        op=self.consume(self.frame(op));self.assertEqual(op['status'],'uncertain')
        n=self.count()
        with self.assertRaises(DeviceError):self.frame(op)
        self.assertEqual(self.count(),n);self.assertTrue(self.h.state()['owned_runtime']['reconciliation_required'])

    def test_wrong_operation(self):
        op=self.first();f=self.frame(op);f['operation_id']='foreign'
        with self.assertRaisesRegex(ValueError,'operation_mismatch'):self.consume(f)
        self.assertEqual(self.count(),2)

    def test_wrong_attempt(self):
        op=self.first();f=self.frame(op);f['binding']['quest_attempt_id']='foreign'
        with self.assertRaisesRegex(ValueError,'state_binding_mismatch'):self.consume(f)
        self.assertEqual(self.count(),2)

    def test_wrong_generation(self):
        op=self.first();f=self.frame(op);f['binding']['card_generation']+=1
        with self.assertRaisesRegex(ValueError,'state_binding_mismatch'):self.consume(f)
        self.assertEqual(self.count(),2)

    def test_wrong_owner(self):
        op=self.first();f=self.frame(op);self.s.lease.owner['owner_id']='foreign'
        with self.assertRaises(DeviceError):self.consume(f)
        self.assertEqual(self.count(),2)

    def test_current_event_changed_after_back(self):
        op=self.first();event=deepcopy(self.r.event);event['event_id']='foreign'
        self.r.bind_event(event)
        with self.assertRaisesRegex(ValueError,'operation_event_changed'):self.consume(self.frame(op))
        self.assertEqual(self.count(),2)

    def test_current_frame_stale(self):
        op=self.first();f=self.frame(op);self.ms+=201
        with self.assertRaisesRegex(DeviceError,'expired'):self.consume(f)
        self.assertEqual(self.count(),2)

    def test_stop_retains_pending_and_never_inputs(self):
        op=self.first();f=self.frame(op);self.r.stop()
        with self.assertRaises(DeviceError):self.consume(f)
        self.assertEqual(self.count(),2);self.assertTrue(self.h.b.store.stop_file.exists())
        self.assertEqual(self.h.state()['pending_operation'],op['operation_id'])

    def test_disconnect_restart_requires_reconciliation(self):
        self.first();self.s.disconnect()
        self.s=self.session();self.s.connect()
        with self.assertRaisesRegex(DeviceError,'reattach_requires_reconciliation'):
            OwnedRuntime(self.h.b,self.s,self.r.scope,mode='offline')
        self.assertEqual(self.count(),2)

    def test_production_missing_registry_no_candidate_fallback(self):
        f=self.frame();self.r.mode='production'
        public=self.r.call('project_current_battle_frame',frame=f['owned_frame'])
        self.assertEqual(public['status'],'returned');result=public['result']
        self.assertEqual(result['status'],'blocked');self.assertIsNone(result['native_frame'])
        self.assertEqual(result['reason'],'native_collector_directory_unbound')
        self.assertEqual(self.count(),0)

    def test_public_projection_has_no_fields_override_or_offline_fallback(self):
        raw=self.frame()['owned_frame']
        result=self.r.call('project_current_battle_frame',frame=raw)
        self.assertEqual(result['error'],'production_battle_projection_only')
        result=self.r.call('project_current_battle_frame',frame=raw,accepted=True)
        self.assertEqual(result['status'],'blocked');self.assertEqual(self.count(),0)

    def test_fixed_reader03_pin_and_no_current_selectability(self):
        fn,reader,pins,_=host.load_initial_inspect_reader()
        self.assertEqual(fn.__module__,'inspect_card_skill03_v2')
        self.assertEqual(pins['inspect_card_skill03_v2'],'ecdc3f92548d737b8eddaf490138490a99b8c27fbd979fbb5c5a035ed6b4aa8c')

    def test_original_entry_commit_rebind_requires_source(self):
        old=self.h.state();self.r.begin_entry(self.nav('support_list'),initial=True)
        action=self.r.observe_entry(self.nav('support_list','select_support'))['action']
        self.r.dispatch_entry(action['action_id'])
        action=self.r.observe_entry(self.nav('team_confirmation','enter_quest'))['action']
        self.r.dispatch_entry(action['action_id'])
        entry=self.r.entry_session;self.r.observe_entry(self.nav('battle_command'))
        after=self.h.state()
        self.assertNotEqual(old['quest_attempt_id'],after['quest_attempt_id'])
        self.assertGreater(after['party_generation'],old['party_generation'])
        self.assertGreater(after['card_generation'],old['card_generation'])
        self.assertIsNone(self.r.event);self.assertFalse(self.r.frames)
        self.assertEqual(host.capture_context_reason(self.r),'battle_rebind_trusted_fields_missing')
        # An explicit declaration cannot replace the missing admitted handoff.
        self.bind();self.assertEqual(host.capture_context_reason(self.r),'battle_rebind_event_already_bound')
        self.assertEqual(self.h.state()['cursor'],0);self.assertEqual(self.count(),2)
        self.assertEqual((entry.state['entry_count'],entry.state['retreat_count']),(1,0))

    def test_production_synthetic_fields_not_accepted(self):
        raw=self.frame()['owned_frame'];self.r.mode='production'
        with self.assertRaisesRegex(DeviceError,'production_visual_fields_not_accepted'):
            self.r.native_frame(raw,None,{'accepted':True})
        self.assertEqual(self.count(),0)

    def test_first_skill_unready_blocks_without_new_card_or_np_gate(self):
        self.inspect();self.back();f=self.frame()
        aid=self.plan['turns'][0]['regular_actions'][0]['action_id']
        f['skill_available'][aid]=None
        with self.assertRaisesRegex(ValueError,'skill'):self.consume(f)
        self.assertEqual(self.count(),2);self.assertEqual(self.h.state()['cursor'],0)

    def test_card_page_previous_frame_never_reused_as_current(self):
        _,old,_=self.inspect();self.back()
        with self.assertRaisesRegex(DeviceError,'current_owner_publication|invalidated'):
            self.r.record_card_snapshot(old)
        self.assertEqual(self.count(),2)

