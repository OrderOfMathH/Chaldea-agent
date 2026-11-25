"""Synchronous calls on the existing T1 recovery operation. No controller."""
from copy import deepcopy
from execution_native import require


def ensure_authority(runtime,purpose):
    from task_service import TaskService
    service=TaskService(runtime.bridge.store.directory.parent.parent)
    receipt=service.consume_recovery_authorization(runtime._state()['task_id'],runtime,purpose)
    require(receipt is None or receipt['status']=='installed','recovery_authority_inspect_required')
    return receipt


def before_capture(runtime):
    s=runtime._check();row=s.get('t1_recovery')
    if not row or not row.get('failure') or row.get('commit'):return None
    if s['phase']=='reentry_required':return None
    require(s['phase']=='recovering','recovery_uncertain_or_paused_reconcile_only')
    trial=s.get('t1_lifecycle_trial')
    require(trial is not None,'independent_lifecycle_grant_required')
    if not row.get('close') or row['close']['status']!='app_closed_observed':
        return 'recovery_absence_unconfirmed_no_launch'
    stop=trial['authorization']['stop_at']
    if stop=='absence':return 'recovery_trial_stops_at_absence'
    if not row.get('launch'):
        # Original lifecycle persists intent before dispatch; uncertainty is
        # reconciled there and never causes a second launch.
        runtime.launch_t1_recovery()
    if stop=='launch':return 'recovery_trial_stops_at_launch'
    if runtime.event is None:
        s=runtime._check()
        runtime.bind_event(dict(event_id='recovery:'+row['restore_id'],kind='recovery_navigation',
            action_refs=[],turn_id=s['turn_id'],layout_id='alice-t1-jp-16x9-v1',
            scene='recovery_unknown',entities={},identity_generation=s['party_generation'],
            party_generation=s['party_generation'],card_generation=s['card_generation'],
            collector_generation=runtime.generation))
    return None


def arm_before_leaf(runtime,op,frame):
    if op['action']['kind']!='attack':return
    if runtime._check()['handoff']['plan'].get('recovery',{}).get('failed_attempt')=='pause_for_review':return
    old=runtime._check().get('t1_recovery')
    if old and old['attack_id']==op['operation_id']:return
    ensure_authority(runtime,'recovery')
    s=runtime._check();trial=s.get('t1_lifecycle_trial')
    if not trial:return  # Ordinary T1 may stop on failure; no SL entitlement.
    old=s.get('t1_recovery')
    if old and old['attack_id']==op['operation_id']:return
    a=trial['authorization']
    require(a['failure_branch']!='probe','window_probe_not_automatic_attack')
    policy=a.get('local_timing_policy')
    require(policy is not None,'local_recovery_timing_policy_missing_no_card_input')
    # No timeout/default deadline or acceptance flag is synthesized. Original
    # arm validates all exact policy fields and freezes actual observed state.
    runtime.arm_t1_recovery(op['operation_id'],frame,deepcopy(policy))


def consume(runtime,frame):
    s=runtime._check();row=s.get('t1_recovery')
    if not row or row.get('commit'):return None
    if row.get('failure'):
        if frame.get('operation_id')==row['attack_id']:
            from execution_pages import digest
            op=runtime.bridge.get_operation(row['attack_id'])
            require((op.get('native_v2_commit') or {}).get('frame_sha')==digest(frame),'recovery_old_attack_frame_conflict')
            return dict(stage='local_recovery_observation',status='already_recorded',game_input=False)
        if s['phase']=='reentry_required':return None
        require(row.get('launch') and s['phase']=='recovering','recovery_launch_or_reconcile_required')
        runtime.validate_native_source(frame)
        require(frame.get('operation_id')==row['restore_id'],'recovery_operation_changed')
        if frame.get('scene')=='continue_battle':
            op=runtime.bridge.get_operation(row['restore_id'])
            if op['native_steps']:
                return dict(stage='recovery',status='continue_already_dispatched_wait_poststate',game_input=False)
            return dict(stage='recovery_continue',result=runtime.navigate_t1_recovery('continue:'+row['restore_id'],frame))
        require(frame.get('scene') in ('battle_cards','battle_attack_marker'),'recovery_unknown_page_pause')
        result=runtime.commit_t1_recovery(row['restore_id'],frame)
        if result['status']=='restore_effect_committed':
            # Actual reconciled identities, NOT the pre-close entity IDs.
            state=runtime._check();old=runtime.bridge.get_operation(row['attack_id'])['runtime_event']
            event=deepcopy(old);event.update(event_id='restored:'+row['restore_id'],
                entities={m:m for m in frame['party_slots']},scene=frame['scene'],
                identity_generation=state['party_generation'],party_generation=state['party_generation'],
                card_generation=state['card_generation'],collector_generation=runtime.generation)
            with runtime.bridge.store.transaction() as db:
                saved=runtime.bridge.store.state(db)
                saved['t1_recovery']['event_rebind']=dict(status='uncertain',event=deepcopy(event))
                runtime.bridge.store.save(db,saved)
            runtime.bind_event(event)
            with runtime.bridge.store.transaction() as db:
                saved=runtime.bridge.store.state(db);saved['t1_recovery']['event_rebind']['status']='bound'
                runtime.bridge.store.save(db,saved)
            runtime._journal('local_recovery_event_rebound',restore_id=row['restore_id'],frame_id=frame['frame_id'])
        return dict(stage='recovery_commit',result=result)
    op=runtime.bridge.get_operation(row['attack_id'])
    if op['status']!='returned':return None
    conversion=frame.get('result_conversion') or {}
    require(conversion.get('status')!='blocked',
        'local_failure_observation_conversion_blocked:'+','.join(conversion.get('missing',[])))
    results=[]
    for kind,field in (('critical','critical_observation'),('break','completion_observation')):
        if frame.get(field):
            results.append(runtime.feed_t1_recovery(frame,kind))
            if runtime._state()['t1_recovery'].get('failure'):break
    # A partial observation never falls through to a complete-result commit.
    if results:
        if runtime._state()['t1_recovery'].get('failure') or not frame.get('attack_result'):
            return dict(stage='local_recovery_observation',result=results,game_input=False)
        # A complete result still goes through the original effect checker;
        # its binding/critical/Extra/Break gates decide success, not this hint.
    return None
