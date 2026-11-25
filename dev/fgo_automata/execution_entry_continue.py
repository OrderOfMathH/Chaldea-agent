"""Verified entry continuation, preserving the original battle attempt.

06 owns the continuation intent and family registry. This initializer only
copies the reconciled checkpoint into its single chosen target Store. It never
initializes a new battle, copies cost events, removes STOP or creates a device.
"""
from copy import deepcopy
import json
from pathlib import Path
from execution_native import require
from execution_pages import digest
from execution_plan import PlanBridge
from quest_reentry import ReentrySession

COMMITTED_EFFECT_CONTRACT='owned_live_formation_checkpoint_v1'


def start(service,parent_task_id,target_task_id,reconciliation):
    parent=service._bridge(parent_task_id)
    require(isinstance(target_task_id,str) and len(target_task_id)==32 and
        all(c in '0123456789abcdef' for c in target_task_id) and target_task_id!=parent_task_id,'continuation_target_invalid')
    with parent.store.owner(),parent.store.connect() as db:
        state=parent.store.state(db);parent._check_plan(state)
        request_id=reconciliation.get('request_id')
        require(state.get('entry_effect_reconciliations',{}).get(request_id)==reconciliation,'original_committed_entry_receipt_required')
        request=__import__('execution_entry_reconcile').original_request(parent,request_id)
        require(parent.store.stop_file.exists() and state['phase']=='stopped' and
            parent.store.stop_file.stat().st_mtime_ns==request['stop_mtime_ns'],'continuation_parent_STOP_changed')
        require(not state['pending_operation'] and not state['owned_runtime'].get('pending') and
            state['cursor']==request['cursor']==0 and state['used_actions']==request['used_actions']==[] and
            state['retry']==request['retry'],'continuation_cannot_reset_battle_progress')
        review=state['entry_selection_reviews'][request_id]
        restored=reconciliation.get('outcome')=='player_support_restored'
        support_expired=reconciliation.get('outcome')=='quest_entry_support_expired_verified'
        support_closed=reconciliation.get('outcome')=='support_expired_title_verified'
        title_support=reconciliation.get('outcome')=='title_support_observed'
        search_boundary=reconciliation.get('outcome')=='support_search_observed'
        refresh_opened=reconciliation.get('outcome')=='support_refresh_opened_verified'
        refresh_confirmed=reconciliation.get('outcome')=='support_refresh_confirmed_verified'
        interrupted=reconciliation.get('outcome')=='login_interruption_verified'
        notice=reconciliation.get('outcome')=='login_notice_transition_verified'
        home=reconciliation.get('outcome')=='login_notice_home_verified'
        scroll=reconciliation.get('outcome')=='home_scroll_verified'
        from home_navigation01 import NAV_REVIEWS
        nav=next((v for v in NAV_REVIEWS.values() if v['status']==reconciliation.get('outcome')),None)
        require(review['status']==('support_search_verified' if search_boundary else 'title_support_verified' if title_support else 'entry_rejected_verified' if support_expired else 'player_support_restore_verified' if restored else nav['status'] if nav else ('home_scroll_verified' if scroll else ('home_verified' if home else ('notice_transition_verified' if notice else ('interruption_verified' if interrupted else 'effect_verified'))))) and digest({k:v for k,v in review.items() if k!='sha256'})==review['sha256'] and
            reconciliation['evidence']['review_sha256']==review['sha256'],'continuation_review_changed')
        expected_kind='synthetic_test_double' if state['mode']=='offline_fake_only' else 'supervised_current_pixels'
        require(review['evidence_kind']==reconciliation['evidence']['evidence_kind']==expected_kind,'continuation_evidence_domain_changed')
        original=json.loads((Path(state['entry_session_path'])/'state.json').read_text(encoding='utf8'))
        entry=reconciliation['verified_checkpoint']['entry_state']
        from apple_entry_review01 import OUTCOMES,review_contract as apple_contract
        apple_kind=OUTCOMES.get(reconciliation.get('outcome'))
        phase=apple_contract(reconciliation['original_pending'],apple_kind)[1] if apple_kind else 'settlement' if reconciliation.get('outcome')=='settlement_page_changed_verified' else 'support' if reconciliation.get('outcome')=='repeat_support_verified' else 'support_refresh_confirmation' if refresh_opened else 'support' if title_support or search_boundary or refresh_confirmed else 'title' if support_closed else 'support_expired' if support_expired else 'verify_start' if reconciliation.get('outcome')=='quest_entered_start_verified' else 'support' if restored else 'entry_interrupted' if interrupted or notice or home or scroll or nav else ('team_preparation' if reconciliation['original_pending']['kind'] in ('team_change_formation','team_open_master_equipment','team_swap_slots') else 'team')
        require(entry['phase']==phase and not entry['pending'],'continuation_verified_team_checkpoint_required')
        from execution_entry_reconcile import checkpoint_context_matches
        require(checkpoint_context_matches(state,original,reconciliation) and
            all(original[k]==entry[k] for k in (('contract',) if restored or support_closed or title_support else ('contract','last_support'))),'continuation_entry_identity_changed')
        commit=state['entry_selection_commits'][request_id]
        if commit.get('contract')==COMMITTED_EFFECT_CONTRACT:
            from execution_entry_live import validate_registered
            proof=validate_registered(parent,state,original,review,commit,reconciliation)
            require(request.get('registration_kind')==COMMITTED_EFFECT_CONTRACT and
                proof['action']['kind']=='team_swap_slots' and original==entry and
                request.get('entry_sha256')==proof['entry_sha256'] and
                request.get('effect_receipt_sha256')==proof['effect_receipt_sha256'] and
                request.get('historical_audit_sha256')==digest(proof),
                'committed_formation_continuation_request_changed')
        elif commit.get('contract')=='parent_immutable_checkpoint_v2':
            require(original['pending']==request['original_pending'] and
                __import__('hashlib').sha256((Path(state['entry_session_path'])/'state.json').read_bytes()).hexdigest()==commit['before_sha256'],
                'continuation_parent_entry_changed')
        else:
            require(commit['status']=='committed' and digest(original)==commit['after_digest'] and original==entry,
                'legacy_applied_checkpoint_changed')
        provenance=dict(task_id=parent_task_id,action_id=reconciliation['action_id'],reconciliation_request_id=request_id,
            receipt_sha256=digest(reconciliation))
        return _write_target(service,parent_task_id,target_task_id,state,entry,reconciliation,provenance,digest(reconciliation))


