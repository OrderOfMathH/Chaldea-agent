"""02 delivered sixteen boundary cases against the actual integrated 01 module.
Source: evidence/t1_skill_gate02_20261031/test_skill_gate_proposal.py.
Only import/output bootstrap changed; all assertions retained. Synthetic only.
"""
from copy import deepcopy
from pathlib import Path
import sys, unittest, json

APP=Path(__file__).resolve().parent
HERE=APP/'evidence/entry_continuation01_20261031/skill-gate-integration'
variant='integrated01'
sys.path.insert(0,str(APP))
import execution_native_v2 as v2
from test_execution_t1_v2 import T1V2Tests as Fixture
from test_execution_t1_recovery import T1RecoveryTests as RecoveryFixture
from execution_native import cards_and_np
from execution_t1_recovery import checkpoint
from execution_local import recovery_review


class SkillGateProposalTests(unittest.TestCase):
    setUp=Fixture.setUp
    now=Fixture.now
    session=Fixture.session
    build=Fixture.build
    bind=Fixture.bind
    request=Fixture.request
    dispatch=Fixture.dispatch
    effect=Fixture.effect
    gate=Fixture.gate

    def frame(self,*args,**kwargs):
        f=Fixture.frame(self,*args,**kwargs)
        if getattr(self,'no_np',False):
            f.pop('np',None);f.pop('np_evidence_frame',None);f['field_evidence'].pop('np',None)
        if getattr(self,'hidden_cards',False) and f['scene']!='battle_cards':
            f.pop('cards',None);f.pop('card_evidence_frame',None);f['field_evidence'].pop('cards',None)
        return f

    def commit(self,op):
        op=self.dispatch(op)
        self.r.check_effect(op['operation_id'],self.effect(op))
        if op['action']['kind']=='swap':self.bind()
        return op

    def first(self):
        self.gate();return self.commit(self.request())

    def test_initial_five_card_gate_not_bypassed(self):
        self.build()
        with self.assertRaisesRegex(ValueError,'v2_post_skill_card_recheck_required'):self.request()
        self.assertIsNone(self.h.state()['pending_operation'])

    def test_missing_initial_cards_still_requests_reentry(self):
        self.build();self.colors='AAAAA';self.gate();r=self.request()
        self.assertEqual(r['status'],'reentry_required')
        self.assertEqual(self.h.state()['cursor'],0)

    def test_normal_only_initial_gate_without_np(self):
        self.build();self.no_np=True;self.first()
        self.assertEqual(self.h.state()['cursor'],1)

    def test_second_skill_without_hidden_hand_or_np(self):
        self.build();self.first();self.hidden_cards=True;self.no_np=True
        self.commit(self.request());self.assertEqual(self.h.state()['cursor'],2)

    def test_existing_native_step_route_does_not_use_planning_view(self):
        self.build();self.gate();op=self.request()
        self.hidden_cards=True;self.no_np=True
        self.commit(op);self.assertEqual(self.h.state()['cursor'],1)

    def test_all_ten_actions_one_initial_gate_and_no_np(self):
        self.build();self.no_np=True;self.gate();self.hidden_cards=True
        actual=[]
        for i in range(10):
            op=self.commit(self.request());actual.append(op['action']['source_action_id'])
            self.assertEqual(self.h.state()['cursor'],i+1)
        self.assertEqual(actual,[a['action_id'] for a in self.plan['turns'][0]['regular_actions']])
        # A passed initial policy gate is not an attack card snapshot.
        with self.assertRaisesRegex(ValueError,'v2_post_skill_card_recheck_required'):self.request()

    def test_skill_availability_and_target_still_block(self):
        self.build();self.first()
        for field in ('skill_available','target_semantics'):
            f=self.frame();f[field]={}
            with self.assertRaises(ValueError):self.r.request_native('bad-'+field,f)
        self.assertIsNone(self.h.state()['pending_operation'])

    def test_gate_not_reused_across_attempt_or_turn(self):
        self.build();self.first()
        original=deepcopy(self.h.state().get('native_v2_initial_card_gate'))
        self.assertIsNotNone(original)
        for key,value in [('quest_attempt_id','other-attempt'),('turn',2)]:
            with self.h.b.store.transaction() as db:
                s=self.h.b.store.state(db)
                gate=deepcopy(original)
                gate['context'][key]=value
                s['native_v2_initial_card_gate']=gate
                self.h.b.store.save(db,s)
            with self.assertRaisesRegex(ValueError,'v2_post_skill_card_recheck_required'):
                self.request()

    def test_card_page_rejects_duplicates_and_stale_evidence(self):
        self.build();f=self.frame(scene='battle_cards');s=self.h.state()
        bad=deepcopy(f);bad['cards'][1]['entity_id']=bad['cards'][0]['entity_id']
        with self.assertRaises(ValueError):v2.snapshot(s,bad)
        bad=deepcopy(f);bad['card_evidence_frame']='old'
        with self.assertRaises(ValueError):v2.snapshot(s,bad)

    def test_snapshot_does_not_cross_card_generation(self):
        self.build();s=self.h.state();f=self.frame(scene='battle_cards')
        s['native_v2_snapshot']=v2.snapshot(s,f);s['card_generation']+=1
        with self.assertRaisesRegex(ValueError,'v2_snapshot_invalidated'):v2.planning_view(self.r,s,f)

    def test_baa_fallback_uses_distinct_two_a_entities(self):
        self.build();self.colors='BAAAA';self.no_np=True;self.gate();self.hidden_cards=True
        for _ in range(10):self.commit(self.request())
        self.gate();op=self.request()
        self.assertEqual(op['action']['group_id'],self.plan['turns'][0]['groups'][1]['group_id'])
        self.assertEqual(len(set(op['action']['slots'])),3)
        op=self.commit(op)
        self.assertEqual(self.h.state()['phase'],'succeeded')

    def test_normal_attack_rebinds_new_current_entities_without_np(self):
        self.build();self.no_np=True;self.gate();self.hidden_cards=True
        for _ in range(10):self.commit(self.request())
        self.gate();op=self.request()
        self.card_epoch=77
        op=self.dispatch(op)
        selected=[x['binding']['entity_id'] for x in op['native_steps'] if x['role'].startswith('card_')]
        self.assertEqual(len(set(selected)),3)
        self.assertTrue(all('-77-' in x for x in selected))
        receipt=self.r.check_effect(op['operation_id'],self.effect(op))
        self.assertEqual(receipt['phase'],'succeeded')

    def test_np_group_keeps_original_np_gate(self):
        self.build();s=self.h.state();f=self.frame(scene='battle_cards')
        s['handoff']['plan']['turns'][0]['groups'][0]['attack_sequence'][0]['card_kind']='np'
        f.pop('np',None)
        with self.assertRaisesRegex(ValueError,'observed_np_unknown'):v2.snapshot(s,f)

    def test_unmodified_complete_np_validator_still_rejects_missing_np(self):
        self.build();f=self.frame(scene='battle_cards');f.pop('np',None)
        with self.assertRaisesRegex(ValueError,'observed_np_unknown'):cards_and_np(f)


