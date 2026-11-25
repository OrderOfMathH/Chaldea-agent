"""Delegate to quest_reentry, then atomically adopt its verified new attempt.

Uses the existing Bridge state and ReentrySession navigation. Does not create
a device controller, choose fallback support or reset reentry budgets.
"""
from copy import deepcopy
from quest_reentry import ReentrySession
from support_policy import freeze_support
from execution_native import require, cards_and_np


def begin_reentry(bridge, directory, now_ms, session=None):
    with bridge.store.owner():
        with bridge.store.transaction() as db:
            s=bridge.store.state(db);bridge._check_plan(s);bridge._sync_stop(db,s)
            if s.get('plan_consumer')=='01-general-1':
                first=s['handoff']['plan']['turns'][0]
                require(s['requested_scope']['first_turn']==1 and first['wave']==1 and first.get('battle_turn',first['turn'])==1,
                        'unsupported:reentry_requires_scope_from_quest_start')
            require(not s['pending_operation'] and s['phase'] not in ('stopped','paused','uncertain','succeeded'),
                    'reentry_pending_or_terminal')
            require(bridge._fresh(s.get('captured_at')), 'reentry_needs_fresh_card_gate')
            match=bridge._match(s)
            exhausted=s['retry'] and bridge._retry(s,None).next_action()==('retreat_required',None)
            require(match['status']=='missing' or exhausted, 'no_player_reentry_reason')
            context=dict(run_id=s['session_id'],quest_attempt_id=s['quest_attempt_id'],identity_generation=s['party_generation'])
            if s.get('reentry_link'):
                require(session is not None and str(session.directory)==s['reentry_link']['directory'] and
                        session.state['context']==context and not session.state['pending'],
                        'reuse_existing_reentry_session_no_budget_reset')
            else:
                require(session is None, 'unexpected_reentry_session')
                session=ReentrySession.create(s['handoff']['plan'],context,directory,now_ms)
            if s.get('plan_consumer')=='01-general-1':
                session.state['turn_index']=s['turn_index'];session.save()
            require(session.state['phase']=='watching','reentry_contract_blocked')
            s.update(phase='reentry_required',reason='player_retry_exhausted' if exhausted else 'missing_cards',
                     state_version=s['state_version']+1,reentry_link=dict(directory=str(session.directory),
                         from_attempt=s['quest_attempt_id'],support_policy_sha256=session.state['contract']['support_snapshot']['sha256']))
            bridge.store.save(db,s);bridge.store.event(db,'reentry_delegated',context=context,reason=s['reason'])
            return session


def adopt_new_attempt(bridge, session, observation):
    """One new attempt, new identities/cards, cursor=0 only AFTER entry evidence.

    Current 06 validator deliberately accepts only synthetic_test_double. Real
    adoption stays unavailable until 06 accepts verified bound observations.
    """
    with bridge.store.owner(),session.lock:
        with bridge.store.transaction() as db:
            s=bridge.store.state(db);bridge._check_plan(s);bridge._sync_stop(db,s)
            require(s['phase']=='reentry_required' and not s['pending_operation'], 'reentry_not_pending')
            r=session.state;link=s.get('reentry_link',{})
            require(str(session.directory)==link.get('directory') and r['context']['run_id']==s['session_id'] and
                    r['contract']['plan_sha256']==s['plan_sha256'] and r['phase']=='watching' and r['reentry_count']>0 and
                    r['context']['quest_attempt_id']!=s['quest_attempt_id'], 'new_attempt_not_verified')
            require(r['contract']['support_snapshot']['sha256']==link.get('support_policy_sha256')==
                    freeze_support(s['handoff']['plan'])['sha256'], 'starting_support_policy_changed')
            require(observation.get('party_generation')==s['party_generation']+1 and
                    observation.get('card_generation')==s['card_generation']+1, 'new_attempt_generation_required')
            expected={m['party_member_id']:m['initial_slot'] for m in s['handoff']['plan']['party']}
            require(observation.get('party_slots')==expected and observation.get('scene')=='battle_attack_marker',
                    'new_attempt_initial_party_unknown')
            cards_and_np(observation)
            candidate=deepcopy(s)
            candidate.update(quest_attempt_id=r['context']['quest_attempt_id'],wave=1,turn=1,
                party_generation=observation['party_generation'],card_generation=observation['card_generation'],observation=None)
            if s.get('plan_consumer')=='01-general-1':
                candidate.update(turn_index=0,turn_id=s['handoff']['plan']['turns'][0]['turn_id'],next_turn=None,
                                 card_snapshot=None)
            bridge._validate_observation(db,candidate,observation)
            bridge._apply_observation(db,candidate,observation)
            candidate.update(cursor=0,used_actions=[],retry=None,restore_checkpoint=None,phase='regular',
                             retry_groups_revision=0,reason='new_attempt_fresh_observation',reentry_count=r['reentry_count'])
            candidate['reentry_link']['from_attempt']=candidate['quest_attempt_id']
            bridge.store.save(db,candidate)
            bridge.store.event(db,'new_attempt_adopted',quest_attempt_id=candidate['quest_attempt_id'],
                               frame_id=observation['frame_id'],old_skill_state_invalidated=True)
            return bridge._public(candidate)
