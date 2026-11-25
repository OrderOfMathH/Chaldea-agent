"""Original ReentrySession attached to the task's single OwnedRuntime.

Navigation remains evidence driven. No coordinate table, device or new cursor.
"""
from copy import deepcopy
from repeat_entry01 import is_entry,is_repeat_select,repeat_source,previous_party
from execution_native import require
from quest_reentry import ReentrySession
from reentry_native import ReentryNativeAdapter
from execution_pages import digest


def declare(runtime, declaration):
    """Player-selected first entry, distinct from observed quest identity.

    Records a permission change without changing a frozen plan, input trial,
    engineering budget, existing attempt or visual acceptance registry.
    Apple permission is retained even while its visual/control leaves are absent.
    """
    with runtime.session.mutex, runtime.bridge.store.transaction() as db:
        s=runtime._check();d=deepcopy(declaration)
        keys={'schema','task_binding','authorization_ref','operator','quest_label','entry_mode','region','allow_apples'}
        require(isinstance(d,dict) and set(d)==keys and d['schema']=='automata-player-entry-declaration-1',
            'entry_declaration_schema_required')
        require(d['task_binding']==runtime.task_binding,'entry_declaration_task_changed')
        require(all(isinstance(d[k],str) and d[k].strip() for k in ('authorization_ref','operator','quest_label')),
            'explicit_player_entry_declaration_required')
        require(d['entry_mode']=='player_selected_initial' and d['region']=='JP' and type(d['allow_apples']) is bool,
            'entry_declaration_policy_invalid')
        require(s['cursor']==0 and not s['used_actions'] and not s['pending_operation'] and
            s['phase'] in ('awaiting_observation','regular','entry'),'entry_declaration_cannot_reset_progress')
        prior=s.get('player_entry_declaration')
        if prior:
            require(prior['declaration']==d,'entry_declaration_immutable');return deepcopy(prior)
        row=dict(declaration=d,sha256=digest(d),clock=runtime.session.clock(),
            quest_identity_visually_verified=False,production_accepted=False,
            apple_execution_status='unsupported_current_visual_and_refill_leaves',
            quartz_allowed=False,command_spells_allowed=False,budget_changed=False)
        s['player_entry_declaration']=row;runtime.bridge.store.save(db,s)
        runtime.bridge.store.event(db,'player_entry_declared',declaration=row)
        return deepcopy(row)


def advance_vision_generation(entry, event):
    """Invalidate row observations at an entry navigation boundary, never a frame ID."""
    revision=entry.state.get('vision_list_revision',0)+1
    entry.state['vision_list_revision']=revision
    entry.state['vision_list_generation']='entry:'+digest(dict(context=entry.state['context'],
        directory=str(entry.directory) if hasattr(entry,'directory') else entry.state.get('created_ms'),revision=revision))
    entry.state['vision_list_event']=event
    entry.save()


def vision_generation(runtime):
    entry=getattr(runtime,'entry_session',None)
    if entry is None:return None
    context=entry.state.get('context',{})
    binding=runtime.task_binding
    if context.get('run_id')!=binding.get('session_id') or context.get('quest_attempt_id')!=binding.get('quest_attempt_id'):
        raise ValueError('entry_vision_context_mismatch')
    return entry.state.get('vision_list_generation')


def note_vision_panels(runtime, generation, panels):
    """Pixel-observed panel change invalidates the old row even without a dispatched leaf."""
    entry=getattr(runtime,'entry_session',None)
    if entry is None or generation is None:return
    previous=entry.state.get('vision_panels')
    if previous and previous['generation']==generation and previous['panels']!=panels:
        advance_vision_generation(entry,'observed_skill_panel_change')
        entry.state.pop('vision_panels',None);entry.save()
        raise ValueError('entry_panel_changed_fresh_observation_required')
    entry.state['vision_panels']=dict(generation=generation,panels=deepcopy(panels));entry.save()


