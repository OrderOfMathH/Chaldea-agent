"""One declared pre-entry player intervention, inside the original review/Store.

Never resolves an uncertain command, declares the old navigation successful,
creates a device, changes the battle attempt or grants control time/input.
"""
from copy import deepcopy
import hashlib,json
from pathlib import Path
from execution_native import require
from execution_pages import digest

KIND='player_support_restore'
STATUS='player_support_restore_verified'
OUTCOME='player_support_restored'
SOURCE='owned_player_support_restoration'
COMMITTED_SUPPORT_CONTRACT='committed_swap_player_support_restore_v1'


def committed_request(request):
    return request.get('registration_kind')==COMMITTED_SUPPORT_CONTRACT


def validate_committed_frame(state,request,frame):
    """Current same-owner capture context; never fill it from the plan/history."""
    event=frame.get('runtime_event') or {}
    require(frame.get('task_binding')==request['task_binding'] and
        all(event.get(k)==state.get(k) for k in ('party_generation','card_generation')) and
        event.get('identity_generation')==state['party_generation'] and
        frame.get('frame_id')!=state['local_execution_receipt']['frame']['frame_id'],
        'current_support_frame_task_or_generation_changed')


def validate_committed_request(bridge,state,entry,request):
    from task_service import TaskService
    from current_support06 import validate
    _,saved,original=validate(TaskService(bridge.store.directory.parent.parent),request)
    require(saved==state and original==entry and entry.get('pending') is None,
        'current_support_original_snapshot_changed')



def initial_preparation(entry):
    """Manual first-entry preparation is bounded by its new owner trial.

    Retain the old recovery clock, which is for failed-battle reentry. No
    counters or deadlines are moved to hide time spent outside a device scope.
    """
    return (entry.get('owned_runtime_required') is True and entry.get('initial_entry') is True and
        entry.get('entry_count')==entry.get('retreat_count')==entry.get('reentry_count')==0 and
        entry.get('phase') in ('support','team','team_preparation','verify_start','support_refresh_confirmation','support_expired','title','settlement','ap_refill','ap_refill_confirm'))


def observation_deadline_rejection(state,entry):
    view=deepcopy(entry);base=(state.get('continuation_checkpoint') or {}).get('verified_checkpoint',{}).get('entry_state') or {}
    receipt=state.get('local_execution_receipt') or {};result=receipt.get('result') or {}
    if result.get('reason')=='support_unknown_navigation_not_authorized':
        policy=state.get('run_support_binding01') or {};selected=state.get('support_policy06') or {}
        outcome=result.get('outcome') or {};frame=(state.get('owned_runtime') or {}).get('last_frame') or {}
        for key in ('vision_list_revision','vision_list_generation','vision_list_event'):
            view[key]=base.get(key)
        return (state.get('continuation_checkpoint',{}).get('outcome')=='title_support_observed' and
            bool(state.get('continuation_parent')) and view==base and initial_preparation(entry) and
            entry.get('phase')=='support' and entry.get('pending') is None and entry.get('last_support') is None and
            entry.get('vision_list_revision')==base.get('vision_list_revision',0)+1 and
            entry.get('vision_list_event')=='run_support_policy_bound' and
            entry.get('vision_list_generation')==outcome.get('list_generation') and
            policy.get('status')=='bound' and policy.get('policy_sha256')==selected.get('sha256') and
            policy.get('old_snapshot')==base.get('contract',{}).get('support_snapshot')==selected.get('snapshot') and
            receipt.get('event')=='local_step_returned' and receipt.get('frame_id')==frame.get('frame_id')==result.get('frame_id') and
            result.get('stage')=='entry_search' and result.get('game_input') is False and
            result.get('navigation_authorized') is False and result.get('proposed_role') in ('support_scroll','refresh_support') and
            outcome.get('status')=='unknown' and outcome.get('selected') is None and
            not (state.get('supervised_trial') or {}).get('used'))
    if entry.get('phase')!='paused' or not base:return False
    view.update(phase=base.get('phase'),last_ms=base.get('last_ms'))
    reason=result.get('result',{}).get('reason')
    if reason=='selected_support_not_verified':
        frame=(state.get('owned_runtime') or {}).get('last_frame') or {}
        if (not frame.get('frame_id') or receipt.get('frame_id')!=frame['frame_id'] or
                entry.get('seen_frames')!=(base.get('seen_frames',[])+[frame['frame_id']])[-1000:] or
                entry.get('last_frame_ms')!=frame.get('capture_started',{}).get('now_ms')):return False
        view.update(last_frame_ms=base.get('last_frame_ms'),seen_frames=deepcopy(base.get('seen_frames')))
    cp=state['continuation_checkpoint']
    original_team=(bool(state.get('continuation_parent')) and view==base and base.get('phase')=='team' and
        base.get('pending') is None and initial_preparation(base) and cp.get('outcome')=='team_preparation_verified' and
        (cp.get('original_pending') or {}).get('kind')=='team_return_master_equipment')
    return ((restored_checkpoint(state,view) or original_team) and result.get('stage')=='entry' and
        reason in ('reentry_deadline','selected_support_not_verified') and
        result.get('result',{}).get('action') is None and entry.get('pending') is None and
        not (state.get('supervised_trial') or {}).get('used'))


