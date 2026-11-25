"""01/06 integration on synthetic raw handles, never creates BBC/MuMu objects."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest

BRIDGE = Path(__file__).resolve().parents[1]/'codex_bridge'
if str(BRIDGE) not in sys.path:
    sys.path.insert(0,str(BRIDGE))
from core import Bridge
from fake import fixture, FakeExecutor, make_decision, stamp_observation
from legacy import PLAN, FILE_SHA256
from execution_native import NativeStepRunner, OwnedBBCTransport, route_for, binding_for, SCENES, cards_and_np
from execution_owner import DeviceLease
from execution_exchange import review_effect_exchange
from execution_pages import entity_id


class Clock:
    def __init__(self): self.value=1000.
    def __call__(self): return self.value
    def tick(self): self.value+=.01;return self.value


class Raw:
    def __init__(self,clock): self.clock=clock;self.calls=[];self.releases=0;self.fault=False;self.on_touch=None
    def touch(self,point,duration):
        self.calls.append(list(point));self.clock.tick()
        if self.on_touch:self.on_touch()
        if self.fault:raise TimeoutError('synthetic native return lost')
        return None
    def release(self):self.releases+=1


def enriched(obs):
    obs=deepcopy(obs)
    for c in obs['cards']:
        c['entity_id']=entity_id(obs,c['slot'])
    obs['card_evidence_frame']=obs['np_evidence_frame']=obs['frame_id']
    obs.setdefault('effects',[])  # Explicit synthetic known-empty buff fixture.
    return obs


class Harness:
    def __init__(self,directory):
        self.clock=Clock();self.b=Bridge(directory,clock=self.clock);self.b.initialize()
        obs=enriched(fixture(self.state(),self.clock));self.b.ingest_fake_observation(obs)
        self.raw=Raw(self.clock);self.cancel=threading.Event()
        self.transport=OwnedBBCTransport(self.raw,lambda:True,self.cancel,[2560,1440],synthetic=True)
        self.runner=NativeStepRunner(self.b,self.transport)
        self.reobserve_cards()

    def reobserve_cards(self):
        # Explicit separate synthetic card-page capture, never stamped as the
        # skill page's visible fields. Production must get this from capture.
        self.clock.tick();s=self.state()
        frame=enriched(stamp_observation(s,s['observation'],self.clock))
        frame.update(scene='battle_cards',clock_domain='bridge-wall-v1',source='synthetic_test_double')
        self.runner.record_card_snapshot(frame)

    def state(self):
        with self.b.store.connect() as db:return self.b.store.state(db)

    def intent(self):return self.b.submit_decision(make_decision(self.runner.preview_next_step()))

    def frame(self,op):
        s=self.state();self.clock.tick()
        f=enriched(stamp_observation(s,s['observation'],self.clock))
        f.update(schema_version='automata-native-1',clock_domain='bridge-wall-v1',source='synthetic_test_double',
                 operation_id=op['operation_id'],resolution=[2560,1440],state_version=s['state_version'],phase=s['phase'],
                 battle_context=dict(wave=s['wave'],turn=s['turn']),input_profile=dict(skill_confirmation=False,special_option=False))
        route=op.get('native_route') or route_for(op['action'],f['input_profile'])
        steps=op.get('native_steps',[]);role=route[len(steps)]
        f['scene']=SCENES[role]
        if role=='swap_confirm':f['selected_members']=[op['action']['semantic'][k] for k in ('out_ref','in_ref')]
        f['selected_entities']=[x['binding']['entity_id'] for x in steps if x['role'].startswith('card_')]
        if steps:f['previous_step_effect']=dict(step_id=steps[-1]['step_id'],frame_id=f['frame_id'],confirmed=True,evidence_id='SYNTHETIC-ack')
        binding=binding_for(op,role,f)
        f['controls']=[dict(role=role,binding=binding,frame_id=f['frame_id'],enabled=True,evidence_id='SYNTHETIC-control',rect=[100,200,140,240])]
        if f['scene'] != 'battle_cards':
            for key in ('cards','np','card_evidence_frame','np_evidence_frame'):
                f.pop(key,None)
            for key in ('cards','hp_np'):f['field_evidence'].pop(key,None)
        return f

    def dispatch_route(self,op=None):
        op=op or self.intent()
        while op['status']!='returned':op=self.runner.advance(self.frame(op))
        return op

    def effect(self,op,outcome='passed'):
        self.clock.tick()
        _,effect=FakeExecutor(outcome).dispatch(op,self.state(),self.clock)
        obs=enriched(effect['observation']);a=op['action'];target=a.get('semantic',{}).get('target_ref') if a['kind']!='attack' else None
        if target:obs['target_effects']={a['source_action_id']:dict(member=target,frame_id=obs['frame_id'],evidence_id='SYNTHETIC-target-effect')}
        effect['observation']=obs
        return effect

    def step(self,outcome='passed'):
        op=self.dispatch_route();effect=self.effect(op,outcome)
        result=self.runner.confirm_effect(op['operation_id'],effect)
        if op['action']['kind'] in ('skill','sl_skill','swap'):self.reobserve_cards()
        return result


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.h=Harness(self.tmp.name)

    def test_skill_target_return_does_not_advance_cursor(self):
        h=self.h;op=h.intent();op=h.runner.advance(h.frame(op))
        self.assertEqual(h.state()['cursor'],0);self.assertEqual(op['status'],'dispatched')
        op=h.runner.advance(h.frame(op));self.assertEqual(op['status'],'returned')
        self.assertEqual(h.state()['cursor'],0)
        result=h.runner.confirm_effect(op['operation_id'],h.effect(op))
        self.assertEqual(result['status'],'effect_confirmed');self.assertEqual(h.state()['cursor'],1)
        self.assertEqual(len(h.raw.calls),2)

    def test_fixed_full_t1_twenty_two_native_leaves_success_stops(self):
        h=self.h
        for _ in range(11):h.step()
        self.assertEqual(h.state()['phase'],'succeeded');self.assertEqual(h.state()['cursor'],10)
        self.assertEqual(h.b.preview_next_step()['allowed_actions'],[])
        self.assertEqual(len(h.raw.calls),22)
        self.assertEqual(h.state()['game_actions'],0)
        self.assertEqual(hashlib.sha256(PLAN.read_bytes()).hexdigest(),FILE_SHA256)

    def test_repeated_step_or_missing_ack_never_repeats_touch(self):
        h=self.h;op=h.intent();f=h.frame(op);op=h.runner.advance(f)
        for bad in (f,dict(h.frame(op),previous_step_effect={})):
            with self.assertRaises(ValueError):h.runner.advance(bad)
        self.assertEqual(len(h.raw.calls),1)

    def test_native_lost_reply_and_new_worker_never_resend(self):
        h=self.h;op=h.intent();h.raw.fault=True;out=h.runner.advance(h.frame(op))
        self.assertEqual(out['status'],'uncertain');self.assertEqual(h.raw.releases,1)
        new=NativeStepRunner(Bridge(self.tmp.name,clock=h.clock),h.transport)
        with self.assertRaises(ValueError):new.advance(h.frame(op))
        self.assertEqual(len(h.raw.calls),1)

    def test_stop_between_skill_and_target(self):
        h=self.h;op=h.intent();op=h.runner.advance(h.frame(op));h.b.stop_session()
        with self.assertRaises(ValueError):h.runner.advance(h.frame(op))
        self.assertEqual(len(h.raw.calls),1)

    def test_stop_during_native_return_prevents_effect_cursor(self):
        h=self.h;h.raw.on_touch=h.b.stop_session;op=h.runner.advance(h.frame(h.intent()))
        self.assertEqual(h.b.get_state()['phase'],'stopped');self.assertEqual(h.state()['cursor'],0)
        self.assertEqual(len(h.raw.calls),1)

    def test_target_change_unknown_geometry_and_stale_rejected_before_input(self):
        h=self.h;op=h.intent();f=h.frame(op)
        changes=[dict(captured_at=1),dict(clock_domain='other-boot'),dict(resolution=[1920,1080]),
                 dict(operation_id='other'),dict(party_generation=9),dict(controls=[]),dict(battle_context={}),dict(state_version=-1)]
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):h.runner.advance(dict(f,**change))
        self.assertEqual(h.raw.calls,[])

    def test_skill_effect_requires_current_cooldown_identity_and_target(self):
        h=self.h;op=h.dispatch_route();e=h.effect(op)
        for change in ('cooldown','identity','target'):
            bad=deepcopy(e)
            if change=='cooldown':bad['observation']['cooldowns']={}
            if change=='identity':bad['observation']['front']={}
            if change=='target':bad['observation']['target_effects']={}
            with self.subTest(change=change),self.assertRaises(ValueError):h.runner.confirm_effect(op['operation_id'],bad)
        self.assertEqual(h.state()['cursor'],0)
        h.runner.confirm_effect(op['operation_id'],e);self.assertEqual(h.state()['cursor'],1)

    def test_swap_requires_observed_new_generation_and_actual_six_slots(self):
        h=self.h
        for _ in range(3):h.step()
        op=h.dispatch_route();e=h.effect(op);bad=deepcopy(e)
        bad['observation']['party_slots']=h.state()['observation']['party_slots']
        with self.assertRaises(ValueError):h.runner.confirm_effect(op['operation_id'],bad)
        bad=deepcopy(e);bad['observation']['party_generation']-=1
        with self.assertRaises(ValueError):h.runner.confirm_effect(op['operation_id'],bad)
        h.runner.confirm_effect(op['operation_id'],e)
        h.reobserve_cards()
        next_action=h.b.preview_next_step()['allowed_actions'][0]['action']
        self.assertEqual(next_action['semantic']['actor_ref'],'member6')
        self.assertEqual(next_action['semantic']['observed_front_slot'],1)

    def test_live_transport_cannot_bypass_06_fake_gate(self):
        h=self.h;h.transport.live=True;h.transport.acceptance_id='not-a-real-acceptance'
        with self.assertRaisesRegex(ValueError,'bridge_live_observation_adapter_missing|live_observation_unverified'):
            h.runner.advance(h.frame(h.intent()))
        self.assertEqual(h.raw.calls,[])

    def test_attack_entity_change_between_cards_is_not_clicked(self):
        h=self.h
        for _ in range(10):h.step()
        op=h.intent();op=h.runner.advance(h.frame(op));op=h.runner.advance(h.frame(op))
        f=h.frame(op);f['cards'][1]['owner']='member3'
        with self.assertRaises(ValueError):h.runner.advance(f)
        self.assertEqual(len([x for x in op['native_steps'] if x['role'].startswith('card_')]),1)

    def test_guard_expires_during_durable_storage(self):
        h=self.h;op=h.intent();original=h.transport.touch_once
        def delayed(point,frame,guard):h.clock.value+=2;return original(point,frame,guard)
        h.transport.touch_once=delayed
        result=h.runner.advance(h.frame(op))
        self.assertEqual(result['status'],'uncertain');self.assertEqual(h.raw.calls,[])


class LeaseTests(unittest.TestCase):
    def test_shared_probe_lock_excludes_second_session_and_preserves_legacy(self):
        with tempfile.TemporaryDirectory() as d:
            identity={k:'a'*64 for k in ('host_id','boot_id','domain_id')}
            a=DeviceLease('01','device',identity,1,test_root=d)
            with a:
                self.assertTrue(a.held())
                with self.assertRaises(FileExistsError):DeviceLease('06','device',identity,2,test_root=d).__enter__()
            self.assertFalse((Path(d)/'probe.lock').exists())
            (Path(d)/'probe.lock').write_text('legacy owner')
            with self.assertRaises(FileExistsError):a.__enter__()
            self.assertEqual((Path(d)/'probe.lock').read_text(),'legacy owner')

    def test_replaced_lock_is_not_deleted(self):
        with tempfile.TemporaryDirectory() as d:
            identity={k:'b'*64 for k in ('host_id','boot_id','domain_id')}
            with DeviceLease('01','device',identity,1,test_root=d) as lease:
                (Path(d)/'probe.lock').write_text('{"new_owner": true}')
                self.assertFalse(lease.held())
            self.assertTrue((Path(d)/'probe.lock').exists())


class ExchangeTests(unittest.TestCase):
    def test_06_exchange_hash_target_and_scheduled_are_not_effect(self):
        from contract_examples import examples
        from script_input import digest
        x=examples();q=x['request'];r=x['receipt'];e=x['effect']
        with tempfile.TemporaryDirectory() as d:
            h=Harness(d);op=h.dispatch_route();after=h.effect(op)['observation'];before=h.state()['observation']
            q['action']=op['action'];q['pre_frame']['frame_id']=before['frame_id']
            after['battle_context']=dict(wave=1,turn=1)
            proof=after['target_effects'][op['action']['source_action_id']]['evidence_id']
            after['verified_field_evidence_ids']=[proof]
            e.update(post_observation_sha256=digest(after),field_evidence_ids=[proof]);e['post_frame']['frame_id']=after['frame_id']
            r['request_sha256']=e['request_sha256']=digest(q)
            review=review_effect_exchange(q,r,e,before,after,q['action'],q['owner'],1100)
            self.assertTrue(review['semantic_effect_verified'],review)
            self.assertFalse(review['effect_confirmed'])
            r['status']='scheduled'
            self.assertFalse(review_effect_exchange(q,r,e,before,after,q['action'],q['owner'],1100)['correlation_valid'])
            r['status']='returned';after['np']['member2']=10
            self.assertIn('post_observation_hash_mismatch',review_effect_exchange(q,r,e,before,after,q['action'],q['owner'],1100)['semantic_blockers'])


class CardBindingTests(unittest.TestCase):
    def test_np_requires_real_charge_selectability_and_unique_entity(self):
        with tempfile.TemporaryDirectory() as d:
            h=Harness(d);f=deepcopy(h.state()['observation']);f.update(selected_entities=[],scene='battle_cards')
            f['np_cards']={'member2':dict(owner='member2',slot=2,entity_id='np-member2',frame_id=f['frame_id'],selectable=True)}
            op=dict(action=dict(kind='attack',slots=[2,1,2],semantic=[dict(card_kind='np',owner_ref='member2')]*3),native_steps=[])
            with self.assertRaises(ValueError):binding_for(op,'card_1',f)
            f['np']['member2']=100
            binding=binding_for(op,'card_1',f);self.assertEqual(binding['entity_id'],'np-member2')
            op['native_steps']=[dict(role='card_1',binding=binding)];f['selected_entities']=['np-member2']
            with self.assertRaises(ValueError):binding_for(op,'card_2',f)

    def test_post_sl_revision_rebinds_group_priority_after_restart(self):
        with tempfile.TemporaryDirectory() as d:
            h=Harness(d)
            # Persisted post-SL checkpoint fixture, not a dispatched game skill.
            with h.b.store.transaction() as db:
                s=h.b.store.state(db);p=s['handoff']['plan'];g=p['turns'][0]['groups']
                from card_rules import RetryCursor
                cur=RetryCursor([x['group_id'] for x in g],[x['action_id'] for x in p['turns'][0]['sl_actions']])
                cur.sl_count=1;s.update(cursor=10,retry=cur.__dict__,retry_groups_revision=0)
                s['observation']['cards'][0]['color']='A'  # QAB gone; BAA remains.
                # A changed physical deal cannot retain the old generation.
                s['card_generation']+=1;s['observation']['card_generation']=s['card_generation']
                h.b.store.save(db,s)
            h.reobserve_cards()
            preview=h.runner.preview_next_step()
            self.assertEqual(preview['allowed_actions'][0]['action']['group_id'],g[1]['group_id'])
            self.assertEqual(h.state()['retry']['groups'],[g[1]['group_id']])
            self.assertEqual(h.state()['retry']['sl_count'],1)


if __name__=='__main__':unittest.main()