def start_unissued(service,parent_task_id,target_task_id,review):
    """Resume only a proven unissued preparation preview; never replay input."""
    import hashlib
    from execution_entry import review_unissued_entry
    parent=service._bridge(parent_task_id)
    require(isinstance(target_task_id,str) and len(target_task_id)==32 and
        all(c in '0123456789abcdef' for c in target_task_id) and target_task_id!=parent_task_id,'continuation_target_invalid')
    with parent.store.owner():
        # Re-evaluate the complete original journal, not caller booleans. The
        # review remains in the stopped parent and does not clear its ticket.
        require(review_unissued_entry(parent,parent.store.directory/'owner01',review['authorization_ref'])==review,
            'unissued_review_changed')
        with parent.store.connect() as db:
            state=parent.store.state(db);parent._check_plan(state)
            connect_only=review['kind']=='owner_connect_failed_before_binding'
            setup_only=review['kind'] in ('player_restore_setup_rejected_before_capture','entry_projection_rejected_before_ticket')
            stop_stamp=parent.store.stop_file.stat().st_mtime_ns if parent.store.stop_file.exists() else None
            require(stop_stamp==review['stop_mtime_ns'] and state['phase']==('paused' if connect_only else 'stopped') and
                state.get('unissued_entry_review')==review,'unissued_parent_STOP_or_review_changed')
            pending=review['entry_action']
            from home_navigation01 import unissued_home_ticket
            require((pending is None if connect_only or setup_only else review.get('support_preview_discarded') is True or pending['kind'] in ('team_change_formation','team_open_master_equipment','team_return_master_equipment','team_swap_slots','team_confirm_formation') or unissued_home_ticket(pending,review.get('reason'))) and
                review['input_dispatched'] is False and review['pending_ticket_preserved'] is True and
                review['budget_refunded'] is False and (not state.get('owned_runtime') if connect_only else
                    (state.get('supervised_trial') or {}).get('used',0)==(review['reserved_precommand_proof'].get('total_reservations',1) if review.get('reserved_precommand_proof') else 0)),
                'unissued_team_preleaf_proof_required')
            raw=(Path(state['entry_session_path'])/'state.json').read_bytes()
            require(hashlib.sha256(raw).hexdigest()==review['entry_state_sha256'] and json.loads(raw)['pending']==pending,
                'unissued_parent_ticket_changed')
            checkpoint=review['support_precommand_checkpoint'] if review.get('support_precommand_checkpoint') else state['continuation_checkpoint']
            require(digest(checkpoint)==review['checkpoint_sha256'] and
                checkpoint['verified_checkpoint']==review['verified_checkpoint'],'unissued_verified_checkpoint_changed')
            entry=deepcopy(checkpoint['verified_checkpoint']['entry_state'])
            provenance=dict(task_id=parent_task_id,action_id=review['action_id'],
                reconciliation_request_id='unissued:'+digest(review),receipt_sha256=digest(review))
            return _write_target(service,parent_task_id,target_task_id,state,entry,checkpoint,provenance,digest(review))