def navigation_frame(runtime, frame):
    runtime.validate_native_source(frame)
    from native_observation import binding_from_state
    s=runtime._state()
    expected=binding_from_state(s)
    if frame['binding']!=expected:
        runtime._journal('entry_binding_mismatch',frame_id=frame.get('frame_id'),
            differences={k:dict(observed=frame['binding'].get(k),expected=expected.get(k))
                for k in set(expected)|set(frame['binding']) if frame['binding'].get(k)!=expected.get(k)})
        require(False,'entry_current_binding_required')
    f=deepcopy(frame)
    if f.get('scene') in ('home','main_interlude_list'):
        from home_navigation01 import PURPOSES,verified_page_checkpoint
        require(verified_page_checkpoint(runtime.entry_session.state,f['scene']) and f.get('purpose') in PURPOSES.values(),
            'home_original_checkpoint_required')
        f['quest_identity']=runtime.entry_session.state['contract']['settings']['quest_identity']
        f['quest_identity_source']=dict(kind='original_route_reference_only',visual_verified=False)
    if f.get('scene')=='login_bonus_popup':
        from notice_contract01 import KINDS,PURPOSES,verified_interruption
        kind=runtime.entry_session.state.get('current_notice_kind','cumulative_login_bonus')
        require(kind in KINDS and f.get('popup_kind')==kind and f.get('purpose')==PURPOSES[kind] and
            verified_interruption(runtime.entry_session.state),
            'login_notice_interruption_checkpoint_required')
        f['quest_identity']=runtime.entry_session.state['contract']['settings']['quest_identity']
        f['quest_identity_source']=dict(kind='original_route_reference_only',visual_verified=False)
    declaration=s.get('player_entry_declaration')
    entry=getattr(runtime,'entry_session',None)
    if runtime.mode=='production' and f.get('scene')=='team_confirmation' and entry and entry.state.get('initial_entry') is True:
        from alice_owner_install import PLAN_ID
        plan=s['handoff']['plan']
        if plan['plan_id']==PLAN_ID:
            # Team's native projection can already contain the plan label. Attribute
            # the first route to the original player's declaration in that case too.
            expected=plan['quest_reentry']['quest_identity']
            record=(declaration or {}).get('declaration') or {}
            require(record.get('task_binding')==runtime.task_binding and record.get('entry_mode')=='player_selected_initial'
                    and record.get('region')=='JP' and record.get('quest_label')==expected and record.get('authorization_ref')
                    and declaration.get('sha256')==digest(record),'alice_original_player_route_required')
            alias=dict(kind='player_selected_initial_entry',declaration_sha256=declaration['sha256'],visual_verified=False)
            require(f.get('quest_identity') in (None,expected) and f.get('quest_identity_source') in (
                None,alias,dict(kind='original_route_reference_only',visual_verified=False)),
                'alice_team_route_origin_changed')
            f.update(quest_identity=expected,quest_identity_source=alias)
    if (declaration and
            declaration['declaration']['task_binding']==runtime.task_binding and
            f.get('scene') in ('support_list','support_details','support_refresh_confirmation','support_selection_expired','title_screen','team_confirmation','team_master_equipment_details','ap_refill','ap_refill_confirm','battle_result') and
            (entry is None or entry.state.get('initial_entry') is True)):
        # Semantic route alias only, never a quest-name pixel observation.
        alias=dict(kind='player_selected_initial_entry',
            declaration_sha256=declaration['sha256'],visual_verified=False)
        if f.get('quest_identity') is None:
            f['quest_identity']=s['handoff']['plan']['quest_reentry']['quest_identity']
            f['quest_identity_source']=deepcopy(alias)
        if f.get('region') is None:
            f['region']=declaration['declaration']['region']
            f['region_source']=deepcopy(alias)
    if (runtime.mode=='production' and getattr(runtime,'entry_session',None) and f.get('scene') in ('support_list','support_details') and
            (runtime.entry_session.state.get('pending') or {}).get('kind')!='confirm_apple'):
        generation=vision_generation(runtime)
        require(generation is not None and f.get('list_generation')==generation,'entry_current_list_generation_required')
    f.update(source='verified_adapter' if runtime.mode=='production' else 'manual_annotation',
        native_evidence_kind='supervised_owned' if runtime.mode=='production' else 'synthetic_test_double',
        run_id=s['session_id'],quest_attempt_id=s['quest_attempt_id'],identity_generation=s['party_generation'],
        plan_sha256=s['plan_sha256'],captured_ms=frame['clock']['captured_ms'])
    require(f['resolution']==f['owned_frame']['resolution']==runtime.session.resolution,
        'entry_owned_geometry_changed')
    # The runner exists before the first capture (its initial geometry is 1x1).
    # Bind only the current guarded frame's actual grid, never a UI coordinate
    # guess or a caller-selected scale. Input still repeats the full guard.
    runtime.runner.transport.resolution=list(f['resolution'])
    # Party/AP/controls remain observations. Only the explicitly selected first
    # quest may use a declaration alias. Automatic reentry still needs an anchor.
    if f.get('scene')=='team_confirmation' or (f.get('scene')=='support_list' and getattr(runtime,'entry_session',None) and repeat_source(runtime.entry_session.state)):
        from execution_trial import normal_entry_authority
        from recovery_auth06 import select as recovery_select
        permission=normal_entry_authority(runtime,(recovery_select(runtime,'enter_quest') or {}).get('authorization',{}))
        # This is registry permission, explicitly separate from AP pixels.
        f.pop('normal_entry_permission',None)
        if permission:f['normal_entry_permission']=dict(authorization_id=permission['authorization_id'],existing_ap_only=True)
        if f.get('scene')=='support_list':
            f['repeat_entry']=previous_party(runtime.bridge,runtime.entry_session.state)
            runtime.entry_session.state['observed_mystic_code']=deepcopy(f['repeat_entry']['mystic_code'])
    if runtime.mode=='production':runtime._pin_native(f)
    return f