def restored_checkpoint(state,entry):
    checkpoint=state.get('continuation_checkpoint') or {}
    return (bool(state.get('continuation_parent')) and checkpoint.get('outcome')==OUTCOME and
        checkpoint.get('verified_checkpoint',{}).get('entry_state')==entry and
        entry.get('phase')=='support' and entry.get('pending') is None and entry.get('last_support') is None and
        state.get('cursor')==0 and state.get('used_actions')==[] and not state.get('pending_operation'))


def team_projection_rejection(state,entry):
    """Exact original verified Team checkpoint, before a ticket was created."""
    cp=state.get('continuation_checkpoint') or {};receipt=state.get('local_execution_receipt') or {}
    initial=(cp.get('outcome')=='support_selected_team_verified' and
        receipt.get('event')=='team_preparation_scope_installed' and
        receipt.get('role') in ('team_change_formation','team_open_master_equipment'))
    returned=(cp.get('outcome')=='team_preparation_verified' and
        (cp.get('original_pending') or {}).get('kind')=='team_return_master_equipment' and
        receipt.get('event')=='local_frame_consumed')
    return (bool(state.get('continuation_parent')) and (initial or returned) and
        cp.get('verified_checkpoint',{}).get('entry_state')==entry and entry.get('phase')=='team' and
        entry.get('pending') is None and bool(entry.get('last_support')) and
        (state.get('supervised_trial') or {}).get('used')==0)


def entered_reader_setup_rejection(state,entry):
    """A verified Team/enter child rejected while loading readers, before capture."""
    from execution_entry_reconcile import completed_enter_proof
    checkpoint=state.get('continuation_checkpoint') or {}
    team=(bool(state.get('continuation_parent')) and checkpoint.get('outcome')=='support_selected_team_verified' and
        entry.get('phase')=='team' and entry.get('pending') is None)
    return ((bool(completed_enter_proof(state,entry)) or team) and
        state['continuation_checkpoint']['verified_checkpoint']['entry_state']==entry and
        not state.get('supervised_trial') and not state.get('t1_lifecycle_trial') and
        not state.get('local_execution_receipt') and not state.get('pending_operation') and
        not state['owned_runtime'].get('last_frame') and not state['owned_runtime'].get('requests'))


def entered_publication_rejection(state,entry):
    """The first entered frame failed publication or freshness before any leaf."""
    from execution_entry_reconcile import completed_enter_proof
    owned=state.get('owned_runtime') or {};frame=owned.get('last_frame') or {}
    receipt=state.get('local_execution_receipt') or {};trial=state.get('supervised_trial') or {}
    team=(bool(state.get('continuation_parent')) and (state.get('continuation_checkpoint') or {}).get('outcome')=='support_selected_team_verified' and
        entry.get('phase')=='team' and entry.get('pending') is None)
    return ((bool(completed_enter_proof(state,entry)) or team) and
        state['continuation_checkpoint']['verified_checkpoint']['entry_state']==entry and
        not state.get('pending_operation') and not owned.get('pending') and
        trial.get('used')==0 and not trial.get('leaves') and not trial.get('requests') and
        receipt.get('event')=='local_frame_consumed' and bool(frame.get('frame_id')) and
        receipt.get('frame_id')==frame['frame_id'] and receipt.get('capture_started')==frame.get('capture_started'))


