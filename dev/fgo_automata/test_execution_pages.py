"""Page-visibility regressions; fake inputs only, never a live BBC handle."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from test_execution_native import Harness
from execution_pages import (build_card_snapshot, require_card_snapshot, planning_state,
                             bind_card_entities, current_cards, np_ready, skill_effect, entity_id)
from execution_native import binding_for
from execution_exchange import review_effect_exchange


def skill_page_effect(h, op):
    effect=h.effect(op)
    obs=effect['observation']
    for key in ('cards','np','card_evidence_frame','np_evidence_frame'):
        obs.pop(key,None)
    for key in ('cards','hp_np'):obs['field_evidence'].pop(key,None)
    return effect


def card_page(h):
    state=h.state();snap=state['card_snapshot'];h.clock.tick()
    frame=deepcopy(snap)
    frame.update(scene='battle_cards',frame_id='SYNTHETIC-card-page-new',captured_at=h.clock(),
                 card_evidence_frame='SYNTHETIC-card-page-new',selected_entities=[])
    return frame


class PageEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.h=Harness(self.tmp.name)

    def test_skill_and_target_steps_without_invisible_cards_or_np(self):
        h=self.h;source=deepcopy(h.state()['card_snapshot']);op=h.intent()
        for _ in range(2):
            frame=h.frame(op)
            self.assertNotIn('cards',frame);self.assertNotIn('np',frame)
            self.assertNotIn('cards',frame['field_evidence'])
            op=h.runner.advance(frame)
        self.assertEqual(op['status'],'returned');self.assertEqual(len(h.raw.calls),2)
        self.assertEqual(h.state()['cursor'],0)  # Native return is not effect.
        effect=skill_page_effect(h,op)
        review=skill_effect(op['action'],op['pre_observation'],effect['observation'])
        self.assertTrue(review['semantic_effect_verified'])
        self.assertTrue(review['post_skill_card_recheck_required'])
        self.assertEqual(h.state()['card_snapshot'],source)
        self.assertNotEqual(effect['observation']['frame_id'],source['frame_id'])

    def test_legacy_06_effect_commit_gap_is_not_hidden_by_fabricated_cards(self):
        h=self.h;op=h.dispatch_route();effect=skill_page_effect(h,op)
        # Until 06 consumes the page contract, retain the real boundary:
        # native leaves + semantic review pass, original cursor commit refuses.
        with self.assertRaisesRegex(ValueError,'missing_corresponding_field_evidence'):
            h.runner.confirm_effect(op['operation_id'],effect)
        self.assertEqual(h.state()['cursor'],0)
        self.assertEqual(h.b.get_operation(op['operation_id'])['status'],'returned')
        with self.assertRaises(ValueError):h.runner.advance({})
        self.assertEqual(len(h.raw.calls),2)

    def test_snapshot_provenance_never_relabels_current_page(self):
        h=self.h;s=h.state();s['observation'].pop('cards');s['observation'].pop('np')
        old=deepcopy(s);view=planning_state(s,h.clock())
        self.assertEqual(s,old)
        self.assertEqual(view['observation']['frame_id'],s['observation']['frame_id'])
        self.assertEqual(view['observation']['card_evidence_frame'],s['card_snapshot']['frame_id'])
        self.assertNotEqual(view['observation']['frame_id'],view['observation']['card_evidence_frame'])
        self.assertNotIn('np',view['observation'])

    def test_no_snapshot_means_no_native_input_or_cursor(self):
        h=self.h;op=h.intent();frame=h.frame(op)
        with h.b.store.transaction() as db:
            s=h.b.store.state(db);s.pop('card_snapshot');h.b.store.save(db,s)
        with self.assertRaisesRegex(ValueError,'verified_card_snapshot_required'):h.runner.advance(frame)
        self.assertEqual(h.raw.calls,[]);self.assertEqual(h.state()['cursor'],0)

    def test_snapshot_expiry_clock_context_and_digest_reject(self):
        h=self.h;s=h.state();snap=s['card_snapshot']
        for key in ('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation'):
            changed=deepcopy(s);changed[key]='different'
            with self.subTest(key=key),self.assertRaises(ValueError):
                require_card_snapshot(snap,changed,h.clock(),'bridge-wall-v1')
        with self.assertRaisesRegex(ValueError,'expired'):
            require_card_snapshot(snap,s,h.clock()+31,'bridge-wall-v1')
        with self.assertRaisesRegex(ValueError,'clock_domain'):
            require_card_snapshot(snap,s,h.clock(),'another-boot')
        bad=deepcopy(snap);bad['cards'][0]['owner']='member3'
        with self.assertRaisesRegex(ValueError,'integrity'):require_card_snapshot(bad,s,h.clock(),'bridge-wall-v1')

    def test_every_confirmed_skill_invalidates_snapshot_until_reobserved(self):
        h=self.h;op=h.dispatch_route();effect=h.effect(op)
        h.runner.confirm_effect(op['operation_id'],effect)
        view=h.runner.preview_next_step()
        self.assertEqual(view['allowed_actions'],[])
        self.assertIn('post_skill_card_recheck_required',view['blockers'])
        self.assertEqual(h.state()['cursor'],1)
        h.reobserve_cards()
        self.assertTrue(h.runner.preview_next_step()['allowed_actions'])

    def test_swap_requires_new_deal_then_allows_new_actor(self):
        h=self.h
        for _ in range(3):h.step()
        old=deepcopy(h.state()['card_snapshot']);op=h.dispatch_route()
        h.runner.confirm_effect(op['operation_id'],h.effect(op))
        self.assertEqual(h.runner.preview_next_step()['allowed_actions'],[])
        with self.assertRaisesRegex(ValueError,'context_changed'):
            require_card_snapshot(old,h.state(),h.clock(),'bridge-wall-v1')
        h.reobserve_cards();new=h.state()['card_snapshot']
        self.assertNotEqual(old['cards'][0]['entity_id'],new['cards'][0]['entity_id'])
        self.assertEqual(h.runner.preview_next_step()['allowed_actions'][0]['action']['semantic']['actor_ref'],'member6')

    def test_restore_new_attempt_attack_and_skill_revisions_invalidate(self):
        h=self.h;s=h.state();snap=s['card_snapshot']
        for change in (dict(party_generation=1,card_generation=1),dict(quest_attempt_id='new'),
                       dict(used_actions=['confirmed-skill']),dict(retry={'attempt_count':1})):
            after=dict(s,**change)
            with self.subTest(change=change),self.assertRaises(ValueError):
                require_card_snapshot(snap,after,h.clock(),'bridge-wall-v1')

    def test_entities_local_not_yolo_ids_and_change_each_deal(self):
        h=self.h;f=card_page(h)
        for c in f['cards']:c.pop('entity_id')
        bound=bind_card_entities(f)
        self.assertEqual(len({c['entity_id'] for c in bound['cards']}),5)
        self.assertEqual(bound['cards'],h.state()['card_snapshot']['cards'])
        self.assertNotEqual(entity_id(f,1),entity_id(dict(f,card_generation=f['card_generation']+1),1))
        self.assertNotEqual(entity_id(f,1),entity_id(dict(f,quest_attempt_id='new'),1))

    def test_same_generation_changed_layout_does_not_silently_rebind(self):
        h=self.h;f=card_page(h);f['cards'][0]['color']='B'
        with self.assertRaisesRegex(ValueError,'layout_or_entity_changed'):
            build_card_snapshot(f,h.state(),h.clock(),'SYNTHETIC-verified')

    def test_new_unknown_card_page_invalidates_old_usable_snapshot(self):
        h=self.h;f=card_page(h);f['source']='synthetic_test_double';f['cards'][0]['owner']=None
        with self.assertRaises(ValueError):h.runner.record_card_snapshot(f)
        self.assertIsNone(h.state()['card_snapshot'])
        self.assertEqual(h.runner.preview_next_step()['allowed_actions'],[])

    def test_06_verified_opaque_ids_are_not_replaced_by_01(self):
        h=self.h;f=card_page(h);state=h.state();state['card_snapshot']=None
        for c in f['cards']:c['entity_id']='opaque-06-'+str(c['slot'])
        snapshot=build_card_snapshot(f,state,h.clock(),'SYNTHETIC-06-local-verification',entity_source='06_verified')
        self.assertEqual(snapshot['cards'],f['cards'])
        with self.assertRaisesRegex(ValueError,'foreign_card_entity_id'):
            build_card_snapshot(f,state,h.clock(),'SYNTHETIC-untrusted')

    def test_normal_card_no_np_but_entities_and_selection_still_required(self):
        h=self.h
        for _ in range(10):h.step()
        op=h.intent();op=h.runner.advance(h.frame(op));f=h.frame(op)
        f.pop('np');f.pop('np_evidence_frame')
        op=h.runner.advance(f);self.assertEqual(len(op['native_steps']),2)
        before=len(h.raw.calls)
        for mutate in ('duplicate','not_selectable','wrong_owner','wrong_color','old_frame','already_selected'):
            bad=h.frame(op)
            if mutate=='duplicate':bad['cards'][1]['entity_id']=bad['cards'][0]['entity_id']
            if mutate=='not_selectable':bad['cards'][1]['selectable']=False
            if mutate=='wrong_owner':bad['cards'][1]['owner']='member3'
            if mutate=='wrong_color':bad['cards'][1]['color']='Q'
            if mutate=='old_frame':bad['card_evidence_frame']='old'
            if mutate=='already_selected':bad['selected_entities']=[]
            with self.subTest(mutate=mutate),self.assertRaises(ValueError):h.runner.advance(bad)
        self.assertEqual(len(h.raw.calls),before)

    def test_np_only_requires_its_current_charge_and_unique_np_entity(self):
        h=self.h;f=card_page(h);f.pop('cards')
        f.update(np={'member2':100},np_evidence_frame=f['frame_id'],
            np_cards={'member2':dict(slot=2,entity_id='np-deal-member2',frame_id=f['frame_id'],selectable=True)})
        op=dict(action=dict(kind='attack',slots=[2,1,2],semantic=[dict(card_kind='np',owner_ref='member2')]*3),native_steps=[])
        self.assertEqual(binding_for(op,'card_1',f)['entity_id'],'np-deal-member2')
        for change in (dict(np={}),dict(np={'member2':99}),dict(np_evidence_frame='old')):
            with self.assertRaises(ValueError):binding_for(op,'card_1',dict(f,**change))

    def test_skill_effect_unknown_wrong_target_stale_field_does_not_commit(self):
        h=self.h;op=h.dispatch_route();effect=skill_page_effect(h,op);obs=effect['observation']
        for field in ('target','cooldown','evidence','identity'):
            bad=deepcopy(obs)
            if field=='target':bad['target_effects'][op['action']['source_action_id']]['member']='member3'
            if field=='cooldown':bad['skill_available'][op['action']['source_action_id']]=None
            if field=='evidence':bad['field_evidence']['skills']='old'
            if field=='identity':bad['front']={}
            with self.subTest(field=field),self.assertRaises(ValueError):skill_effect(op['action'],op['pre_observation'],bad)
        self.assertEqual(h.state()['cursor'],0);self.assertEqual(len(h.raw.calls),2)

    def test_timeout_and_stop_between_skill_and_target_never_resend(self):
        for stopped in (False,True):
            with tempfile.TemporaryDirectory() as directory:
                h=Harness(directory);op=h.intent();op=h.runner.advance(h.frame(op))
                if stopped:h.b.stop_session()
                else:h.clock.value+=31
                with self.assertRaises(ValueError):h.runner.advance(h.frame(op))
                self.assertEqual(len(h.raw.calls),1);self.assertEqual(h.state()['cursor'],0)

    def test_exchange_skill_page_without_cards_np_verifies_semantics_only(self):
        from contract_examples import examples
        from script_input import digest
        h=self.h;op=h.dispatch_route();after=skill_page_effect(h,op)['observation'];before=op['pre_observation']
        x=examples();q=x['request'];r=x['receipt'];e=x['effect'];q['action']=op['action']
        q['pre_frame']['frame_id']=before['frame_id'];after['battle_context']=dict(wave=1,turn=1)
        proof=after['target_effects'][op['action']['source_action_id']]['evidence_id'];after['verified_field_evidence_ids']=[proof]
        e.update(post_observation_sha256=digest(after),field_evidence_ids=[proof]);e['post_frame']['frame_id']=after['frame_id']
        r['request_sha256']=e['request_sha256']=digest(q)
        result=review_effect_exchange(q,r,e,before,after,op['action'],q['owner'],1100)
        self.assertTrue(result['semantic_effect_verified'],result);self.assertFalse(result['effect_confirmed'])


if __name__=='__main__':unittest.main()