def review_unissued_entry(bridge, owner_directory, authorization_ref):
    """Offline adjudication of a stopped pre-leaf rejection, not an input retry.

    Preserve the old pending ticket/STOP and every budget. Only a later explicit
    generation may start afresh. A possible native command or timeout blocks.
    A reserved HOME leaf has one narrow exception: complete original journals
    prove the final freshness check failed before any command request; its
    reservation and conservative counters remain charged in the parent.
    """
    import json,hashlib
    from pathlib import Path
    from device_session import binding_script
    import re
    require(isinstance(authorization_ref,str) and authorization_ref.strip(),'explicit_reconciliation_ref_required')
    store=bridge.store
    with store.transaction() as db:
        s=store.state(db)
        bridge._sync_stop(db,s)
        connect_only=(not store.stop_file.exists() and s['phase']=='paused' and
            s.get('reason')=='pause_at_boundary' and not s.get('owned_runtime'))
        require(connect_only or (store.stop_file.exists() and s['phase']=='stopped'),'stopped_task_required')
        require(not s.get('pending_operation') and not s.get('owned_runtime',{}).get('pending'), 'operation_reconciliation_required')
        path=Path(s['entry_session_path'])/'state.json';raw=path.read_bytes();entry=json.loads(raw)
        action=entry['pending']
        from execution_player_restore import restored_checkpoint,audit_setup_failure,observation_deadline_rejection,unissued_support_ticket,team_projection_rejection,entered_reader_setup_rejection,entered_publication_rejection
        team_setup=not connect_only and (team_projection_rejection(s,entry) or entered_reader_setup_rejection(s,entry) or entered_publication_rejection(s,entry))
        from execution_entry_reconcile import completed_enter_proof
        entered_connect=connect_only and bool(completed_enter_proof(s,entry))
        setup_only=(not connect_only and action is None and (restored_checkpoint(s,entry) or observation_deadline_rejection(s,entry) or team_setup))
        support_unissued=unissued_support_ticket(s,entry)
        from home_navigation01 import unissued_home_ticket,verified_page_checkpoint,SCENES
        home_unissued=unissued_home_ticket(action,s.get('entry_progress',{}).get('reason'))
        from execution_support_precommand import eligible as support_precommand_eligible
        support_precommand=support_precommand_eligible(s,entry)
        reserved_precommand=support_precommand or (home_unissued and s.get('entry_progress',{}).get('reason')=='dispatch_uncertain_no_retry: input_uncertain_reconcile_required')
        require(setup_only or (connect_only and action is None and (entry['phase'] in ('team','team_preparation') or entered_connect) and s.get('continuation_parent')) or
            (not connect_only and action and (action['dispatch_state']=='uncertain' or home_unissued)),'uncertain_entry_ticket_required')
        journal=Path(owner_directory)/'events.jsonl';data=journal.read_bytes()
        events=[json.loads(line) for line in data.splitlines()]
        require(events and events[-1]['event']=='disconnected','owner_disconnect_required')
        owner_id=events[0].get('session_id') if connect_only else s['owned_runtime']['owner']['device_session_id']
        require(owner_id and all(e.get('session_id')==owner_id for e in events),
            'unissued_owner_journal_changed')
        setup_failure_reason=audit_setup_failure(s,entry,events,[json.loads(row[0]) for row in db.execute('SELECT body FROM events')]) if setup_only else None
        boundary_proof=None
        if support_precommand:
            from execution_support_precommand import audit
            boundary_proof,support_checkpoint=audit(s,entry,events,
                [json.loads(row[0]) for row in db.execute('SELECT body FROM events')])
        elif reserved_precommand:
            from home_navigation01 import audit_reserved_precommand
            boundary_proof=audit_reserved_precommand(s,action,events,
                [json.loads(row[0]) for row in db.execute('SELECT body FROM events')])
        if connect_only:
            allowed_events={'command_requested','command_returned','command_timeout','connect_failed','capture_lifecycle_ended','disconnected'}
            require(all(e['event'] in allowed_events for e in events) and
                sum(e['event']=='connect_failed' for e in events)==1 and
                not s.get('supervised_trial') and not s.get('t1_lifecycle_trial'), 'unissued_connect_only_required')
            requested=[e['sequence'] for e in events if e['event']=='command_requested']
            returned=[e['sequence'] for e in events if e['event'] in ('command_returned','command_timeout')]
            require(requested==list(range(1,len(requested)+1)) and requested and sorted(returned)==requested,
                'unissued_complete_connect_journal_required')
            require(not any(json.loads(row[0]).get('event') in ('trial_leaf_reserved','t1_lifecycle_intent')
                for row in db.execute('SELECT body FROM events')), 'reserved_input_requires_reconciliation')
        require(reserved_precommand or not any(e['event'].startswith('input_') and e['event'] not in ('input_pre_guard_completed','input_intent') for e in events),
            'input_boundary_requires_effect_reconciliation')
        baseline_actions=0;baseline_dispatches=0
        lineage=s.get('continuation_parent')
        if lineage:
            from execution_plan import PlanBridge
            parent_path=store.directory.parent/lineage['task_id']
            require(parent_path.is_dir() and parent_path.parent==store.directory.parent,'continuation_parent_path_invalid')
            parent=PlanBridge(parent_path)
            with parent.store.connect() as parent_db:ancestor=parent.store.state(parent_db)
            require(all(s[k]==ancestor[k] for k in ('session_id','plan_sha256','quest_attempt_id','cursor','used_actions')),
                'unissued_continuation_progress_changed')
            baseline_actions=ancestor.get('game_actions',0);baseline_dispatches=ancestor.get('native_v2_dispatches',0)
        require(s.get('game_actions',0)==baseline_actions+(boundary_proof or {}).get('game_counter_delta',0) and
            s.get('native_v2_dispatches',0)==baseline_dispatches+(boundary_proof or {}).get('native_counter_delta',0) and
            s.get('supervised_trial',{}).get('used',0)==((boundary_proof or {}).get('total_reservations',1) if reserved_precommand else 0),'reserved_input_requires_reconciliation')
        reason=setup_failure_reason if setup_failure_reason is not None else s.get('entry_progress',{}).get('reason')
        return_binding_rejected=(action and action['kind']=='team_return_master_equipment' and
            reason=='dispatch_uncertain_no_retry: reentry_frame_binding_changed')
        require(setup_only or connect_only or home_unissued or support_precommand or return_binding_rejected or reason in ('dispatch_uncertain_no_retry: input_geometry_mismatch',
            'dispatch_uncertain_no_retry: reentry_stop_or_expiry_at_native_boundary'),'exact_preleaf_rejection_required')
        for e in events:
            if e['event']!='command_requested':continue
            a=e['argv'];tail=a[1:]
            allowed=tail==['info','-v','all'] or (len(tail)==5 and tail[:2]==['adb','--vmindex'] and tail[2].isdigit() and
                tail[3]=='--cmd' and tail[4] in ('shell cat /proc/sys/kernel/random/boot_id','shell -n -T cat /proc/sys/kernel/random/boot_id',
                    'exec-out cat /proc/sys/kernel/random/boot_id'))
            allowed=allowed or (len(tail)==2 and tail[0]=='connect' and tail[1].startswith('127.0.0.1:'))
            if len(tail)>=3 and tail[:1]==['-s'] and tail[1].startswith('127.0.0.1:'):
                leaf=tail[2:]
                allowed=allowed or leaf in (['get-state'],['shell','am','get-current-user'],['shell','pm','list','packages','--user','0','com.aniplex.fategrandorder'])
                allowed=allowed or leaf in (['shell','cat','/proc/sys/kernel/random/boot_id'],['shell','dumpsys','activity','activities'],
                    ['shell','dumpsys','display'],['shell','ps','-A','-o','PID,NAME'])
                allowed=allowed or (len(leaf)==4 and leaf[:3]==['exec-out','screencap','-d'] and leaf[3].isdigit())
                allowed=allowed or (len(leaf)==5 and leaf[:4]==['exec-out','screencap','-p','-d'] and leaf[4].isdigit())
                if len(leaf)==4 and leaf[:3]==['exec-out','sh','-c']:
                    nonce=re.search('__AUTOMATA_([0-9a-f]{32})_',leaf[3]);allowed=allowed or bool(nonce and leaf[3]==binding_script(nonce[1]))
                    from owned_raw_capture import gzip_script
                    display=re.search(r'^\{ screencap -d ([0-9]+);',leaf[3])
                    allowed=allowed or bool(display and leaf[3]==gzip_script(int(display[1])))
            allowed=allowed or (support_precommand and e['sequence'] in boundary_proof['prior_returned_input_sequences'])
            require(allowed,'non_readonly_command_requires_reconciliation')
            if connect_only or setup_only:require('screencap' not in ' '.join(a),'unissued_connect_capture_not_allowed')
        review=dict(kind='entry_projection_rejected_before_ticket' if team_setup else 'player_restore_setup_rejected_before_capture' if setup_only else 'owner_connect_failed_before_binding' if connect_only else 'entry_rejected_before_input',reason=reason,action_id=None if connect_only or setup_only else action['action_id'],
            entry_state_sha256=hashlib.sha256(raw).hexdigest(),owner_log_sha256=hashlib.sha256(data).hexdigest(),
            authorization_ref=authorization_ref,input_dispatched=False,pending_ticket_preserved=True,budget_refunded=False)
        review.update(inherited_game_actions=baseline_actions,inherited_native_v2_dispatches=baseline_dispatches,
            current_game_actions=s.get('game_actions',0),current_native_v2_dispatches=s.get('native_v2_dispatches',0),
            continuation_parent=deepcopy(lineage),entry_action=deepcopy(action))
        if boundary_proof:review['reserved_precommand_proof']=boundary_proof
        if support_unissued or support_precommand:review['support_preview_discarded']=True
        if support_precommand:
            review.update(verified_checkpoint=deepcopy(support_checkpoint['verified_checkpoint']),
                support_precommand_checkpoint=deepcopy(support_checkpoint),
                checkpoint_sha256=__import__('execution_pages').digest(support_checkpoint),
                stop_mtime_ns=store.stop_file.stat().st_mtime_ns)
        if lineage and (support_unissued or setup_only or connect_only or home_unissued or action['kind'] in ('team_change_formation','team_open_master_equipment','team_return_master_equipment','team_swap_slots','team_confirm_formation')):
            checkpoint=s.get('continuation_checkpoint') or {}
            verified=checkpoint.get('verified_checkpoint',{}).get('entry_state',{})
            require((restored_checkpoint(s,verified) if support_unissued else restored_checkpoint(s,entry) or observation_deadline_rejection(s,entry) or team_setup if setup_only else verified_page_checkpoint(verified,SCENES[action['kind']]) if home_unissued else verified.get('phase') in ('team','team_preparation') or entered_connect) and
                (not connect_only or verified['phase']==entry['phase']) and verified.get('pending') is None and
                all(verified.get(k)==entry.get(k) for k in (('context','contract') if support_unissued else ('context','contract','last_support'))),
                'unissued_original_team_checkpoint_required')
            review['verified_checkpoint']=deepcopy(checkpoint['verified_checkpoint'])
            review['checkpoint_sha256']=__import__('execution_pages').digest(checkpoint)
            review['stop_mtime_ns']=store.stop_file.stat().st_mtime_ns if store.stop_file.exists() else None
        s['unissued_entry_review']=review;store.save(db,s);store.event(db,'entry_unissued_reviewed',review=review)
        return review