def unissued_support_ticket(state,entry):
    base=(state.get('continuation_checkpoint') or {}).get('verified_checkpoint',{}).get('entry_state') or {}
    action=entry.get('pending') or {};chosen=entry.get('last_support') or {}
    return (restored_checkpoint(state,base) and initial_preparation(dict(entry,phase='support')) and
        all(entry.get(k)==base.get(k) for k in ('context','contract','vision_list_generation')) and
        action.get('kind')=='select_support' and action.get('dispatch_state')=='uncertain' and
        action.get('after_scene')=='team_confirmation' and action.get('next_phase')=='team' and
        action.get('target',{}).get('row_id')==chosen.get('row_id') and bool(chosen.get('candidate_id')) and
        action.get('target',{}).get('list_generation')==base.get('vision_list_generation') and
        (state.get('supervised_trial') or {}).get('used')==0 and
        state.get('entry_progress',{}).get('reason')=='dispatch_uncertain_no_retry: reentry_stop_or_expiry_at_native_boundary')


def allow_policy_install(runtime,state):
    """A new explicit bounded declaration over the exact restored checkpoint.

    The old declaration is never renewed and the inherited input counts stay.
    """
    entry=getattr(runtime,'entry_session',None)
    if not entry or not restored_checkpoint(state,entry.state):return False
    from support_debug_scope import snapshot
    require(entry.state['contract']['support_snapshot']==snapshot(state['handoff']['plan']),
        'player_restore_cannot_change_saved_entry_policy')
    require(not state.get('supervised_trial') and not state.get('t1_lifecycle_trial') and
        not state.get('temporary_support_policy') and not state['owned_runtime'].get('pending') and
        not state['owned_runtime'].get('requests') and not state['owned_runtime'].get('last_frame'),
        'player_restore_policy_must_precede_new_owner_work')
    from execution_plan import PlanBridge
    parent=PlanBridge(runtime.bridge.store.directory.parent/state['continuation_parent']['task_id'])
    with parent.store.connect() as db:prior=parent.store.state(db)
    require(all(state[k]==prior[k] for k in ('session_id','plan_sha256','quest_attempt_id','cursor','used_actions',
        'game_actions','native_v2_dispatches','party_generation','card_generation')),
        'player_restore_policy_progress_changed')
    return True


def audit_setup_failure(state,entry,events,store_events):
    """Only this diagnosed pre-capture policy rejection, not an input timeout."""
    team=team_projection_rejection(state,entry)
    entered=entered_reader_setup_rejection(state,entry)
    publication=entered_publication_rejection(state,entry)
    observation=observation_deadline_rejection(state,entry) or team or publication
    if team:
        receipt=state['local_execution_receipt']
        reason=('frame_expired' if receipt['event']=='local_frame_consumed' else
            {'team_change_formation':'current_real_owned_team_preparation_required',
                'team_open_master_equipment':'native_prep_caption_missing_or_ambiguous'}[receipt['role']])
        require(any(r.get('event')=='owner_launch_state' and r.get('state')=='stopped' and
            r.get('reason')==reason for r in store_events),
            'exact_team_native_source_rejection_required')
    require(entered or observation or (restored_checkpoint(state,entry) and not state.get('supervised_trial') and
        not state.get('temporary_support_policy') and not state.get('t1_lifecycle_trial') and
        not state.get('player_entry_declaration') and not state['owned_runtime'].get('last_frame') and
        not state['owned_runtime'].get('requests')),'player_restore_setup_not_pristine')
    require(entered or observation or any(r.get('event')=='owner_launch_state' and r.get('state')=='stopped' and
        r.get('reason')=='temporary_support_must_precede_entry_and_input' for r in store_events),
        'player_restore_exact_setup_rejection_required')
    allowed={'command_requested','command_returned','host_vm_binding_verified','native_capture_leaf_connected',
        'connected','native_capture_leaf_closed','capture_lifecycle_ended','disconnected'}
    if observation:
        allowed.update(('capture_requested','capture_started','capture_published','capture_cost_profile',
            'native_capture_leaf_requested','native_capture_leaf_returned'))
        require(all(sum(e['event']==name for e in events)==1 for name in
            ('capture_requested','capture_started','capture_published','native_capture_leaf_requested','native_capture_leaf_returned')),
            'player_restore_single_complete_read_required')
        requests=state['owned_runtime'].get('requests') or {}
        require(len(requests)==1 and all(r.get('kind')=='capture' and r.get('status')=='returned' for r in requests.values()),
            'player_restore_capture_only_request_required')
    require(all(e['event'] in allowed for e in events) and sum(e['event']=='connected' for e in events)==1 and
        sum(e['event']=='disconnected' for e in events)==1,'player_restore_setup_readonly_journal_required')
    requested=[e['sequence'] for e in events if e['event']=='command_requested']
    returned=[e['sequence'] for e in events if e['event']=='command_returned']
    require(sorted(requested)==list(range(1,len(requested)+1)) and requested and sorted(returned)==sorted(requested),
        'player_restore_setup_incomplete_command_journal')
    forbidden=('trial_leaf_reserved','t1_lifecycle_intent','owned_entry_leaf_dispatching','native_v2_intent','native_v2_step_intent','native_v2_dispatched')
    require(not any(r.get('event') in forbidden or (not observation and r.get('event')=='local_frame_consumed')
        for r in store_events),'player_restore_setup_work_started')
    if publication or entered:
        stopped=[r for r in store_events if r.get('event')=='owner_launch_state' and r.get('state')=='stopped']
        require(stopped and isinstance(stopped[-1].get('reason'),str),'original_first_frame_failure_reason_required')
        return stopped[-1]['reason']


