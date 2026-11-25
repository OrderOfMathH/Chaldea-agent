"""Injected bytes and explicit synthetic truth; no device/model acceptance."""
from copy import deepcopy
import json
import hashlib
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch
import test_execution_t1_v2 as battle
from test_execution_owned_runtime import LifecycleFake
from test_execution_plan import scope_for
from execution_plan import PlanBridge
from execution_owned_runtime import OwnedRuntime
from types import SimpleNamespace
from device_session import DeviceError

EVIDENCE_DIRECTORY=None


class T1RecoveryTests(unittest.TestCase):
    setUp=battle.T1V2Tests.setUp
    now=battle.T1V2Tests.now
    session=battle.T1V2Tests.session
    bind=battle.T1V2Tests.bind
    frame=battle.T1V2Tests.frame
    request=battle.T1V2Tests.request
    dispatch=battle.T1V2Tests.dispatch
    effect=battle.T1V2Tests.effect
    gate=battle.T1V2Tests.gate
    regular=battle.T1V2Tests.regular

    def build(self,full=False):
        # Negative boundary fixtures omit regular skills explicitly at plan
        # creation, never mutate an initialized cursor. Full trace uses T1 as-is.
        self.fake=LifecycleFake();self.fake.size=(320,180);self.s=self.session();self.s.connect()
        self.plan=json.loads(battle.T1.read_text(encoding='utf-8'))
        if not full:
            self.plan['plan_id']='offline-short-recovery-fixture'
            self.plan['turns'][0]['regular_actions']=[]
        b=PlanBridge(self.root/'bridge',clock=lambda:0);b.initialize_plan(self.plan,scope_for(self.plan))
        def state():
            with b.store.connect() as db:return b.store.state(db)
        self.h=SimpleNamespace(b=b,state=state,plan=self.plan)
        self.r=OwnedRuntime(b,self.s,scope_for(self.plan),mode='offline')
        self.sequence=0;self.colors='QABAA';self.bind()

    def tearDown(self):
        if EVIDENCE_DIRECTORY and hasattr(self,'r'):
            alias=hashlib.sha256(self._testMethodName.encode()).hexdigest()[:6]
            d=Path(EVIDENCE_DIRECTORY)/alias;d.mkdir(parents=True)
            (d/'state.json').write_text(json.dumps(self.h.state(),ensure_ascii=False,indent=2),encoding='utf-8')
            # Flat byte-identical archive avoids Windows MAX_PATH on durable
            # close-intents. Preserve every original relative path in the map.
            mapping={};i=0
            for label,source in [('task',self.h.b.store.directory),('owner',self.s.directory)]:
                for p in sorted(source.rglob('*')):
                    if not p.is_file():continue
                    name=str(i).zfill(4)+p.suffix;i+=1
                    shutil.copyfile(p,d/name);mapping[label+'/'+str(p.relative_to(source))]=name
            (d/'archive-map.json').write_text(json.dumps(dict(test=self._testMethodName,files=mapping),indent=2),encoding='utf-8')

    def setup_recovery(self,stop='reconciled',limits=None,full=False,branch='either'):
        self.build(full);now=self.s.clock()
        self.authorization=dict(schema='automata-t1-lifecycle-trial-1',task_binding=deepcopy(self.r.task_binding),
            scope=deepcopy(self.r.scope),owner=deepcopy(self.s.lease.owner),device=deepcopy(self.s.binding),
            clock={k:now[k] for k in ('host_id','boot_id','domain_id','unit')},expires_ms=now['now_ms']+500000,
            operator='offline',authorization_ref='synthetic-not-permission',evidence_kind='offline_fixture',
            limits=limits or dict(close=10,launch=10),stop_at=stop,failure_branch=branch)
        self.r.authorize_t1_recovery(self.authorization)
        if full:self.regular()
        self.gate()

    def complete_fields(self,f,restore=False):
        s=self.h.state();row=s.get('t1_recovery');cp=row['checkpoint'] if restore else None
        if cp:
            for key in ('party_slots','hp','np','cooldowns','effects','enemy','quest_identity'):
                f[key]=deepcopy(cp[key])
            f['front']={k:v for k,v in f['party_slots'].items() if v<=3}
            f['enemy']['evidence_id']=f['frame_id']
            f['enemy']['binding_id']='synthetic-boss'  # source binds this new generation explicitly
        else:
            f.update(hp={m:10000 for m in f['party_slots']},np={m:100 for m in f['party_slots']},effects=[],
                quest_identity=self.plan['quest_reentry']['quest_identity'])
            f['enemy'].update(hp=100000,bars=2,slot='enemy1',identity_ref='synthetic-boss-identity',evidence_id=f['frame_id'])
        f['observed_used_skills']=deepcopy(s['used_actions']);f['recovery_complete']=True
        for key in ('hp','np','cooldowns','effects','enemy','party_slots','observed_used_skills','quest_identity'):
            f['field_evidence'][key]=f['frame_id']
        return f

    def attack(self):
        op=self.request();f=self.complete_fields(self.frame(op))
        now=self.s.clock()['now_ms']
        self.policy=dict(confidence=.95,stable_frames=2,stable_ms=10,max_gap_ms=1000,max_age_ms=1500,
            deadline_ms=120000,exit_timeout_ms=1000,close_not_after_ms=now+60000)
        self.r.arm_t1_recovery(op['operation_id'],f,self.policy)
        return self.dispatch(op)

    def negative(self,op,position=1,value=False,**changes):
        f=self.frame(op);row=self.h.state()['t1_recovery']
        selected=[x['binding']['entity_id'] for x in op['native_steps'] if x['role'].startswith('card_')]
        o=dict(row['context'],schema_version='critical-observation-1',source='manual_annotation',frame_id=f['frame_id'],
            captured_ms=f['clock']['captured_ms'],position=position,actor_id=op['action']['semantic'][position-1]['owner_ref'],
            card_entity_id=selected[position-1],phase='player_attack',value=value,confidence=1,
            binding_evidence_id='synthetic-card',evidence_id='synthetic-negative',damage_region_visible=True,
            proof_kind='validated_noncritical_damage',negative_validation_id='synthetic-validation',
            coverage=dict(complete=True,occluded=False,max_gap_ms=20))
        o.update(changes);f['critical_observation']=o;f['field_evidence']['critical_observation']=f['frame_id']
        return f

    def recover_frame(self):
        self.bind();f=self.complete_fields(self.frame(scene='battle_cards'),restore=True)
        f['operation_id']=self.h.state()['t1_recovery']['restore_id']
        return f

    def close_launch(self,op):
        result=self.r.feed_t1_recovery(self.negative(op),'critical')
        self.assertEqual(result['close_result']['status'],'process_absent_observed',result)
        self.assertEqual(self.h.state()['retry']['attempt_count'],1)
        launch=self.r.launch_t1_recovery();self.assertFalse(launch['battle_restored'])
        self.assertEqual(self.r.launch_t1_recovery(),launch)
        self.assertEqual(self.s.binding['app_pids'],['99'])
        self.assertEqual(self.s.binding['logical_display_id'],3)
        self.assertTrue(self.h.state()['owned_runtime']['recovery_required'])

    def test_full_cycle_once_next_group_then_alice_sl_no_regular_replay(self):
        self.setup_recovery(full=True);op=self.attack();self.close_launch(op)
        f=self.recover_frame();rid=f['operation_id'];before=deepcopy(self.h.state()['used_actions'])
        receipt=self.r.commit_t1_recovery(rid,f);self.assertEqual(receipt['status'],'restore_effect_committed')
        self.assertEqual(self.r.commit_t1_recovery(rid,f),receipt)
        self.assertEqual(self.h.state()['retry']['restart_count'],1)
        self.assertEqual(self.h.state()['used_actions'],before);self.assertEqual(self.h.state()['cursor'],10)
        self.gate();op=self.attack();self.assertEqual(op['action']['group_id'],self.plan['turns'][0]['groups'][1]['group_id'])
        value=self.r.feed_t1_recovery(self.negative(op,2),'critical');self.assertEqual(value['close_result']['status'],'process_absent_observed')
        self.r.launch_t1_recovery();f=self.recover_frame();self.r.commit_t1_recovery(f['operation_id'],f)
        self.gate();skill=self.request();self.assertEqual(skill['action']['source_action_id'],self.plan['turns'][0]['sl_actions'][0]['action_id'])
        skill=self.dispatch(skill);post=self.effect(skill);self.r.check_effect(skill['operation_id'],post)
        self.assertEqual(self.r.check_effect(skill['operation_id'],post)['cursor'],10)
        self.assertEqual(self.h.state()['retry']['sl_count'],1)
        self.gate();a=self.request();self.assertEqual(a['action']['group_id'],self.plan['turns'][0]['groups'][0]['group_id'])
        self.assertEqual(self.h.state()['used_actions'],before+[skill['action']['source_action_id']])

    def test_unknown_wrong_card_and_expiry_do_not_close(self):
        self.setup_recovery();op=self.attack()
        value=self.r.feed_t1_recovery(self.negative(op,value=None),'critical');self.assertIsNone(value['close_request'])
        with self.assertRaisesRegex(ValueError,'card_entity'):self.r.feed_t1_recovery(self.negative(op,card_entity_id='wrong'),'critical')
        old=self.negative(op);self.ms+=2000
        with self.assertRaisesRegex(DeviceError,'expired'):self.r.feed_t1_recovery(old,'critical')
        self.assertFalse(any('control' in x for x in self.fake.calls));self.assertEqual(self.h.state()['retry']['attempt_count'],0)

    def test_break_requires_complete_extra_stable_unique_boss(self):
        self.setup_recovery();op=self.attack()
        def frame(extra):
            f=self.frame(op);row=self.h.state()['t1_recovery'];fact=lambda v:dict(value=v,confidence=1,evidence_id='synthetic')
            o=dict(row['context'],schema_version='battle-frame-1',source='manual_annotation',frame_id=f['frame_id'],captured_ms=f['clock']['captured_ms'],
                phase='post_player_attack',enemy_binding_id='synthetic-boss',coverage=dict(complete=True,occluded=False),
                critical=[fact(True)]*3,completion=dict(chain_resolved=fact(True),extra_resolved=fact(extra)),enemies=dict(enemy1=fact(2)))
            f['completion_observation']=o;f['field_evidence']['completion_observation']=f['frame_id'];return f
        for _ in range(2):self.assertNotIn('close_result',self.r.feed_t1_recovery(frame(False),'break'))
        self.assertNotIn('close_result',self.r.feed_t1_recovery(frame(True),'break'))
        result=self.r.feed_t1_recovery(frame(True),'break');self.assertEqual(result['close_result']['status'],'process_absent_observed')

    def test_recovery_changed_hp_is_not_rollback_and_keeps_guard(self):
        self.setup_recovery();op=self.attack();self.close_launch(op);f=self.recover_frame();f['hp']['member2']-=1
        value=self.r.commit_t1_recovery(f['operation_id'],f)
        self.assertEqual(value['status'],'blocked');self.assertTrue(self.h.state()['owned_runtime']['recovery_required'])
        self.assertEqual(self.h.state()['retry']['restart_count'],0)
        with self.assertRaises(ValueError):self.request()

    def test_next_turn_and_wrong_page_stop_without_restore_commit(self):
        self.setup_recovery();op=self.attack();self.close_launch(op)
        f=self.recover_frame();f['scene']='title'
        with self.assertRaisesRegex(ValueError,'wrong_page'):self.r.commit_t1_recovery(f['operation_id'],f)
        f=self.recover_frame();f['battle_context']['turn']=2
        out=self.r.commit_t1_recovery(f['operation_id'],f)
        self.assertEqual(out['review']['classification'],'next_turn_observed');self.assertEqual(self.h.state()['retry']['restart_count'],0)

    def test_timeout_and_bad_process_query_never_absence_or_repeat(self):
        self.setup_recovery();op=self.attack();f=self.negative(op)
        self.fake.on_app=lambda:setattr(self.fake,'bad_ps',True)
        result=self.r.feed_t1_recovery(f,'critical')
        self.assertEqual(result['close_result']['status'],'failed');self.assertIsNone(self.h.state()['t1_recovery']['close'])
        with self.assertRaises((DeviceError,ValueError)):self.r.launch_t1_recovery()
        self.assertEqual(self.h.state()['t1_lifecycle_trial']['used']['close'],1)

    def test_absence_stop_and_stop_priority_no_launch(self):
        self.setup_recovery(stop='absence');op=self.attack();f=self.negative(op)
        self.r.feed_t1_recovery(f,'critical')
        self.assertEqual(self.r.feed_t1_recovery(f,'critical')['status'],'already_recorded')
        self.assertEqual(self.h.state()['retry']['attempt_count'],1)
        with self.assertRaisesRegex(ValueError,'stops_at_absence'):self.r.launch_t1_recovery()
        self.r.stop()
        with self.assertRaises(DeviceError):self.r.launch_t1_recovery()
        self.assertEqual(sum('control' in x for x in self.fake.calls),1)

    def test_continue_leaf_once_then_actual_battle_effect(self):
        self.setup_recovery();op=self.attack();self.close_launch(op);f=self.recover_frame();f['scene']='continue_battle'
        f['controls']=[dict(role='recovery_continue',binding=dict(quest_identity=f['quest_identity'],operation_id=f['operation_id']),
            frame_id=f['frame_id'],enabled=True,evidence_id='synthetic-continue',rect=[10,20,30,40])]
        a=self.r.navigate_t1_recovery('continue-1',f);self.assertEqual(a['status'],'returned')
        self.assertEqual(self.r.navigate_t1_recovery('continue-1',f),a)
        post=self.recover_frame();self.assertEqual(self.r.commit_t1_recovery(post['operation_id'],post)['status'],'restore_effect_committed')

    def test_window_probe_has_no_failed_attack_or_group_charge(self):
        self.setup_recovery(branch='probe');op=self.request();f=self.complete_fields(self.frame(op));now=self.s.clock()['now_ms']
        policy=dict(confidence=.95,stable_frames=2,stable_ms=10,max_gap_ms=1000,max_age_ms=1500,
            deadline_ms=120000,exit_timeout_ms=1000,close_not_after_ms=now+60000)
        self.r.arm_t1_recovery(op['operation_id'],f,policy)
        result=self.r.probe_t1_recovery(f);self.assertEqual(result['status'],'app_closed_observed')
        self.assertEqual(self.h.state()['retry']['attempt_count'],0)
        self.assertEqual(self.h.b.get_operation(op['operation_id'])['status'],'cancelled_before_dispatch')
        self.r.launch_t1_recovery();f=self.recover_frame();self.r.commit_t1_recovery(f['operation_id'],f)
        self.assertEqual(self.h.state()['retry']['group_index'],0);self.assertEqual(self.h.state()['retry']['restart_count'],1)

    def test_late_close_deadline_persists_failure_but_never_dispatches(self):
        self.setup_recovery();op=self.attack();f=self.negative(op)
        # A slow local stage AFTER reliable evidence, not timestamp rewriting.
        from execution_t1_recovery import acknowledge_failure
        original=acknowledge_failure
        def delayed(*args):
            original(*args);self.ms+=61000
        with patch('execution_t1_recovery.acknowledge_failure',side_effect=delayed):
            value=self.r.feed_t1_recovery(f,'critical')
        self.assertEqual(value['close_result']['status'],'rejected')
        self.assertEqual(self.h.state()['phase'],'paused')
        self.assertFalse(any('control' in x for x in self.fake.calls))

    def test_close_timeout_unknown_no_reissue_and_immutable_budget(self):
        self.setup_recovery();op=self.attack();f=self.negative(op)
        import subprocess
        def timeout():raise subprocess.TimeoutExpired('injected-close',1)
        self.fake.on_app=timeout
        result=self.r.feed_t1_recovery(f,'critical');self.assertEqual(result['close_result']['status'],'failed')
        self.assertEqual(self.h.state()['phase'],'uncertain')
        with self.assertRaises((DeviceError,ValueError)):self.r.launch_t1_recovery()
        self.assertEqual(sum('control' in x for x in self.fake.calls),1)

    def test_stop_at_dispatch_and_android_boot_change_never_restore(self):
        self.setup_recovery();op=self.attack();f=self.negative(op)
        self.fake.on_app=self.r.stop
        result=self.r.feed_t1_recovery(f,'critical');self.assertEqual(result['close_result']['status'],'failed')
        self.assertEqual(self.h.state()['phase'],'stopped')
        self.assertIsNone(self.h.state()['t1_recovery']['close'])

    def test_android_boot_change_after_command_not_absence(self):
        self.setup_recovery();op=self.attack();f=self.negative(op)
        def changed():self.fake.boot=self.fake.manager_boot='e'*8+'-'+'e'*4+'-'+'e'*4+'-'+'e'*4+'-'+'e'*12
        self.fake.on_app=changed
        result=self.r.feed_t1_recovery(f,'critical');self.assertEqual(result['close_result']['status'],'failed')
        self.assertIsNone(self.h.state()['t1_recovery']['close'])

    def test_saved_enemy_and_used_skill_changes_stay_unreconciled(self):
        self.setup_recovery();op=self.attack();self.close_launch(op);f=self.recover_frame()
        f['observed_used_skills']=['invented-skill']
        with self.assertRaisesRegex(ValueError,'used_skills'):self.r.commit_t1_recovery(f['operation_id'],f)
        f=self.recover_frame();f['enemy']['hp']-=100
        out=self.r.commit_t1_recovery(f['operation_id'],f)
        self.assertFalse(out['review']['verified']);self.assertFalse(out['review']['server_save_point_known'])

    def test_exhaustion_uses_original_reentry_without_lifecycle(self):
        self.setup_recovery()
        # Two groups for each of the original three skill states; actual effect
        # commits drive all transitions, with no direct edits to RetryCursor.
        for iteration in range(6):
            op=self.attack();value=self.r.feed_t1_recovery(self.negative(op),'critical')
            if iteration==5:
                self.assertEqual(value['close_result']['status'],'exhausted_reentry_required');break
            self.r.launch_t1_recovery();f=self.recover_frame();self.r.commit_t1_recovery(f['operation_id'],f)
            self.gate()
            if self.h.state()['retry']['phase']=='skill':
                skill=self.dispatch(self.request());self.r.check_effect(skill['operation_id'],self.effect(skill));self.gate()
        self.assertEqual(self.h.state()['phase'],'reentry_required');self.assertEqual(self.h.state()['reason'],'local_reentry_required_exhausted')
        self.assertEqual(self.h.state()['retry']['sl_count'],2);self.assertEqual(self.h.state()['retry']['attempt_count'],6)
        self.assertEqual(self.h.state()['retry']['restart_count'],5)
        self.assertEqual(sum('control' in x for x in self.fake.calls),10)

    def test_arm_visible_five_cards_after_open_before_any_card_input(self):
        self.setup_recovery(branch='probe');op=self.request()
        op=self.r.native_step(self.frame(op));self.assertEqual(op['native_steps'][0]['role'],'attack_open')
        f=self.complete_fields(self.frame(op));self.assertEqual(f['scene'],'battle_cards')
        policy=dict(confidence=.95,stable_frames=2,stable_ms=10,max_gap_ms=1000,max_age_ms=1500,
            deadline_ms=120000,exit_timeout_ms=1000,close_not_after_ms=self.s.clock()['now_ms']+60000)
        self.r.arm_t1_recovery(op['operation_id'],f,policy)
        self.r.probe_t1_recovery(f)
        self.assertEqual(self.h.b.get_operation(op['operation_id'])['status'],'cancelled_before_card_input')
        self.assertEqual(self.h.state()['retry']['attempt_count'],0)

    def test_lingering_child_process_polled_without_second_close(self):
        self.setup_recovery();op=self.attack();f=self.negative(op)
        original=self.s.runner;polls=[]
        def delayed(args,timeout=5):
            if 'ps' in args and not self.fake.pids:
                polls.append(1)
                if len(polls)==1:
                    from device_session import PACKAGE
                    return ('PID NAME\n777 '+PACKAGE+':worker').encode()
            return original(args,timeout)
        self.s.runner=delayed
        value=self.r.feed_t1_recovery(f,'critical')
        self.assertEqual(value['close_result']['status'],'process_absent_observed')
        self.assertGreaterEqual(len(polls),2)
        self.assertEqual(sum('control' in x for x in self.fake.calls),1)

    def test_close_log_delay_rechecks_freshness_at_command_boundary(self):
        self.setup_recovery();op=self.attack();f=self.negative(op);original=self.s._log
        def delayed(event,**values):
            result=original(event,**values)
            if event=='lifecycle_dispatch':self.ms+=2000
            return result
        with patch.object(self.s,'_log',side_effect=delayed):
            value=self.r.feed_t1_recovery(f,'critical')
        self.assertEqual(value['close_result']['status'],'failed')
        self.assertFalse(any('control' in x for x in self.fake.calls))
        self.assertEqual(self.h.state()['phase'],'uncertain')


if __name__=='__main__':unittest.main()