class RecoveryNPProposalTests(unittest.TestCase):
    # Reuse original injected owner/Store setup, not its old test suite.
    setUp=RecoveryFixture.setUp
    now=RecoveryFixture.now
    session=RecoveryFixture.session
    build=RecoveryFixture.build
    bind=RecoveryFixture.bind
    frame=RecoveryFixture.frame
    request=RecoveryFixture.request
    dispatch=RecoveryFixture.dispatch
    effect=RecoveryFixture.effect
    gate=RecoveryFixture.gate
    regular=RecoveryFixture.regular
    setup_recovery=RecoveryFixture.setup_recovery
    complete_fields=RecoveryFixture.complete_fields

    def test_sl_checkpoint_still_requires_complete_current_np(self):
        self.setup_recovery()
        f=self.complete_fields(self.frame(scene='battle_cards'))
        self.assertTrue(checkpoint(self.r,f)['complete'])
        f['np']['member2']=None
        with self.assertRaisesRegex(ValueError,'observed_np_unknown'):checkpoint(self.r,f)

    def test_sl_restore_np_changed_or_unknown_is_not_verified(self):
        self.setup_recovery();f=self.complete_fields(self.frame(scene='battle_cards'))
        before=checkpoint(self.r,f)
        after=deepcopy(before)
        for key in ('party_generation','card_generation'):after[key]+=1
        progress={k:self.h.state()[k] for k in ('cursor','used_actions','retry')}
        self.assertTrue(recovery_review(before,after,self.s.clock()['now_ms'],progress,progress)['verified'])
        for value in (101,None):
            bad=deepcopy(after);bad['np']['member2']=value
            self.assertFalse(recovery_review(before,bad,self.s.clock()['now_ms'],progress,progress)['verified'])


if __name__=='__main__':
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c)
        for c in (SkillGateProposalTests,RecoveryNPProposalTests))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    (HERE/(variant+'-summary.json')).write_text(json.dumps(dict(variant=variant,
        imported_v2_path=str(Path(v2.__file__).resolve()),tests=result.testsRun,
        failures=[c.id() for c,_ in result.failures],errors=[c.id() for c,_ in result.errors],
        passed=result.testsRun-len(result.failures)-len(result.errors),
        expected_base_failures=variant=='base',device_connections=0,synthetic_only=True),indent=2)+'\n',encoding='utf8')
    sys.exit(0 if result.wasSuccessful() else 1)