def begin(runtime, frame, initial=False):
    with runtime.session.mutex:
        runtime._check();f=navigation_frame(runtime,frame);s=runtime._state()
        require(not s['pending_operation'],'entry_pending_operation_reconcile_first')
        require(not getattr(runtime,'entry_session',None),'entry_already_attached')
        if initial:
            require(f['scene'] in ('quest_list','support_list','ap_refill','battle_result'),'initial_entry_cannot_exit_battle')
            if f['scene']=='ap_refill':
                from apple_refill01 import bind
                bind(runtime)
            require(s['cursor']==0 and not s['used_actions'] and s['phase'] in ('awaiting_observation','regular'),
                    'initial_entry_cannot_reset_existing_progress')
        else:require(s['phase']=='reentry_required' and s['reason'] in ('local_reentry_required_missing_cards','local_reentry_required_exhausted'),
                     'entry_requires_original_missing_or_exhausted_policy')
        previous_settlement=None
        if initial and f['scene']=='battle_result':
            from settlement_navigation01 import origin
            previous_settlement=origin(runtime)
        context=dict(run_id=s['session_id'],quest_attempt_id=s['quest_attempt_id'],identity_generation=s['party_generation'])
        directory=runtime.bridge.store.directory/('entry-'+s['quest_attempt_id'])
        factory=ReentrySession.create_initial if initial else ReentrySession.create
        args=(s['handoff']['plan'],context,directory,runtime.session.clock()['now_ms'])
        from support_debug_scope import effective
        policy=effective(runtime)
        entry=factory(*args,scene=f['scene'],support_snapshot=policy) if initial else factory(*args,support_snapshot=policy)
        if initial and f.get('quest_identity_source'):
            entry.state['initial_route_declaration']=deepcopy(f['quest_identity_source'])
        if previous_settlement:entry.state['previous_settlement']=previous_settlement
        entry.state['owned_runtime_required']=True;entry.save();runtime.entry_session=entry
        advance_vision_generation(entry,'begin_entry')
        with runtime.bridge.store.transaction() as db:
            s=runtime.bridge.store.state(db);s['entry_session_path']=str(directory)
            s['entry_trigger']=s['reason'];s.update(phase='entry',reason='initial_entry' if initial else 'quest_reentry')
            runtime.bridge.store.save(db,s)
            runtime.bridge.store.event(db,'entry_attached',initial=initial,context=context)
        return entry.view()