def _write_target(service,parent_task_id,target_task_id,state,entry,checkpoint,provenance,proof_sha256):
    target=PlanBridge(service.directory/target_task_id,**({'clock':service.clock} if service.clock else {}))
    with target.store.owner(),target.store.transaction() as out:
        old=out.execute('SELECT body FROM state WHERE id=1').fetchone()
        if old:
            prior=json.loads(old[0])
            require(prior.get('continuation_parent')==provenance,'continuation_target_already_exists')
            return deepcopy(prior['entry_continuation_receipt'])
        require(not target.store.stop_file.exists(),'continuation_target_STOP')
        child=deepcopy(state)
        # Immutable parent retains all journals and authorization history.
        # No stale observation, owner, grant or pending operation is carried.
        for key in ('owned_runtime','supervised_trial','t1_lifecycle_trial','native_v2_active','native_v2_registry',
                    'entry_selection_reviews','entry_selection_commits','entry_effect_reconciliations',
                    'entry_effect_reconciliation','entry_readonly_poststates','local_execution_receipt',
                    'entry_trial_envelope06','entry_trial_transfer06',
                    'temporary_support_policy','support_policy06','run_support_binding01','player_entry_declaration','unissued_entry_review'):
            child.pop(key,None)
        for key in ('observation','native_v2_observation','card_snapshot','native_v2_snapshot','collector_binding',
                    'collector_watermark','frame_id','captured_at','pending_operation'):
            child[key]=None
        if checkpoint.get('outcome') in ('player_support_restored','title_support_observed','support_search_observed','support_refresh_confirmed_verified'):
            child['entity_bindings']=None
            child['player_restore_requires_current_team']=True
            child.pop('native_v2_initial_card_gate',None)
        folder=target.store.directory/('entry-'+state['quest_attempt_id'])
        folder.mkdir(exist_ok=True)
        if (folder/'state.json').exists():
            require(json.loads((folder/'state.json').read_text(encoding='utf8'))==entry,'continuation_entry_file_conflict')
        else:ReentrySession(folder,entry).save()
        receipt=dict(schema='automata-entry-continuation01-1',task_id=target_task_id,parent_task_id=parent_task_id,
            quest_attempt_id=state['quest_attempt_id'],cursor=state['cursor'],used_actions=deepcopy(state['used_actions']),
            reconciliation_sha256=proof_sha256,input_granted=False,requires_current_owner_revalidation=True)
        child.update(task_id=target_task_id,continuation_parent=provenance,entry_continuation_receipt=receipt,
            continuation_checkpoint=deepcopy(checkpoint),entry_session_path=str(folder),phase='entry',
            reason='verified_selection_continuation_requires_current_owner',pause_requested=False,state_version=state['state_version']+1)
        child['entry_progress']=ReentrySession(folder,entry).view('verified_selection_new_owner_required')
        # Scope TTL remains unchanged. Renewals require the policy owner's
        # explicit contract; continuation cannot silently extend a grant.
        target.store.save(out,child)
        target.store.event(out,'entry_checkpoint_continued',provenance=provenance,receipt=receipt,
            parent_STOP_preserved=True,cost_events_copied=False)
        return deepcopy(receipt)



