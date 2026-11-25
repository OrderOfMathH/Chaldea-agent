"""Existing MuMuLifecycle leaf + 06 restore operation; no second recovery FSM.

Launch return only leaves the existing op in returned/awaiting effect. Login,
continue-dialog navigation and a new BBC handle remain explicit host duties.
Only a verified original-turn checkpoint can advance the existing RetryCursor.
"""
from copy import deepcopy
from execution_native import require, cards_and_np
from execution_local import recovery_review


class RecoveryStepRunner:
    def __init__(self, bridge, lifecycle, owner_guard, clock_ms, synthetic=True):
        self.bridge, self.lifecycle, self.owner_guard = bridge, lifecycle, owner_guard
        self.clock_ms, self.synthetic = clock_ms, synthetic

    def launch_pending(self, before):
        b=self.bridge
        with b.store.owner():
            with b.store.transaction() as db:
                s=b.store.state(db);b._check_plan(s);b._sync_stop(db,s)
                require(s['phase'] not in ('stopped','paused','uncertain'), 'recovery_session_not_actionable')
                op=b.store.operation(db,operation_id=s['pending_operation'])
                require(op and op['status']=='intent' and op['action']['kind']=='restore', 'no_restore_intent_no_relaunch')
                require(self.owner_guard() is True, 'recovery_device_owner_lost')
                if self.synthetic:
                    require(s['mode']=='offline_fake_only' and before.get('evidence_kind')=='synthetic_test_double',
                            'explicit_recovery_fixture_required')
                else:
                    validator=getattr(b,'validate_native_recovery',None)
                    require(callable(validator) and validator(s,op,before) is True, 'live_recovery_adapter_not_accepted')
                require(before.get('session_id')==s['session_id'] and before.get('quest_attempt_id')==s['quest_attempt_id']
                        and before.get('plan_sha256')==s['plan_sha256'] and
                        before.get('wave')==s['wave'] and before.get('turn')==s['turn'] and
                        before.get('used_skills')==s['used_actions'], 'recovery_checkpoint_context_or_progress_changed')
                require(s['restore_checkpoint'] and all(before.get(k)==s['restore_checkpoint'][k] for k in
                        ('party_slots','hp','np','cooldowns')), 'checkpoint_does_not_match_pre_attack')
                require(before.get('party_generation')==s['party_generation'] and
                        before.get('card_generation')==s['card_generation'], 'recovery_checkpoint_generation_changed')
                op['recovery_before']=deepcopy(before)
                op['recovery_progress']={k:deepcopy(s[k]) for k in ('cursor','used_actions','retry')}
                # Check complete checkpoint now, never discover missing evidence
                # after launching. Synthetic after-copy is validation ONLY.
                check=deepcopy(before);check.update(party_generation=s['party_generation']+1,
                    card_generation=s['card_generation']+1,captured_ms=self.clock_ms())
                require(recovery_review(before,check,self.clock_ms(),op['recovery_progress'],op['recovery_progress'])['verified'],
                        'recovery_checkpoint_incomplete')
                op.update(status='dispatched',dispatch_intent_at=b.clock(),dispatched_at=None)
                b.store.save_operation(db,op)
                b.store.event(db,'restore_launch_intent',operation_id=op['operation_id'],same_turn_recovered=False)
            try:
                state=self.lifecycle.state()
                require(state.get('pids')==[], 'app_not_confirmed_absent_no_restart')
                def guard():
                    require(self.owner_guard() is True and not b.store.stop_file.exists(), 'recovery_stop_or_owner_lost')
                    require(b.clock()<=op['deadline'], 'recovery_dispatch_deadline')
                    op['dispatched_at']=b.clock()
                reply=self.lifecycle.app('launch',before_dispatch=guard)
                with b.store.transaction() as db:
                    s=b.store.state(db);b._sync_stop(db,s)
                    op.update(status='returned',native_return=reply,returned_at=b.clock())
                    b.store.save_operation(db,op)
                    b.store.event(db,'restore_launch_returned',operation_id=op['operation_id'],
                                  actual_device_input=not self.synthetic,same_turn_recovered=False)
                return op
            except Exception as exc:
                with b.store.transaction() as db:
                    s=b.store.state(db);b._sync_stop(db,s);b._uncertain(db,s,op,'restore_launch_uncertain:'+str(exc))
                return op

    def confirm_recovered(self, operation_id, after, effect):
        b=self.bridge
        with b.store.owner():
            with b.store.connect() as db:
                s=b.store.state(db);op=b.store.operation(db,operation_id=operation_id)
            require(op and op['status']=='returned' and op.get('recovery_before'), 'restore_not_awaiting_effect')
            progress={k:s[k] for k in ('cursor','used_actions','retry')}
            review=recovery_review(op['recovery_before'],after,self.clock_ms(),op['recovery_progress'],progress)
            require(review['verified'],review['reason'])
            obs=effect.get('observation',{})
            require(after.get('frame_id')==obs.get('frame_id') and all(after.get(k)==obs.get(k) for k in
                    ('party_slots','hp','np','cooldowns','party_generation','card_generation')), 'restore_effect_frame_or_fields_disagree')
            cards_and_np(obs)
            require(sorted(after['cards'])==sorted(c['owner']+':'+c['color'] for c in obs['cards']) and
                    sorted(after['party'])==sorted(obs['party_slots']) and after['effects']==obs.get('effects'),
                    'restore_cards_or_effects_disagree')
            # No skill replay: Bridge only acknowledges restore and preserves cursor.
            return b.confirm_effect(operation_id,effect)