def observe(runtime, frame):
    with runtime.session.mutex:
        runtime._check();entry=runtime.entry_session;f=navigation_frame(runtime,frame)
        assert_dispatch_policy(runtime,(entry.state.get('pending') or {}).get('kind'))
        before=deepcopy(entry.state['context'])
        previous=deepcopy(entry.state.get('pending'))
        entry_before=deepcopy(entry.state)
        if previous is None and entry.state.get('phase')=='verify_start':
            from execution_entry_reconcile import completed_enter_proof
            proof=completed_enter_proof(runtime._state(),entry.state)
            if proof:previous=deepcopy(proof['action'])
        handoff=None
        if is_entry(previous) and f.get('scene')=='battle_command':
            from execution_battle_rebind import prepare
            handoff=prepare(runtime,f if runtime.mode=='production' else frame)
        if runtime._state().get('entry_trigger')=='local_reentry_required_exhausted' and entry.state['phase']=='watching':
            from card_rules import RetryCursor
            cur=RetryCursor.__new__(RetryCursor);cur.__dict__.update(runtime._state()['retry'])
            result=entry.observe_exhausted(f,runtime.session.clock()['now_ms'],cur)
        else:result=entry.observe(f,runtime.session.clock()['now_ms'])
        verified_entry=deepcopy(entry.state)
        stop=runtime._state().get('supervised_trial',{}).get('authorization',{}).get('stop_at',{})
        if (stop.get('kind')=='after_effect' and previous and stop.get('action_ref')==previous['kind'] and
                previous['dispatch_state']=='awaiting_effect' and entry.state.get('pending')!=previous and
                result['phase'] not in ('paused','stopped')):
            result=entry.pause('supervised_effect_stop')
        runtime._entry_frame=f
        with runtime.bridge.store.transaction() as db:
            s=runtime.bridge.store.state(db);s['entry_progress']=deepcopy(result)
            if (previous and previous['kind']=='select_support' and
                    previous['dispatch_state']=='awaiting_effect' and verified_entry['phase']=='team' and
                    (verified_entry.get('pending') or {}).get('action_id')!=previous['action_id']):
                # The pending selection is consumed by observe. Retain its
                # verified poststate before equipment navigation needs it again.
                selected=f.get('selected_support') or {};chosen=verified_entry.get('last_support') or {}
                require(selected.get('candidate_id')==chosen.get('candidate_id') and chosen.get('candidate_id') and
                    chosen.get('row_id')==previous['target']['row_id'],'completed_selection_candidate_changed')
                s['entry_selected_team']=dict(task_binding=deepcopy(runtime.task_binding),
                    owner=deepcopy(runtime.session.lease.owner),entry_context=deepcopy(before),
                    contract=deepcopy(verified_entry['contract']),action=deepcopy(previous),
                    native_observation=deepcopy(f))
            if (previous and previous['kind']=='team_confirm_formation' and entry.state.get('pending') is None and
                    entry.state.get('observed_formation_slots')):
                # A verified UI confirmation changes the party, not the battle
                # attempt/cursor. Provisional dragging alone does not commit it.
                applied=s.setdefault('team_formation_commits',{})
                if previous['action_id'] not in applied:
                    s['party_generation']+=1;s['card_generation']+=1
                    applied[previous['action_id']]=dict(frame_id=f['frame_id'],slots=deepcopy(entry.state['observed_formation_slots']),
                        party_generation=s['party_generation'],card_generation=s['card_generation'])
                    for key in ('native_v2_snapshot','card_snapshot','native_v2_observation','entity_bindings','collector_watermark'):
                        s[key]=None
                    runtime.frames.clear();runtime.event=None;runtime.native_publications.clear()
                    # context update is handled separately from a new attempt.
                    entry.state['context']['identity_generation']=s['party_generation'];entry.save()
                    # Preserve the actual verified team checkpoint BEFORE the
                    # mandated after-effect pause. This is a durable receipt,
                    # not permission to clear STOP or initialize another run.
                    verified_entry['context']['identity_generation']=s['party_generation']
                    applied[previous['action_id']].update(action=previous,
                        before_entry_sha256=digest(entry_before),
                        stopped_entry_sha256=digest(entry.state),
                        verified_checkpoint=dict(entry_state=verified_entry),
                        checkpoint_sha256=digest(dict(entry_state=verified_entry)),
                        effect_source=dict(frame_id=f['frame_id'],owned_frame=deepcopy(f['owned_frame']),
                            native_source_evidence=deepcopy(f.get('source_evidence')),
                            formation_report=deepcopy(f.get('formation_report'))),
                        committed_clock=runtime.session.clock(),input_retry_allowed=False)
                    before=deepcopy(entry.state['context'])
                    runtime.bridge.store.event(db,'team_formation_effect_committed',action_id=previous['action_id'],receipt=applied[previous['action_id']])
            if entry.state['context']!=before:
                require(handoff is not None,'battle_entry_handoff_not_prepared')
                s.update(quest_attempt_id=entry.state['context']['quest_attempt_id'],
                    party_generation=entry.state['context']['identity_generation'],card_generation=s['card_generation']+1,
                    cursor=0,retry=None,used_actions=[],native_v2_snapshot=None,card_snapshot=None,
                    native_v2_observation=None,entity_bindings=None,collector_watermark=None,
                    phase='awaiting_observation',reason='entry_verified_new_attempt',pending_operation=None)
                runtime.task_binding['quest_attempt_id']=s['quest_attempt_id']
                # Old trial expires at the old attempt: explicitly authorize the
                # next attempt; it cannot silently inherit remaining leaf budget.
                s['completed_trial']=s.pop('supervised_trial',None)
                s['completed_lifecycle_trial']=s.pop('t1_lifecycle_trial',None)
                s['completed_t1_recovery']=s.pop('t1_recovery',None)
                s.pop('native_v2_refresh_retry_groups',None)
                runtime.frames.clear();runtime.event=None;runtime.native_publications.clear()
                runtime.entry_session=None;runtime._entry_frame=None
                handoff['after_context']={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id',
                    'party_generation','card_generation','wave','turn','turn_id')}
                handoff['entry_effect']=dict(action=deepcopy(previous),effect_verified=True,
                    frame_id=f['frame_id'],after_context=deepcopy(handoff['after_context']))
                from recovery_auth06 import note_enter
                note_enter(runtime,s,handoff)
                code=verified_entry.get('observed_mystic_code')
                if code is not None:
                    require(type(code.get('id'))is int and type(code.get('level'))is int,
                        'entered_master_equipment_fact_invalid')
                    handoff['master_equipment']=dict(value=deepcopy(code),current_pixels=False,
                        basis='original_verified_entry_equipment',source_entry_context=deepcopy(before))
                s['battle_entry_handoff']=handoff;s.pop('battle_entry_rebound',None)
                runtime.bridge.store.event(db,'battle_entry_handoff',handoff=handoff)
            if result['phase'] in ('paused','stopped','configuration_blocked'):
                s.update(phase='stopped' if result['phase']=='stopped' else 'paused',reason=result.get('reason'))
            runtime.bridge.store.save(db,s);runtime.bridge.store.event(db,'owned_entry_observed',result=result,frame_id=f['frame_id'])
        return result


def current_selection_proof(runtime):
    """Completed selection by this owner, never merely a populated last_support."""
    entry=runtime.entry_session;s=runtime._state();proof=s.get('entry_selected_team')
    if not proof:return None
    chosen=entry.state.get('last_support') or {}
    selected=proof['native_observation'].get('selected_support') or {}
    if (proof['task_binding']!=runtime.task_binding or proof['owner']!=runtime.session.lease.owner or
            proof['entry_context']!=entry.state['context'] or proof['contract']!=entry.state['contract'] or
            not chosen.get('candidate_id') or selected.get('candidate_id')!=chosen['candidate_id'] or
            proof['action']['target']['row_id']!=chosen.get('row_id')):return None
    return proof


def require_stage_master_detail(plan,frame):
    # A carried battle fact can have the same ID and level. Only this original
    # detail method requires same-frame ID, level and a positive equipped badge.
    from current_t1_fields03 import digest
    from current_t1_publication01 import PINS
    code=frame.get('mystic_code')
    require(isinstance(code,dict) and all(type(code.get(k)) is int for k in ('id','level')),
        'master_detail_identity_unverified')
    require(all(code[k]==plan['mystic_code'][k] for k in ('id','level')),'master_detail_differs_from_frozen_plan')
    value=frame.get('mystic_code_observed')
    raw=frame.get('owned_frame') or {}
    fid=frame.get('frame_id')
    require(fid and raw.get('frame_id')==fid and raw.get('sha256') and raw['sha256']==frame.get('frame_sha256')
        and frame.get('field_evidence',{}).get('mystic_code')==fid and isinstance(value,dict)
        and all(type(value.get(k)) is int and value[k]==code[k] for k in ('id','level')),
        'master_return_original_equipped_detail_required')
    expected=digest([raw['sha256'],'mystic_code','detail_identity_only_requires_original_return_joint_effect',
        value,PINS['recognition/current_t1_fields03/manifest.json']])
    require(expected in frame.get('verified_field_evidence_ids',[]),'master_return_original_equipped_detail_required')