def notice_action(pending):
    return bool(pending and pending.get('kind')=='dismiss_login_bonus' and
        pending.get('dispatch_state')=='awaiting_effect' and pending.get('after_scene')=='home' and
        pending.get('next_phase')=='entry_interrupted' and
        pending.get('target',{}).get('popup_kind')=='friend_points_notice')


def validate_notice_restoration(entry):
    from notice_contract01 import verified_interruption,verified_transition
    require(notice_action(entry.get('pending')) and verified_interruption(entry) and verified_transition(entry) and
        entry.get('interrupted_pending',{}).get('kind')=='repeat_quest' and
        entry.get('current_notice_kind')=='friend_points_notice',
        'player_restore_verified_repeat_notice_required')


def effect_contract(pending):
    if notice_action(pending):return OUTCOME,'support',SOURCE
    require(pending and pending.get('kind')=='main_interlude_list_scroll' and
        pending.get('dispatch_state')=='awaiting_effect' and
        pending.get('next_phase')=='entry_interrupted' and pending.get('after_scene')=='main_interlude_list',
        'player_restore_only_returned_preentry_scroll_supported')
    return OUTCOME,'support',SOURCE


def declaration(db,state,entry,request):
    committed=committed_request(request)
    if not committed:effect_contract(entry.get('pending'))
    if notice_action(entry.get('pending')):validate_notice_restoration(entry)
    require(state['cursor']==0 and state['used_actions']==[] and not state.get('pending_operation') and
        entry.get('initial_entry') is True and entry.get('entry_count')==0 and
        entry.get('retreat_count')==entry.get('reentry_count')==0 and
        entry['phase']==('team_preparation' if committed else 'entry_interrupted'),
        'player_restore_cannot_reset_battle_or_entry')
    rows=[(seq,json.loads(body)) for seq,body in db.execute('SELECT seq,body FROM events ORDER BY seq')]
    declarations=[(seq,row) for seq,row in rows if row.get('event')=='player_scene_restoration_declared']
    requests=[(seq,row) for seq,row in rows if row.get('event')=='entry_effect_reconciliation_requested' and
        row.get('request',{}).get('request_id')==request['request_id']]
    require(declarations and len(requests)==1 and requests[0][1]['request']==request,
        'player_restore_original_declaration_and_request_required')
    seq,row=declarations[-1];d=row.get('declaration') or {}
    require(seq<requests[0][0] and row.get('task_id')==request['parent_task_id'] and
        d.get('source')=='current_user_reply' and d.get('scene_declaration')=='support_list' and
        isinstance(d.get('text'),str) and d['text'].strip() and d.get('visual_verified') is False and
        d.get('old_navigation_effect_inferred') is False and d.get('old_team_confirmation_inferred') is False,
        'player_restore_explicit_support_declaration_required')
    forbidden=('owned_entry_leaf_dispatching','native_v2_dispatched','t1_lifecycle_intent')
    require(not any(n>seq and r.get('event') in forbidden for n,r in rows),
        'player_restore_command_after_declaration_requires_reconciliation')
    result=dict(event_seq=seq,event=deepcopy(row),sha256=digest(row))
    if committed or notice_action(entry.get('pending')):
        require(result==request.get('declaration'),'current_support_declaration_changed')
    return result


