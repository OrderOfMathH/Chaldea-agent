"""Targeted attack timing on original APIs and temporary injected owner only."""
from copy import deepcopy
from pathlib import Path
import json,sys,unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parent/'evidence/support_hotpath01_20261031/attack-clock-integration';APP=Path(__file__).resolve().parent
variant='patched'  # all tests run against actual APP imports, not proposal modules
import execution_native_v2 as v2
import owned_task_loop as host
host.APP=APP
from test_execution_t1_v2 import T1V2Tests as F
from device_session import DeviceError

class AttackClockTests(unittest.TestCase):
    setUp=F.setUp;now=F.now;session=F.session;build=F.build;bind=F.bind
    gate=F.gate;regular=F.regular;request=F.request;dispatch=F.dispatch;effect=F.effect

    def frame(self,op=None,scene='battle_attack_marker',changes=None):
        # The new route starts on an already open card page. This synthetic
        # producer supplies card_1 control there, never modifies the saved op.
        producer_op=deepcopy(op)
        if producer_op and producer_op.get('attack_origin_scene')=='battle_cards' and not producer_op.get('native_route'):
            producer_op['native_route']=['card_1','card_2','card_3']
        f=F.frame(self,producer_op,scene,changes)
        if f['scene']!='battle_cards':
            for key in ('cards','card_evidence_frame','np','np_evidence_frame'):f.pop(key,None)
        else:
            for key in ('skill_available','target_semantics','cooldowns'):f[key]={}
        self.ms+=getattr(self,'latency',0)
        snap=self.h.state().get('native_v2_snapshot')
        self.__dict__.setdefault('timeline',[]).append(dict(frame_id=f['frame_id'],scene=f['scene'],
            operation_id=f.get('operation_id'),captured_ms=f['clock']['captured_ms'],
            published_ms=f['clock']['published_ms'],before_consume_ms=self.ms,
            frame_age_ms=self.ms-f['clock']['captured_ms'],
            snapshot_age_ms=self.ms-snap['clock']['captured_ms'] if snap else None,
            latency_added_ms=getattr(self,'latency',0),cards_provided='cards' in f))
        return f

    def setup_regular(self,colors='QABAA'):
        self.latency=0;self.build();self.colors=colors;self.regular()
        self.assertEqual(self.h.state()['cursor'],10)
        self.assertEqual(self.h.state()['used_actions'],[a['action_id'] for a in self.plan['turns'][0]['regular_actions']])
        self.timeline=[];self.latency=1300

    def inspect(self):
        op=self.dispatch(self.request('inspect_cards'))
        f=self.effect(op);self.r.check_effect(op['operation_id'],f)
        self.inspection_captured_ms=f['clock']['captured_ms']

    def count(self):return sum('tap' in c for c in self.fake.calls)

    def direct(self,colors='QABAA'):
        self.setup_regular(colors);self.inspect()
        return host.consume_native(self.r,self.frame(scene='battle_cards'))['result']

    def tearDown(self):
        if not hasattr(self,'h'):return
        s=self.h.state();folder=HERE/(variant+'-traces');folder.mkdir(exist_ok=True)
        pending=self.h.b.get_operation(s['pending_operation']) if s.get('pending_operation') else None
        data=dict(synthetic_only=True,device_connections=0,game_inputs=0,
            timeline=getattr(self,'timeline',[]),phase=s['phase'],cursor=s['cursor'],
            used_actions=s['used_actions'],retry=s.get('retry'),pending_operation=pending,
            findings=getattr(self,'findings',[]))
        (folder/(self._testMethodName+'.json')).write_text(json.dumps(data,indent=2)+'\n',encoding='utf8')

    def test_existing_back_marker_path_expires_before_attack_intent(self):
        self.setup_regular();self.inspect();before=self.count()
        # Explicitly request the legal original Back op, without host routing.
        op=self.request('back_from_cards','battle_cards');op=self.dispatch(op)
        self.r.check_effect(op['operation_id'],self.effect(op))
        with self.assertRaisesRegex(ValueError,'v2_card_snapshot_expired'):
            self.request()
        self.assertIsNone(self.h.state()['pending_operation'])
        self.assertEqual(self.count(),before+1)
        self.assertGreater(self.ms-self.inspection_captured_ms,6000)

    def test_host_current_card_page_actual_expiry_or_proposed_direct_attack(self):
        self.setup_regular();self.inspect();before=self.count();f=self.frame(scene='battle_cards')
        if variant=='actual':
            with self.assertRaisesRegex(ValueError,'v2_card_snapshot_expired'):
                host.consume_native(self.r,f)
            self.assertIsNone(self.h.state()['pending_operation'])
        else:
            op=host.consume_native(self.r,f)['result']
            self.assertEqual(op['action']['kind'],'attack')
            self.assertEqual(op['attack_origin_scene'],'battle_cards')
            self.assertEqual(op['attack_entities'],{})
            self.assertEqual(op['action']['group_id'],self.plan['turns'][0]['groups'][0]['group_id'])
        self.assertEqual(self.count(),before)  # Choosing is never a game input.

    def test_existing_intent_fresh_per_card_and_result_need_no_old_snapshot_ttl(self):
        self.setup_regular();self.latency=0;self.gate();op=self.request()
        self.assertEqual(op['action']['kind'],'attack');self.latency=1300
        start=self.ms;before=self.count();op=self.dispatch(op)
        self.assertEqual(op['native_route'],['attack_open','card_1','card_2','card_3'])
        self.assertEqual(self.count()-before,4)
        self.assertEqual(len({x['frame_id'] for x in op['native_steps']}),4)
        result=self.r.check_effect(op['operation_id'],self.effect(op))
        self.assertEqual(result['phase'],'succeeded');self.assertGreater(self.ms-start,6500)
        self.assertEqual(self.h.state()['cursor'],10)
        self.assertTrue(any(r['snapshot_age_ms'] and r['snapshot_age_ms']>6000 for r in self.timeline))
        self.findings=[dict(native_route=op['native_route'],selected_entities=[x['binding']['entity_id'] for x in op['native_steps'] if x['role'].startswith('card_')],
            elapsed_ms=self.ms-start,result=result)]

    @unittest.skipUnless(variant=='patched','candidate-only full attack route')
    def test_direct_qab_priority_fresh_three_cards_extra_break_success_stop(self):
        op=self.direct();before=self.count();op=self.dispatch(op)
        self.assertEqual(op['native_route'],['card_1','card_2','card_3'])
        self.assertEqual(self.count()-before,3)
        self.assertEqual(op['action']['group_id'],self.plan['turns'][0]['groups'][0]['group_id'])
        self.assertEqual(len({x['binding']['entity_id'] for x in op['native_steps']}),3)
        result=self.r.check_effect(op['operation_id'],self.effect(op));self.assertEqual(result['phase'],'succeeded')
        self.assertEqual(self.h.state()['cursor'],10)
        before=self.count()
        with self.assertRaises((ValueError,DeviceError)):self.request()
        self.assertEqual(self.count(),before)
        self.findings=[dict(route=op['native_route'],result=result)]

    @unittest.skipUnless(variant=='patched','candidate-only BAA route')
    def test_direct_baa_two_actual_a_entities_and_first_card_rebinding(self):
        op=self.direct('BAABB');self.assertEqual(op['action']['group_id'],self.plan['turns'][0]['groups'][1]['group_id'])
        # A changed deal before selection is supplied by THIS current frame,
        # not copied from the inspection or old slot-based prediction.
        self.card_epoch=1;op=self.dispatch(op)
        self.assertEqual(op['action']['slots'],[1,2,3])
        self.assertEqual(len({x['binding']['entity_id'] for x in op['native_steps']}),3)
        self.assertTrue(all('-1-' in x['binding']['entity_id'] for x in op['native_steps']))
        self.assertEqual(self.r.check_effect(op['operation_id'],self.effect(op))['phase'],'succeeded')

    @unittest.skipUnless(variant=='patched','candidate-only guard cases')
    def test_second_card_rejects_bad_ack_selection_entities_owner_generation_and_age(self):
        op=self.direct();op=self.r.native_step(self.frame(op));self.assertEqual(len(op['native_steps']),1)
        mutations=[('no_ack',lambda f:f.pop('previous_step_effect'), 'previous'),
            ('wrong_selected',lambda f:f.update(selected_entities=[]),'selection'),
            ('foreign_physical_id',lambda f:f['cards'][1].update(entity_id='foreign-card'),'physical_card'),
            ('selected_badge_hides_owner',lambda f:f['cards'][0].update(owner=None),'identity_or_availability'),
            ('wrong_generation',lambda f:f['binding'].update(card_generation=999),'binding'),
            ('expired_frame',lambda f:setattr(self,'ms',self.ms+1510),'expired')]
        outcomes=[]
        for name,mutate,reason in mutations:
            with self.subTest(name=name):
                f=self.frame(op);mutate(f);before=self.count()
                with self.assertRaises((ValueError,DeviceError)) as err:self.r.native_step(f)
                self.assertIn(reason,str(err.exception));self.assertEqual(self.count(),before)
                self.assertEqual(len(self.h.b.get_operation(op['operation_id'])['native_steps']),1)
                outcomes.append(dict(case=name,error=str(err.exception),extra_inputs=0))
        op=self.dispatch(op);self.assertEqual(self.r.check_effect(op['operation_id'],self.effect(op))['phase'],'succeeded')
        self.findings=outcomes

    @unittest.skipUnless(variant=='patched','candidate-only computation expiry')
    def test_direct_group_computation_must_finish_within_current_frame_ttl(self):
        self.setup_regular();self.inspect();f=self.frame(scene='battle_cards');original=self.h.b._match
        def slow(*args,**kwargs):
            result=original(*args,**kwargs);self.ms+=250;return result
        before=self.count()
        with patch.object(self.h.b,'_match',side_effect=slow):
            with self.assertRaisesRegex(DeviceError,'expired'):host.consume_native(self.r,f)
        self.assertIsNone(self.h.state()['pending_operation']);self.assertEqual(self.count(),before)

    @unittest.skipUnless(variant=='patched','candidate-only result constraints')
    def test_missing_extra_is_unknown_even_with_all_crit_and_break(self):
        op=self.dispatch(self.direct());r=self.r.check_effect(op['operation_id'],self.effect(op,extra=False))
        self.assertEqual(r['outcome'],'unknown');self.assertEqual(r['phase'],'paused')

    @unittest.skipUnless(variant=='patched','candidate-only result constraints')
    def test_one_not_critical_is_failure_even_with_extra_and_break(self):
        op=self.dispatch(self.direct());r=self.r.check_effect(op['operation_id'],self.effect(op,critical=[True,False,True]))
        self.assertEqual(r['outcome'],'failed');self.assertEqual(r['phase'],'paused')
        self.assertEqual(self.h.state()['retry']['phase'],'restore')

    @unittest.skipUnless(variant=='patched','candidate-only result constraints')
    def test_no_break_is_failure_even_with_three_crit_and_extra(self):
        op=self.dispatch(self.direct());f=self.effect(op);f['attack_result']['break_observed']=False
        r=self.r.check_effect(op['operation_id'],f);self.assertEqual(r['outcome'],'failed')
        self.assertEqual(r['phase'],'paused')

    @unittest.skipUnless(variant=='patched','candidate-only stop')
    def test_stop_after_first_card_prevents_any_further_input(self):
        op=self.direct();op=self.r.native_step(self.frame(op));f=self.frame(op);before=self.count();self.r.stop()
        with self.assertRaises(DeviceError):self.r.native_step(f)
        self.assertEqual(self.count(),before)

if __name__=='__main__':
    selected=sys.argv[1:]
    suite=(unittest.defaultTestLoader.loadTestsFromNames(selected,module=sys.modules[__name__]) if selected else
           unittest.defaultTestLoader.loadTestsFromTestCase(AttackClockTests))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    summary=dict(variant=variant,tests=result.testsRun,passed=result.testsRun-len(result.skipped)-len(result.failures)-len(result.errors),
        skipped=len(result.skipped),failures=len(result.failures),errors=len(result.errors),synthetic_only=True)
    summary['selected']=selected
    (HERE/(variant+('-selected' if selected else '')+'-summary.json')).write_text(json.dumps(summary,indent=2)+'\n',encoding='utf8')
    sys.exit(not result.wasSuccessful())