def assert_dispatch_policy(runtime,kind):
    from execution_trial import TEAM_EDIT_LEAVES,ENTRY_NOTICE_LEAVES,ENTRY_NAVIGATION_LEAVES
    entry=runtime.entry_session;s=runtime._state()
    if entry.state.get('confirmed_current_team') and kind in ('team_open_master_equipment','team_return_master_equipment','enter_quest'):
        from current_team_entry01 import recheck
        recheck(runtime)
        pending=entry.state.get('pending')
        if kind=='team_return_master_equipment' and pending and pending['dispatch_state'] in ('requested','uncertain'):
            frame=getattr(runtime,'_entry_frame',None) or {}
            require_stage_master_detail(s['handoff']['plan'],frame)
            require(pending['target'].get('mystic_code')==frame['mystic_code'] and pending['frame_id']==frame['frame_id'],
                'master_return_original_ticket_changed')
    if (kind in ('team_open_master_equipment','team_return_master_equipment') and
            entry.state.get('phase') in ('team','team_preparation')):
        from alice_s1_team_handoff import active_target_proof
        if current_selection_proof(runtime) or active_target_proof(runtime):
            from support_debug_scope import effective
            require(effective(runtime)['sha256']==entry.state['contract']['support_snapshot']['sha256'],
                'entry_effective_support_policy_changed')
            return
    if kind in TEAM_EDIT_LEAVES+ENTRY_NOTICE_LEAVES+ENTRY_NAVIGATION_LEAVES:
        checkpoint=s.get('continuation_checkpoint',{})
        require(s.get('continuation_parent') and checkpoint.get('verified_checkpoint',{}).get('entry_state',{}).get('contract')==entry.state['contract'],
            'team_preparation_verified_continuation_required')
        return
    from support_debug_scope import effective
    require(effective(runtime)['sha256']==entry.state['contract']['support_snapshot']['sha256'],
        'entry_effective_support_policy_changed')


def prepare_notice(runtime,frame):
    """One free notification; original interrupted confirmation is never replayed."""
    from execution_trial import check
    from execution_native import control_point
    with runtime.session.mutex:
        state=runtime._check();entry=runtime.entry_session;role='dismiss_login_bonus';check(runtime,role)
        from notice_contract01 import verified_interruption
        require(state['phase']=='entry' and entry.state['phase']=='entry_interrupted' and not entry.state['pending'] and
            verified_interruption(entry.state),'original_login_interruption_required')
        assert_dispatch_policy(runtime,role);f=navigation_frame(runtime,frame)
        kind=entry.state.get('current_notice_kind','cumulative_login_bonus')
        from notice_contract01 import KINDS
        require(kind in KINDS and f['scene']=='login_bonus_popup' and f.get('popup_kind')==kind,'specific_login_bonus_required')
        target=dict(popup_kind=kind,party_generation=state['party_generation'],quest_attempt_id=state['quest_attempt_id'])
        control_point(f,role,target)
        require(f['frame_id'] not in entry.state['seen_frames'] and entry._fresh(f['captured_ms'],runtime.session.clock()['now_ms']),
            'notice_current_frame_required')
        entry.state['last_frame_ms']=f['captured_ms'];entry.state['seen_frames'].append(f['frame_id'])
        result=entry._action(role,f,'home','entry_interrupted',**target);runtime._entry_frame=f
        with runtime.bridge.store.transaction() as db:
            s=runtime.bridge.store.state(db);s['entry_progress']=deepcopy(result);runtime.bridge.store.save(db,s)
            runtime.bridge.store.event(db,'entry_notice_requested',result=result,original_interrupted_action_preserved=True,no_resources=True)
        return result


def prepare_team(runtime,frame,role):
    """One exact team caption opens a page; no reordering/entry is inferred."""
    from execution_trial import TEAM_EDIT_LEAVES,check
    with runtime.session.mutex:
        require(role in TEAM_EDIT_LEAVES,'team_preparation_leaf_unsupported')
        state=runtime._check();entry=runtime.entry_session;check(runtime,role)
        formation=role in ('team_swap_slots','team_confirm_formation')
        returning=role=='team_return_master_equipment'
        require(state['phase']=='entry' and entry.state['phase']==('team_preparation' if formation or returning else 'team') and not entry.state['pending'],
            'team_preparation_pending_requires_reconciliation')
        assert_dispatch_policy(runtime,role)
        f=navigation_frame(runtime,frame)
        require(f['scene']==('team_formation_configuration' if formation else 'team_master_equipment_details' if returning else 'team_confirmation') and
            (formation or returning or f.get('purpose')=='team_preparation_only_no_entry_or_battle_commit'),
            'current_team_preparation_projection_required')
        from execution_native import control_point
        target=dict(party_generation=state['party_generation'],quest_attempt_id=runtime.task_binding['quest_attempt_id'])
        if returning:
            code=f.get('mystic_code')
            require(f.get('field_evidence',{}).get('mystic_code')==f['frame_id'] and
                isinstance(code,dict) and type(code.get('id')) is int and type(code.get('level')) is int,
                'master_detail_identity_unverified')
            if entry.state.get('confirmed_current_team'):
                require_stage_master_detail(state['handoff']['plan'],f)
            target['mystic_code']=deepcopy(code)
        if formation:
            from reentry_native import formation_binding
            target=formation_binding(f,role,state['party_generation'],runtime.task_binding['quest_attempt_id'])
        control_target={k:target[k] for k in ('party_generation','quest_attempt_id')}
        control_point(f,role,dict(quest_identity=entry.state['contract']['settings']['quest_identity'],**control_target))
        require(f['frame_id'] not in entry.state['seen_frames'] and entry._fresh(f['captured_ms'],runtime.session.clock()['now_ms']),
            'team_preparation_fresh_frame_required')
        after={'team_change_formation':'team_formation_configuration','team_open_master_equipment':'team_master_equipment_details',
            'team_swap_slots':'team_formation_configuration','team_confirm_formation':'team_confirmation',
            'team_return_master_equipment':'team_confirmation'}[role]
        entry.state['last_frame_ms']=f['captured_ms'];entry.state['seen_frames'].append(f['frame_id'])
        result=entry._action(role,f,after,'team' if role=='team_confirm_formation' or returning else 'team_preparation',**target)
        runtime._entry_frame=f
        with runtime.bridge.store.transaction() as db:
            s=runtime.bridge.store.state(db);s['entry_progress']=deepcopy(result);runtime.bridge.store.save(db,s)
            runtime.bridge.store.event(db,'team_preparation_requested',result=result,no_AP=True)
        return result