def load_reader():
    from owned_task_loop import load_native_support
    _,reader,pins=load_native_support()
    return reader,pins


def pixel_report(reader,frame,plan,entry):
    # No list generation or old candidate is promoted by a scene anchor.
    report=reader.analyze(frame['original_path'],plan,list_generation=None,
        support_snapshot=entry['contract']['support_snapshot'])
    nav=report.get('navigation03') or {};refresh=nav.get('refresh') or {}
    w,h=frame['resolution'];scale=[w/1280,h/720]
    def roi(box):return [v*scale[i%2] for i,v in enumerate(box)] if box else None
    # This exact scene search ROI comes from pinned support_vision.py, not
    # a guessed tap. Independent refresh is required as the second anchor.
    scene_roi=roi([0,75,90,110]) if report.get('scene')=='support_list' else None
    refresh_roi=roi(refresh.get('box')) if refresh.get('present') is True else None
    sha=report['frame_sha256']
    return dict(source_png_sha256=sha,scene=report.get('scene'),support_report=report,
        current_list_generation=None,borrowed_support=None,team_confirmed=False,
        evidence={
            'scene':dict(current_png_sha256=sha,roi=scene_roi,method='fixed03_support_scene_anchor'),
            'restore_anchor':dict(current_png_sha256=sha,roi=refresh_roi,method='fixed03_independent_refresh_anchor')})


def target_checkpoint(original,review):
    target=deepcopy(original)
    revision=original.get('vision_list_revision',0)+1
    generation='entry:'+digest(dict(context=original['context'],review_sha256=review['sha256'],
        kind=KIND,revision=revision))
    target.update(phase='support',pending=None,last_support=None,current_notice_kind=None,
        vision_list_revision=revision,vision_list_generation=generation,vision_list_event=KIND,
        last_frame_ms=review['frame']['capture_started']['now_ms'],last_ms=review['checked']['now_ms'],
        recovery_started_ms=(original['recovery_started_ms'] if committed_request(review['request']) else review['checked']['now_ms']))
    invalidated={}
    for key in ('observed_formation_slots','vision_panels','local_search_requires_poststate','navigation_checkpoint',
                'last_home_navigation','home_checkpoint','selected_support','support_preview','last_notice_transition'):
        if key in target:invalidated[key]=target.pop(key)
    if notice_action(original.get('pending')):
        # Manual navigation supersedes the repeat route. Original receipts
        # remain in this restoration's history, never as active auto-entry.
        for key in ('repeat_support','settlement_navigation_effects','observed_mystic_code',
                    'last_master_equipment','master_equipment_verified'):
            if key in target:invalidated[key]=target.pop(key)
    target['seen_frames']=(target.get('seen_frames',[])+[review['frame']['frame_id']])[-1000:]
    target['player_restore_checkpoint']=dict(review_sha256=review['sha256'],frame_id=review['frame']['frame_id'],
        declaration=deepcopy(review['player_restore_declaration']),old_action=deepcopy(original['pending']),
        interrupted_pending=deepcopy(original.get('interrupted_pending')),old_action_effect_verified=False,
        old_formation_effect_verified=False,old_support_valid=False,old_list_generation=original.get('vision_list_generation'),
        new_list_generation=generation,old_last_support=deepcopy(original.get('last_support')),
        invalidated_fields=invalidated,fresh_team_and_costume_required=True,input_granted=False)
    if committed_request(review['request']):
        target['player_restore_checkpoint']['historical_swap']=dict(
            action=deepcopy(review['request']['historical_action']),
            registered_receipt_sha256=review['request']['historical_registered_receipt_sha256'],
            effect_verified=True,current_formation_valid=False)
    # interrupted_pending and every original committed history remain visible.
    # They are archived facts, not prerequisites to replay after intervention.
    return target