def review_existing_child_support(service,request_id,session,*,fixture_reader=None):
    """Original owner already connected under the charged S0 window/host lock.

    No new owner, no input, no continuation initialization. Caller disconnects
    and settles the same window in finally; lost replies only inspect.
    """
    service.claim_child_support_observation(request_id,session)
    if fixture_reader is None:
        from execution_player_restore import load_reader
        load_reader()  # Original fixed reader warm-up BEFORE the single capture.
    intent=service.begin_child_support_capture(request_id,session)
    frame=session.capture()
    frame.update(deepcopy(intent['context']),owner=deepcopy(session.lease.owner),
        device_session_id=session.session_id,consumer_readable=session.clock())
    session.last_frame=deepcopy(frame)
    service.review_child_support_observation(request_id,session,frame,fixture_reader=fixture_reader)
    receipt=service.commit_child_support_observation(request_id,session)
    session.s0_support_request_id=request_id
    return receipt


def attach_entry(runtime,state,*,s0_service=None):
    """Attach the saved ReentrySession only after the new DeviceSession guard."""
    if state.get('unstarted_settlement') and state.get('continuation_parent',{}).get('kind')=='unstarted_settlement':
        from execution_unstarted_settlement import attach
        return attach(runtime,state)
    checkpoint=state['continuation_checkpoint'];expected=checkpoint['evidence']['device_binding']
    from execution_entry_reconcile import DEVICE_KEYS
    session=runtime.session
    if checkpoint.get('outcome')=='player_support_restored' and state.get('phase')=='paused':
        from task_service import TaskService
        root=runtime.bridge.store.directory.parent.parent
        service=s0_service if s0_service is not None else TaskService(root)
        require(service.directory==root,'child_support_service_root_changed')
        ident=getattr(session,'s0_support_request_id',None)
        require(ident is not None,'current_child_support_receipt_required_before_attach')
        current=service.consume_child_support_checkpoint(ident,session)
        require(current['historical_checkpoint_sha256']==digest(checkpoint),'child_support_history_changed')
        runtime.entry_session=ReentrySession(Path(state['entry_session_path']),current['entry_state'])
        return
    require(all(session.binding[k]==expected[k] for k in DEVICE_KEYS),'continuation_device_changed')
    now=session.clock();prior=checkpoint['evidence']['frames'][-1]['verified_at']
    from execution_timing import CLOCK
    require(all(now[k]==prior[k] for k in CLOCK),'continuation_host_boot_or_clock_changed')
    folder=Path(state['entry_session_path']);entry=json.loads((folder/'state.json').read_text(encoding='utf8'))
    require(entry==checkpoint['verified_checkpoint']['entry_state'] and not entry['pending'],'continuation_entry_checkpoint_changed')
    runtime.entry_session=ReentrySession(folder,entry)