def prepare_navigation(runtime,frame,role):
    """One currently observed free home-list gesture on the existing entry ticket."""
    from execution_trial import check
    from execution_native import control_point
    from home_navigation01 import ROLES,SCROLL_ROLES,SCENES,AFTER_SCENES,PURPOSES,verified_page_checkpoint,gesture_point
    with runtime.session.mutex:
        state=runtime._check();entry=runtime.entry_session
        require(role in ROLES and frame.get('purpose')==PURPOSES[role],'entry_navigation_leaf_unsupported');check(runtime,role)
        require(state['phase']=='entry' and verified_page_checkpoint(entry.state,SCENES[role]) and not entry.state['pending'],
            'home_navigation_requires_verified_checkpoint')
        assert_dispatch_policy(runtime,role);f=navigation_frame(runtime,frame)
        require(f['scene']==SCENES[role] and f.get('list_generation')==vision_generation(runtime),
            'home_list_generation_or_scene_changed')
        target=dict(party_generation=state['party_generation'],quest_attempt_id=state['quest_attempt_id'],
            list_generation=f['list_generation'])
        if role in SCROLL_ROLES:gesture_point(f,target,role)
        else:control_point(f,role,target)
        require(f['frame_id'] not in entry.state['seen_frames'] and entry._fresh(f['captured_ms'],runtime.session.clock()['now_ms']),
            'home_navigation_current_frame_required')
        entry.state['last_frame_ms']=f['captured_ms'];entry.state['seen_frames'].append(f['frame_id'])
        result=entry._action(role,f,AFTER_SCENES[role],'entry_interrupted',**target);runtime._entry_frame=f
        with runtime.bridge.store.transaction() as db:
            s=runtime.bridge.store.state(db);s['entry_progress']=deepcopy(result);runtime.bridge.store.save(db,s)
            runtime.bridge.store.event(db,'entry_home_navigation_requested',result=result,no_resources=True)
        return result


def dispatch(runtime, action_id):
    with runtime.session.mutex:
        runtime._check();entry=runtime.entry_session;f=deepcopy(runtime._entry_frame)
        assert_dispatch_policy(runtime,entry.state['pending']['kind'] if entry.state['pending'] else None)
        require(runtime._state()['phase']=='entry','entry_task_not_actionable')
        runtime.validate_frame(f['owned_frame'])
        ticket=entry.state['pending'];require(ticket and ticket['action_id']==action_id,'entry_ticket_required')
        if ticket['dispatch_state']!='requested':return entry.view('duplicate_or_uncertain_no_retry')
        def validate(value,t):
            runtime.validate_native_source(value)
            from execution_trial import check
            check(runtime,t['kind'])
            return True
        def before(t,value,point):
            runtime._check();runtime.validate_frame(value['owned_frame'])
            assert_dispatch_policy(runtime,t['kind'])
            if t['kind'] in ('open_same_quest','repeat_quest','refresh_support','confirm_support_refresh','support_scroll','support_details','support_return','select_support','support_skill_panel','dismiss_support_expired','home_list_scroll','home_open_main_interlude','main_interlude_list_scroll','home_open_crown'):
                advance_vision_generation(entry,t['kind'])
            costs={}
            if is_entry(t):
                costs=dict(entries=1)
                if value.get('ap_cost') is not None:costs['ap']=value['ap_cost']
            if t['kind']=='confirm_retreat':costs=dict(retreats=1)
            from apple_refill01 import LEAVES as APPLE_LEAVES,reserve_cost
            if t['kind'] in APPLE_LEAVES:costs=reserve_cost(runtime,t,value)
            if runtime.mode=='production' or runtime._state().get('supervised_trial'):
                from execution_trial import reserve
                reserve(runtime,t['action_id'],t['kind'],None,value,point,costs)
            runtime._input_permit=dict(frame_id=value['frame_id'],point=[int(v) for v in point])
            if t['kind'] in ('support_scroll','support_details','team_swap_slots','home_list_scroll','main_interlude_list_scroll','ap_refill_scroll'):
                controls=[c for c in value['controls'] if c['role']==t['kind']]
                require(len(controls)==1,'ambiguous_scroll_control')
                gesture=controls[0]['gesture']
                runtime._input_permit['gesture']=dict(end=[int(v) for v in gesture['end']],duration_ms=gesture['duration_ms'])
            with runtime.bridge.store.transaction() as db:
                state=runtime.bridge.store.state(db)
                if is_entry(t):
                    # Preserve the ACTUAL verified pre-entry observation in the
                    # original Store before dispatch. A later battle producer
                    # must still prove the input return, same-owner continuity,
                    # and current front identities; this is not an effect or
                    # authority to replay/restore an entry command.
                    payload=dict(action=deepcopy(t),observation=deepcopy(value))
                    if is_repeat_select(t):payload['repeat_entry']=deepcopy(value['repeat_entry'])
                    baselines=state.setdefault('entry_effect_baselines',{})
                    prior=baselines.get(t['action_id'])
                    require(prior is None or prior['sha256']==digest(payload),
                        'entry_pre_dispatch_baseline_changed')
                    if prior is None:
                        baselines[t['action_id']]=dict(payload=payload,sha256=digest(payload),
                            clock=runtime.session.clock(),status='pre_dispatch_not_effect',
                            native_return_verified=False,effect_verified=False)
                        runtime.bridge.store.event(db,'entry_pre_dispatch_baseline_saved',
                            action_id=t['action_id'],sha256=baselines[t['action_id']]['sha256'],
                            frame_id=value['frame_id'],effect_verified=False)
                state['native_v2_dispatches']=state.get('native_v2_dispatches',0)+1
                if runtime.runner.transport.live:state['game_actions']+=1
                runtime.bridge.store.save(db,state)
                runtime.bridge.store.event(db,'owned_entry_leaf_dispatching',action_id=t['action_id'],
                    actual_device_dispatch=runtime.runner.transport.live,clock=runtime.session.clock())
        adapter=ReentryNativeAdapter(entry,runtime.runner.transport,lambda:f,
            lambda:runtime.session.clock()['now_ms'],
            lambda:runtime.session.cancel.is_set() or runtime.bridge.store.stop_file.exists(),validate,before)
        # Only the already-bound native leaf will replace this placeholder with
        # the actual verified point in its durable before_dispatch callback.
        runtime._input_permit=dict(frame_id=f['frame_id'],point=None)
        try:
            result=entry.dispatch_once(action_id,adapter,runtime.session.clock()['now_ms'])
            with runtime.bridge.store.transaction() as db:
                s=runtime.bridge.store.state(db);s['entry_progress']=deepcopy(result)
                if entry.state.get('pending',{}).get('dispatch_state')=='uncertain':
                    s['owned_runtime']['reconciliation_required']=True
                    s.update(phase='uncertain',reason='entry_dispatch_uncertain_no_retry')
                stop=s.get('supervised_trial',{}).get('authorization',{}).get('stop_at',{})
                if stop.get('kind')=='first_leaf' and s['phase'] not in ('stopped','uncertain'):
                    s.update(phase='paused',reason='supervised_first_leaf_stop_reconcile_pending')
                runtime.bridge.store.save(db,s);runtime.bridge.store.event(db,'owned_entry_dispatch',result=result)
            return result
        finally:runtime._input_permit=None