def context_matches(state,original,reconciliation):
    request_id=reconciliation.get('request_id')
    review=state.get('entry_selection_reviews',{}).get(request_id) or {}
    target=reconciliation['verified_checkpoint']['entry_state']
    return (review.get('status')==STATUS and review.get('sha256')==reconciliation['evidence']['review_sha256'] and
        target==target_checkpoint(original,review) and target['context']==original['context'] and
        target.get('last_support') is None and target['contract']==original['contract'] and
        target['vision_list_generation']!=original.get('vision_list_generation') and
        state['cursor']==0 and state['used_actions']==[])


def commit_locked(bridge,db,state,review):
    """Original commit table, immutable parent, no device action or budget reset."""
    from execution_entry_reconcile import original_request
    store=bridge.store;request=original_request(bridge,review['review_id'])
    require(review['sha256']==digest({k:v for k,v in review.items() if k!='sha256'}) and
        review['request']==request and request.get('review_kind')==KIND and review['status']==STATUS,
        'player_restore_review_changed')
    require(store.stop_file.exists() and state['phase']=='stopped' and
        store.stop_file.stat().st_mtime_ns==request['stop_mtime_ns'],'player_restore_new_STOP')
    require(review['task_binding']=={k:state[k] for k in ('session_id','plan_sha256','quest_attempt_id')} and
        review['evidence_kind']==('synthetic_test_double' if state['mode']=='offline_fake_only' else 'supervised_current_pixels'),
        'player_restore_context_or_source_changed')
    path=Path(state['entry_session_path'])/'state.json';raw=path.read_bytes();original=json.loads(raw)
    committed=committed_request(request)
    if committed:
        validate_committed_request(bridge,state,original,request)
        validate_committed_frame(state,request,review['frame'])
    require(hashlib.sha256(raw).hexdigest()==review['entry_sha256'] and
        (original['pending'] is None and review['action']==request['historical_action'] if committed else original['pending']==review['action']),
        'player_restore_original_ticket_changed')
    require(declaration(db,state,original,request)==review['player_restore_declaration'],
        'player_restore_declaration_changed')
    commits=state.setdefault('entry_selection_commits',{});prior=commits.get(review['review_id'])
    if prior:
        require(prior.get('status')=='committed' and prior.get('review_sha256')==review['sha256'],
            'player_restore_commit_conflict')
        return deepcopy(prior)
    target=target_checkpoint(original,review)
    receipt=dict(status='committed',contract='parent_immutable_checkpoint_v2',review_sha256=review['sha256'],
        before_sha256=review['entry_sha256'],after_state=target,after_digest=digest(target),
        old_action_effect_verified=False,player_intervention_recorded=True)
    commits[review['review_id']]=receipt
    frame=review['frame']
    reconciliation=dict(schema='automata-entry-effect-reconciliation01-1',
        **{k:deepcopy(request[k]) for k in ('request_id','action_id','pending_sha256','task_binding','original_pending')},
        outcome=OUTCOME,verified_checkpoint=dict(entry_state=deepcopy(target)),
        evidence=dict(schema='automata-entry-effect-evidence01-1',source=SOURCE,evidence_kind=review['evidence_kind'],
            owner=review['owner'],verifier=review['reader_pins'],review_sha256=review['sha256'],device_binding=frame['binding'],
            selection_frame=review['selection_frame'],frames=[dict(original_path=frame['original_path'],sha256=frame['sha256'],
                frame_id=frame['frame_id'],capture_started=frame['capture_started'],consumer_readable=review['consumer_readable'],
                verified_at=review['checked'])],player_declaration=review['player_restore_declaration'],old_action_effect_verified=False))
    state.setdefault('entry_effect_reconciliations',{})[review['review_id']]=reconciliation
    state['entry_effect_reconciliation']=dict(review_id=review['review_id'],receipt_sha256=digest(receipt),
        action_id=review['action']['action_id'],status='player_support_restored_continuation_required',input_granted=False)
    require(store.stop_file.stat().st_mtime_ns==request['stop_mtime_ns'],'player_restore_STOP_before_commit')
    store.save(db,state);store.event(db,'player_support_restore_checkpoint_committed',review_id=review['review_id'],
        action_id=review['action']['action_id'],old_action_effect_verified=False,old_parent_preserved=True)
    return deepcopy(receipt)
