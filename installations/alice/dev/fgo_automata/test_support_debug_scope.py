"""Original EntryTrial/OwnedRuntime harness; all devices/fields are injected.

No real owner acquisition, user input grant, vision acceptance or model call.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import test_execution_entry_trial as entry_fixture
from support_debug_scope import SCHEMA, MAX_TTL_MS, snapshot, effective
from support_policy import freeze_support, match_support, validate_snapshot
from device_session import DeviceError


class TemporarySupportTests(unittest.TestCase):
    # Reuse actual original harness helpers, without inheriting/duplicating its tests.
    setUp=entry_fixture.EntryTrialTests.setUp
    tearDown=entry_fixture.EntryTrialTests.tearDown
    now=entry_fixture.EntryTrialTests.now
    session=entry_fixture.EntryTrialTests.session
    build=entry_fixture.EntryTrialTests.build
    bind=entry_fixture.EntryTrialTests.bind
    frame=entry_fixture.EntryTrialTests.frame
    nav=entry_fixture.EntryTrialTests.nav
    good=entry_fixture.EntryTrialTests.good
    authorization=entry_fixture.EntryTrialTests.authorization
    start_entry=entry_fixture.EntryTrialTests.start_entry

    def declaration(self,ttl=20000):
        now=self.s.clock()
        return dict(schema=SCHEMA, task_binding=deepcopy(self.r.task_binding),scope=deepcopy(self.r.scope),
            base_policy_sha256=freeze_support(self.plan)['sha256'],servant_id=205400,
            operator='SYNTHETIC-02-test',authorization_ref='SYNTHETIC-only-not-user-permission',
            clock={k:now[k] for k in ('host_id','boot_id','domain_id','unit')},expires_ms=now['now_ms']+ttl)

    def install(self):
        d=self.declaration();return d,self.r.declare_temporary_support(d)

    def arbitrary_row(self):
        row=self.good()
        row['values'].update(np_level=1,skill1=1,skill2=4,skill3=7,craft_essence_id=1,mlb=False,
            servant_level=1,ascension=1,relation='non_friend')
        return row

    def patch_state(self,**values):
        with self.h.b.store.transaction() as db:
            s=self.h.b.store.state(db);s.update(deepcopy(values));self.h.b.store.save(db,s)

    def test_only_servant_policy_with_every_other_field_any_and_plan_unmodified(self):
        self.build();before=deepcopy(self.plan);strict=freeze_support(self.plan);temp=snapshot(self.plan)
        validate_snapshot(temp);self.assertEqual(temp['conditions']['servant_id'],dict(mode='eq',value=205400))
        self.assertTrue(all(v==dict(mode='any',value=None) for k,v in temp['conditions'].items() if k!='servant_id'))
        self.assertEqual(self.plan,before);self.assertNotEqual(temp['sha256'],strict['sha256'])
        self.assertEqual(match_support(strict,self.arbitrary_row())['status'],'mismatch')
        self.assertEqual(match_support(temp,self.arbitrary_row())['status'],'match')

    def test_actual_entry_selects_np1_arbitrary_skills_ce_or_unknown_nonidentity(self):
        self.build();d,row=self.install();self.start_entry()
        candidate=self.arbitrary_row()
        f=self.nav('support_list','select_support',support_rows=[candidate])
        out=self.r.observe_entry(f);self.assertEqual(out['action']['kind'],'select_support')
        self.assertEqual(self.r.entry_session.state['contract']['support_snapshot'],row['snapshot'])
        self.assertEqual(freeze_support(self.h.state()['handoff']['plan'])['conditions']['np_level']['value'],5)
        # A fresh harness is not needed: policy match itself excludes ALL other fields.
        candidate['values']={'servant_id':205400};candidate['field_evidence_ids']={'servant_id':'SYNTHETIC-id'}
        self.assertEqual(match_support(effective(self.r),candidate)['status'],'match')
        self.assertFalse(any('tap' in c or 'swipe' in c for c in self.fake.calls))

    def test_actual_entry_unknown_identity_pauses_and_wrong_servant_not_selected(self):
        for sid,status in [(None,'support_evidence_unknown'),(505500,'refresh_support')]:
            with self.subTest(sid=sid):
                # Use an isolated original harness each time; never reset a task in place.
                case=TemporarySupportTests('test_only_servant_policy_with_every_other_field_any_and_plan_unmodified')
                case.setUp()
                try:
                    case.build();case.install();case.start_entry();row=case.arbitrary_row();row['values']['servant_id']=sid
                    out=case.r.observe_entry(case.nav('support_list','refresh_support',support_rows=[row]))
                    if sid is None:self.assertEqual(out['reason'],status)
                    else:self.assertEqual(out['action']['kind'],status)
                    self.assertFalse(any('tap' in c or 'swipe' in c for c in case.fake.calls))
                finally:case.doCleanups()

    def test_unknown_nonidentity_accepted_by_real_entry_and_missing_identity_proof_blocked(self):
        self.build();self.install();self.start_entry();row=self.good()
        row['values']={'servant_id':205400};row['field_evidence_ids']={'servant_id':'SYNTHETIC-identity'}
        out=self.r.observe_entry(self.nav('support_list','select_support',support_rows=[row]))
        self.assertEqual(out['action']['kind'],'select_support')
        for change in ({'field_evidence_ids':{}},{'id_namespaces':{}},{'selectable':None}):
            self.assertEqual(match_support(effective(self.r),dict(row,**change))['status'],'unknown')

    def test_install_is_not_input_grant_or_visual_acceptance_and_keeps_all_budgets(self):
        self.build();self.r.authorize_trial(self.authorization(initial='support_list'))
        before=self.h.state();d,row=self.install();after=self.h.state();after.pop('temporary_support_policy')
        self.assertEqual(after,before)
        self.assertFalse(row['input_granted']);self.assertFalse(row['visual_acceptance_changed']);self.assertFalse(row['saved_plan_changed'])
        self.assertEqual(row['installed_task_binding'],d['task_binding'])
        self.assertEqual(self.h.state()['supervised_trial'],before['supervised_trial'])
        self.assertFalse(any('tap' in c or 'swipe' in c for c in self.fake.calls))

    def test_declaration_alone_cannot_dispatch_even_when_entry_produces_ticket(self):
        self.build();self.install();self.assertIsNone(self.r.trial_status());self.start_entry()
        row=self.arbitrary_row();out=self.r.observe_entry(self.nav('support_list','select_support',support_rows=[row]))
        from execution_trial import check
        with self.assertRaisesRegex(ValueError,'supervised_trial_required'):check(self.r,'select_support')
        # Exercise the existing live-gate branch with an injected transport;
        # the native boundary itself must never be reached by this assertion.
        with patch.object(self.r.runner.transport,'live',True),patch.object(self.r.runner.transport,'touch_once',side_effect=AssertionError('must not dispatch')):
            result=self.r.dispatch_entry(out['action']['action_id'])
        # Original native validation can reject an offline fixture even BEFORE
        # reaching the absent grant; neither boundary is relaxed by this policy.
        self.assertIn('explicit_v2_fixture_required',result['reason'])
        self.assertFalse(any('tap' in c or 'swipe' in c for c in self.fake.calls))

    def test_same_task_full_entry_uses_same_snapshot_after_new_attempt_no_ttl_reset(self):
        self.build();d,row=self.install();self.r.authorize_trial(self.authorization(initial='support_list'));self.start_entry()
        candidate=self.arbitrary_row()
        out=self.r.observe_entry(self.nav('support_list','select_support',support_rows=[candidate]));self.r.dispatch_entry(out['action']['action_id'])
        out=self.r.observe_entry(self.nav('team_confirmation','enter_quest',selected_support=candidate));self.r.dispatch_entry(out['action']['action_id'])
        self.r.observe_entry(self.nav('battle_command',selected_support=candidate))
        self.assertNotEqual(self.r.task_binding['quest_attempt_id'],d['task_binding']['quest_attempt_id'])
        self.assertEqual(effective(self.r),row['snapshot']);self.assertEqual(self.h.state()['temporary_support_policy'],row)
        self.assertEqual(self.h.state()['cursor'],0)

    def test_exact_replay_does_not_renew_change_policy_or_reset_budget(self):
        self.build();d,row=self.install();before=self.h.state()
        self.assertEqual(self.r.declare_temporary_support(d),row);self.assertEqual(self.h.state(),before)
        self.assertEqual(effective(self.r),row['snapshot'])
        for changed in [dict(d,expires_ms=d['expires_ms']+1),dict(d,authorization_ref='new'),dict(d,operator='new')]:
            with self.assertRaisesRegex(ValueError,'immutable'):self.r.declare_temporary_support(changed)
        self.assertEqual(self.h.state(),before)

    def test_shape_wrong_task_scope_base_role_and_missing_authorization_rejected(self):
        self.build();d=self.declaration()
        changes=[dict(d,servant_id=205401),dict(d,servant_id=True),dict(d,authorization_ref=''),
            dict(d,scope={}),dict(d,task_binding={}),dict(d,base_policy_sha256='0'*64),dict(d,extra='not allowed')]
        before=self.h.state()
        for bad in changes:
            with self.subTest(bad=bad),self.assertRaises(ValueError):self.r.declare_temporary_support(bad)
        self.assertEqual(self.h.state(),before)

    def test_install_ttl_maximum_and_current_host_boot_domain_are_strict(self):
        self.build();d=self.declaration()
        for changed in [dict(d,expires_ms=True),dict(d,expires_ms=self.ms),dict(d,expires_ms=self.ms+MAX_TTL_MS+10000),
            dict(d,clock=dict(d['clock'],boot_id='different')),dict(d,clock=dict(d['clock'],unit='s'))]:
            with self.assertRaises(ValueError):self.r.declare_temporary_support(changed)
        self.assertNotIn('temporary_support_policy',self.h.state())

    def test_expiry_at_deadline_blocks_effective_install_and_entry_no_silent_fallback(self):
        self.build();d,row=self.install();self.start_entry();clock=self.s.clock();clock['now_ms']=d['expires_ms']
        with patch.object(self.s,'clock',return_value=clock):
            with self.assertRaisesRegex(ValueError,'expired'):effective(self.r)
            with self.assertRaisesRegex(ValueError,'bounded_clock'):self.r.declare_temporary_support(d)
            with self.assertRaisesRegex(ValueError,'expired'):self.r.observe_entry(self.nav('support_list','select_support'))
        self.assertEqual(self.h.state()['temporary_support_policy'],row)

    def test_pending_entry_ticket_cannot_dispatch_after_ttl_or_stop(self):
        self.build();d,row=self.install();self.start_entry()
        out=self.r.observe_entry(self.nav('support_list','select_support',support_rows=[self.arbitrary_row()]))
        clock=self.s.clock();clock['now_ms']=d['expires_ms']+1
        with patch.object(self.s,'clock',return_value=clock),self.assertRaisesRegex(ValueError,'expired'):
            self.r.dispatch_entry(out['action']['action_id'])
        self.r.stop()
        with self.assertRaises(DeviceError):effective(self.r)
        with self.assertRaises(DeviceError):self.r.declare_temporary_support(d)
        self.assertFalse(any('tap' in c or 'swipe' in c for c in self.fake.calls))

    def test_effective_rejects_boot_clock_rollback_task_or_scope_change(self):
        self.build();d,row=self.install();clock=self.s.clock()
        for changed in [dict(clock,host_id='changed'),dict(clock,boot_id='changed'),dict(clock,domain_id='changed'),dict(clock,now_ms=row['installed_ms']-1)]:
            with patch.object(self.s,'clock',return_value=changed),self.assertRaises((ValueError,DeviceError)):effective(self.r)
        with patch.object(self.r,'scope',{}),self.assertRaises(DeviceError):effective(self.r)
        for key in ('session_id','plan_sha256','quest_attempt_id'):
            binding=dict(self.r.task_binding,**{key:'changed'})
            with patch.object(self.r,'task_binding',binding),self.assertRaises(DeviceError):effective(self.r)

    def test_late_install_persisted_input_or_entry_footprint_cannot_reset_policy(self):
        self.build();d=self.declaration()
        for changes in [dict(native_v2_dispatches=1),dict(game_actions=1),dict(supervised_trial={'used':1}),dict(entry_session_path='past-entry'),dict(cursor=1),dict(used_actions=['old']),dict(pending_operation={'id':'pending'})]:
            before=self.h.state();self.patch_state(**changes)
            with self.assertRaisesRegex(ValueError,'precede'):self.r.declare_temporary_support(d)
            with self.h.b.store.transaction() as db:self.h.b.store.save(db,before)
        self.start_entry()
        with self.assertRaisesRegex(ValueError,'precede'):self.r.declare_temporary_support(d)

    def test_task_terminal_cannot_use_relaxed_policy_and_paused_reason_preserved(self):
        self.build();self.patch_state(phase='paused',reason='prior-readonly-failure');d,row=self.install()
        self.assertEqual(self.h.state()['reason'],'prior-readonly-failure');self.assertEqual(self.h.state()['phase'],'paused')
        for phase in ('succeeded','completed','failed','uncertain'):
            self.patch_state(phase=phase)
            with self.assertRaisesRegex(ValueError,'not_active'):effective(self.r)

    def test_record_corruption_or_returned_copy_mutation_cannot_change_policy(self):
        self.build();d,row=self.install();returned=effective(self.r)
        returned['conditions']['servant_id']['value']=1;self.assertEqual(effective(self.r),row['snapshot'])
        bad=deepcopy(row);bad['installed_ms']-=MAX_TTL_MS;self.patch_state(temporary_support_policy=bad)
        with self.assertRaisesRegex(ValueError,'policy_changed'):effective(self.r)

    def test_new_task_has_original_strict_default_and_two_plan_files_untouched(self):
        self.build();strict=freeze_support(self.plan);self.assertEqual(effective(self.r),strict)
        root=Path(__file__).parent
        for name,expected in [('alice-max-t1-test-1.0.json','d78d065d224f5e471be220a6a82ef05586fab8a840c9cf80461e35b2b4fc3b38'),
            ('alice-max-t1-independent-test-20261029.json','ca54cfe5fec1f8ee16a43a3e97162b4d26ebff031900471889e7d4070bd7873c')]:
            self.assertEqual(hashlib.sha256((root/'plans'/name).read_bytes()).hexdigest(),expected)
        before=deepcopy(self.h.state()['handoff']['plan']);self.install()
        self.assertEqual(self.h.state()['handoff']['plan'],before)
        t=before['turns'][0];self.assertEqual(len(t['regular_actions']),10)
        self.assertEqual([g['gate_order'] for g in t['groups']],['QAB','BAA'])
        self.assertTrue(all(c['require_critical'] for g in t['groups'] for c in g['attack_sequence']))
        self.assertEqual([(a['actor_ref'],a['skill']) for a in t['sl_actions']],[('member2',3),('member3',2)])
        self.assertEqual(before['execution_scope']['on_success'],'stop')
        from status_rules import required_checks
        for group in t['groups']:
            checks=required_checks(before,t['turn_id'],'after_player_attack',group['group_id'])
            self.assertTrue({'break:'+t['turn_id'],'attack_end:'+t['turn_id'],'extra_resolution:'+t['turn_id']}<=set(checks))
            self.assertTrue(all('critical:%s:%d'%(group['group_id'],i) in checks for i in range(3)))

    def test_unrecognized_policy_extensions_or_wrong_party_cannot_be_silently_relaxed(self):
        self.build();p=deepcopy(self.plan);p['support_conditions']['future_option']=dict(mode='eq',value='pending')
        with self.assertRaisesRegex(ValueError,'unknown_policy_extension'):snapshot(p)
        p=deepcopy(self.plan);support=next(m for m in p['party'] if m.get('is_support'))
        support['data_ref']['svt_id']=205401
        with self.assertRaisesRegex(ValueError,'conflicts_with_party'):snapshot(p)

    def test_same_support_context_stale_generation_or_unselectable_not_promoted(self):
        self.build();self.install();self.start_entry();row=self.arbitrary_row();row['selectable']=False
        self.assertEqual(match_support(effective(self.r),row)['status'],'mismatch')
        f=self.nav('support_list','select_support',support_rows=[self.arbitrary_row()])
        # navigation_frame derives plain context fields from the owner; mutate
        # the actual native binding rather than an intentionally ignored label.
        f['binding']['quest_attempt_id']='another-attempt'
        with self.assertRaises((DeviceError,ValueError)):self.r.observe_entry(f)
        self.assertFalse(any('tap' in c or 'swipe' in c for c in self.fake.calls))


def write_contract_example(directory):
    """04 reproducible ORIGINAL harness receipts, explicitly synthetic only."""
    case=TemporarySupportTests('test_only_servant_policy_with_every_other_field_any_and_plan_unmodified')
    case.setUp()
    try:
        case.build();before=deepcopy(case.h.state());declaration,row=case.install();case.start_entry()
        candidate=case.arbitrary_row()
        preview=case.r.observe_entry(case.nav('support_list','select_support',support_rows=[candidate]))
        directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
        values=dict(declaration=declaration,installed_policy=row,strict_policy=freeze_support(case.plan),
            effective_policy=effective(case.r),candidate=candidate,entry_preview=preview)
        for name,value in values.items():
            (directory/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        summary=dict(evidence_scope='synthetic_original_EntryTrial_harness',actual_device_actions=0,
            owner_created='injected_fake_only',visual_acceptance_changed=False,input_granted=False,
            original_plan_unchanged=before['handoff']['plan']==case.h.state()['handoff']['plan'],
            preview_action=preview['action']['kind'],strict_match=match_support(values['strict_policy'],candidate)['status'],
            temporary_match=match_support(values['effective_policy'],candidate)['status'],
            fake_input_calls=sum('tap' in c or 'swipe' in c for c in case.fake.calls))
        (directory/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        return summary
    finally:case.doCleanups()


if __name__=='__main__':unittest.main()