def search(runtime, frame, preferred_role=None):
    """Explicit one-step search on unknown matches, never a negative identity.

    Reuses the entry ticket and refresh quota. A returned refresh is not proof
    of a new list; the local consumer holds for separately verified poststate.
    """
    from execution_native import control_point
    from execution_trial import check
    from support_policy import select_support
    with runtime.session.mutex:
        s=runtime._check();entry=runtime.entry_session;f=navigation_frame(runtime,frame)
        require(s['phase']=='entry' and entry.state['phase']=='support' and not entry.state['pending'],
            'search_requires_idle_original_support_entry')
        role=preferred_role or f.get('support_search',{}).get('proposed_role')
        require(role in ('refresh_support','support_scroll') and
            f['support_search'].get('reliable_target_absence') is None,'explicit_search_proposal_required')
        require(f['scene']=='support_list' and f.get('region')=='JP' and
            f['quest_identity']==entry.state['contract']['settings']['quest_identity'],'search_route_mismatch')
        now=runtime.session.clock()['now_ms']
        outcome=select_support(entry.state['contract']['support_snapshot'],f,entry.state['context'],now,runtime.frame_max_age_ms())
        require(outcome['status'] in ('unknown','no_match'),'search_cannot_skip_matching_candidate')
        trial=check(runtime)  # STOP/binding/expiry still precede a blocked result.
        if not trial['authorization']['leaf_limits'].get(role):
            result=dict(status='blocked',reason='support_'+outcome['status']+'_navigation_not_authorized',
                proposed_role=role,navigation_authorized=False,game_input=False,frame_id=f['frame_id'],
                outcome=outcome,unknown_fields=sorted({k for r in outcome['rows'] for k in r.get('unknown_fields',[])}))
            with runtime.bridge.store.transaction() as db:
                runtime.bridge.store.event(db,'entry_search_blocked',result=result)
            return result
        binding=dict(quest_identity=f['quest_identity'],list_generation=f['list_generation'])
        control_point(f,role,binding);check(runtime,role)
        require(entry._clock(now) and entry._fresh(f['captured_ms'],now),'search_frame_expired')
        require(f['frame_id'] not in entry.state['seen_frames'],'search_frame_already_used')
        entry.state['seen_frames'].append(f['frame_id']);entry.state['last_frame_ms']=f['captured_ms']
        entry.state['local_search_requires_poststate']=dict(frame_id=f['frame_id'],reason=outcome['status'])
        result=entry._action(role,f,
            'support_refresh_confirmation' if role=='refresh_support' else 'support_list',
            'support_refresh_confirmation' if role=='refresh_support' else 'support',
            list_generation=f['list_generation'])
        runtime._entry_frame=f
        with runtime.bridge.store.transaction() as db:
            state=runtime.bridge.store.state(db);state['entry_progress']=deepcopy(result)
            runtime.bridge.store.save(db,state)
            runtime.bridge.store.event(db,'entry_search_requested',result=result,identity_absence_proven=False)
        return result


def bind_run_support_policy(runtime, policy):
    """Bind only an idle restored Support checkpoint; no old row stays usable."""
    from t1_policy06 import effective
    with runtime.session.mutex:
        current=effective(runtime)
        require(current==policy['snapshot'],'run_support_policy_changed')
        entry=getattr(runtime,'entry_session',None)
        if entry is None:return  # begin_entry will freeze effective(runtime).
        s=runtime._check()
        checkpoint=(s.get('continuation_checkpoint') or {}).get('verified_checkpoint',{}).get('entry_state') or {}
        if (s.get('continuation_parent') and entry.state.get('phase') in ('team','team_preparation','verify_start','support_refresh_confirmation','support_expired','title','settlement') and
                entry.state.get('pending') is None and all(entry.state.get(k)==checkpoint.get(k)
                    for k in ('context','contract','last_support')) and entry.state['contract']['support_snapshot']==current):
            return dict(status='bound',policy_sha256=policy['sha256'],original_selected_support_preserved=True)
        key=policy['sha256'];prior=s.get('run_support_binding01')
        if prior:
            require(prior['policy_sha256']==key and prior['status']=='bound' and
                entry.state['contract']['support_snapshot']==current,'run_support_binding_uncertain_reconcile')
            return prior
        require(entry.state['phase']=='support' and entry.state['pending'] is None and
            entry.state.get('last_support') is None and s['cursor']==0 and not s['used_actions'] and
            not s.get('supervised_trial') and not s.get('pending_operation'),
            'run_support_policy_requires_idle_restored_support')
        with runtime.bridge.store.transaction() as db:
            s=runtime.bridge.store.state(db)
            s['run_support_binding01']=dict(policy_sha256=key,status='uncertain',old_snapshot=deepcopy(entry.state['contract']['support_snapshot']))
            runtime.bridge.store.save(db,s)
        # Rebuild through the original contract factory, including its digest.
        # Replacing only the snapshot made a saved temporary policy unloadable.
        from quest_reentry import contract
        entry.state['contract']=contract(entry.state['plan'],support_snapshot=current)
        for key in ('vision_panels','support_preview','selected_support','local_search_requires_poststate'):
            entry.state.pop(key,None)
        advance_vision_generation(entry,'run_support_policy_bound')
        with runtime.bridge.store.transaction() as db:
            s=runtime.bridge.store.state(db);s['run_support_binding01']['status']='bound'
            runtime.bridge.store.save(db,s);runtime.bridge.store.event(db,'run_support_policy_bound',receipt=s['run_support_binding01'])
        return s['run_support_binding01']
