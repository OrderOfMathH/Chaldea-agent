"""Millisecond adapter methods of the ORIGINAL NativeStepRunner/operation store.

No conversion to legacy captured_at. Production requires a bounded supervised
trial and an independently validated current source. Same Store and cursors.
"""
from copy import deepcopy
from device_session import DeviceError
from execution_native import require, route_for, observed_skill_route, binding_for, control_point, SCENES, cards_and_np, BIND
from execution_pages import current_cards, skill_effect, digest, identity
from step_preflight import check_step


def execution_context(runner, runtime):
    require(runner is runtime.runner and runner.bridge is runtime.bridge, 'owned_runner_mismatch')
    s=runtime._check()
    require((runtime.event or {}).get('kind')!='entry_navigation','battle_context_required_navigation_is_not_battle')
    require(not s.get('result_review_only'), 'result_review_task_cannot_execute')
    from execution_battle_continue import require_active
    require_active(runtime,s)
    if runtime.mode=='offline':
        require(s['mode']=='offline_fake_only' and not runner.transport.live,'explicit_offline_task_required')
    else:
        require(s.get('mode')=='supervised_trial' and s.get('supervised_trial'), 'independent_input_acceptance_pending')
        from execution_trial import check
        check(runtime)
    require(not s['owned_runtime'].get('recovery_required'), 'v2_recovery_resume_unsupported')
    return s


def prepare_intent(runner, runtime, operation_id):
    with runtime.session.mutex, runner.bridge.store.owner():
        execution_context(runner,runtime)
        b=runner.bridge
        with b.store.transaction() as db:
            s=b.store.state(db);b._check_plan(s);b._sync_stop(db,s)
            op=b.store.operation(db,operation_id=operation_id)
            require(op and s['pending_operation']==operation_id and op['status']=='intent', 'existing_intent_required')
            require(not op.get('native_timing'), 'v2_intent_already_bound_no_deadline_reset')
            require(op['action']['kind'] in ('skill','swap','sl_skill','attack','inspect_cards','back_from_cards'), 'v2_action_semantics_unsupported')
            now=runtime.session.clock()
            op['native_timing']=dict(clock={k:now.get(k) for k in ('host_id','boot_id','domain_id','source','unit')},
                created_ms=now['now_ms'],deadline_ms=now['now_ms']+1500)
            op['owned_binding']=runtime.describe()['owner']
            op['owned_scope']=deepcopy(runtime.scope)
            op['runtime_event']=deepcopy(runtime.event)
            b.store.save_operation(db,op)
            b.store.event(db,'native_v2_intent_bound',operation_id=operation_id,clock=now,
                context=op['context'],owner=op['owned_binding'])
        return op


def review(runner,runtime,s,op,frame,effect=False):
    from native_observation import review_timing
    execution_context(runner,runtime)
    runtime.validate_frame(frame.get('owned_frame',{}))
    runtime.validate_native_source(frame)
    require(op.get('owned_binding')==runtime.session.lease.owner and op.get('owned_scope')==runtime.scope,
            'v2_owner_scope_changed')
    # Older operations may supply their original preframe, never today's event.
    event=op.get('runtime_event') or op.get('pre_observation',{}).get('owned_frame',{}).get('runtime_event')
    require(event is not None and event==runtime.event,'v2_operation_event_changed')
    temporal=review_timing(s,op,frame,runtime.session.clock(),max_age_ms=runtime.frame_max_age_ms())
    require(temporal['valid'], ','.join(temporal['blockers']))
    require(frame['resolution']==frame['owned_frame']['resolution'], 'v2_geometry_changed')
    require(frame['frame_id']==frame['owned_frame']['frame_id'], 'v2_frame_id_changed')
    require(frame['clock']['captured_ms']==frame['owned_frame']['capture_started']['now_ms'] and
            frame['clock']['published_ms']==frame['owned_frame']['consumer_readable']['now_ms'], 'v2_frame_time_changed')
    require(s['phase'] not in ('stopped','paused','uncertain','succeeded'), 'v2_task_not_actionable')
    require(op['action']['kind'] in ('inspect_cards','back_from_cards') or
            op['action'].get('source_action_id',op['action'].get('group_id')) in (runtime.event or {}).get('action_refs',[]),
            'v2_action_event_mismatch')
    require(all(op['context'].get(k)==s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation')),
            'v2_context_changed')
    if not effect: require(op['status'] in ('intent','dispatched'), 'v2_duplicate_or_uncertain')
    return temporal


def record_snapshot(runner,runtime,frame):
    with runtime.session.mutex, runner.bridge.store.owner():
        execution_context(runner,runtime);b=runner.bridge
        with b.store.transaction() as db:
            s=b.store.state(db)
            if frame.get('operation_id'):
                op=b.store.operation(db,operation_id=frame['operation_id'])
                require(op is not None,'existing_intent_required');review(runner,runtime,s,op,frame)
            else:validate_observation(runtime,s,frame)
            snap=snapshot(s,frame)
            s['native_v2_snapshot']=snap;b.store.save(db,s)
            b.store.event(db,'native_v2_snapshot_recorded',frame_id=frame['frame_id'],clock=runtime.session.clock())
        return snap


def advance(runner,runtime,frame):
    with runtime.session.mutex, runner.bridge.store.owner():
        execution_context(runner,runtime);b=runner.bridge
        with b.store.transaction() as db:
            s=b.store.state(db);b._check_plan(s);b._sync_stop(db,s)
            op=b.store.operation(db,operation_id=s['pending_operation'])
            require(op is not None,'existing_intent_required')
            review(runner,runtime,s,op,frame)
            require(op['action']['kind'] in ('skill','swap','sl_skill','attack','inspect_cards','back_from_cards'), 'v2_action_semantics_unsupported')
            if not op.get('native_steps') and op.get('attack_continuation'):
                from execution_attack_continue import prepare_step
                prepare_step(runtime,s,op,frame)
            elif not op.get('native_steps') and op.get('target_continuation'):
                from execution_target_continue import prepare_step
                prepare_step(runtime,s,op,frame)
            elif not op.get('native_steps') and op.get('option_continuation'):
                from execution_option_continue import prepare_step
                prepare_step(runtime,s,op,frame)
            elif not op.get('native_steps') and op.get('master_close_continuation'):
                from execution_master_close_continue import prepare_step
                prepare_step(runtime,s,op,frame)
            elif not op.get('native_steps') and op.get('master_continuation'):
                from execution_master_menu_continue import prepare_step
                prepare_step(runtime,s,op,frame)
            elif not op.get('native_steps'):
                if op['action']['kind'] in ('skill','swap','sl_skill'):
                    checked=check_step(s['handoff']['plan'],op['action']['semantic'],frame)
                    require(not checked['blockers'] and checked['action']==op['action']['semantic'],
                            'v2_fresh_step_preflight_failed:'+','.join(checked['blockers']))
                    fields=('party_slots',) if op['action']['semantic'].get('actor_ref')=='master' else ('party_slots','skills')
                    require(all(frame.get('field_evidence',{}).get(k)==frame['frame_id'] for k in fields),
                            'v2_fields_not_current')
                op['pre_observation']=deepcopy(frame)
                op['native_route']=route_for(op['action'],frame.get('input_profile',{}))
                if op['action']['kind']=='attack' and op.get('attack_origin_scene')=='battle_cards':
                    require(frame['scene']=='battle_cards' and op['native_route']==['attack_open','card_1','card_2','card_3'],
                            'v2_direct_card_route_or_scene_changed')
                    op['native_route']=op['native_route'][1:]  # Already open, never tap Attack again.
                op['native_steps']=[]
            steps=op['native_steps']
            require(len(steps)<len(op['native_route']), 'v2_route_complete_no_repeat')
            if steps:
                ack=frame.get('previous_step_effect',{})
                require(isinstance(ack,dict) and frame['frame_id'] not in [x['frame_id'] for x in steps] and
                    ack.get('step_id')==steps[-1]['step_id'] and ack.get('confirmed') is True and
                    ack.get('frame_id')==frame['frame_id'] and ack.get('evidence_id'), 'v2_previous_step_effect_unknown')
            if op['native_route'][len(steps)]=='skill_post_tap':
                op['native_route']=observed_skill_route(op,frame.get('scene'))
                if len(steps)==len(op['native_route']):
                    skill_effect(op['action'],op['pre_observation'],frame)
                    op['status']='returned';b.store.save_operation(db,op)
                    b.store.event(db,'native_v2_skill_route_observed',operation_id=op['operation_id'],
                        frame_id=frame['frame_id'],route=op['native_route'],
                        clock=runtime.session.clock())
                    return deepcopy(op)
            role=op['native_route'][len(steps)]
            scene='master_menu' if role=='skill' and op['action']['semantic']['actor_ref']=='master' else SCENES[role]
            require(frame.get('scene')==scene, 'v2_scene_mismatch')
            if role=='master_menu_close':
                from execution_master_observe import observe
                observe(op,frame)
            if role=='skill' and op['action']['semantic'].get('actor_ref')=='master':
                checked=check_step(s['handoff']['plan'],op['action']['semantic'],frame,master_skill=True)
                require(not checked['blockers'] and checked['action']==op['action']['semantic'],
                    'v2_master_skill_preflight_failed:'+','.join(checked['blockers']))
                require(frame.get('field_evidence',{}).get('skills')==frame['frame_id'],'v2_fields_not_current')
            if role=='card_1':
                # The card page is newly visible after Attack. 06 deliberately
                # invalidates hidden-card tracks; bind only this observed hand,
                # before ANY card is selected, without changing the chosen group.
                from execution_plan import _attack_binding
                current_cards(frame)
                if any(c['card_kind']!='normal' for c in op['action']['semantic']):
                    cards_and_np(frame,{c['owner_ref'] for c in op['action']['semantic'] if c['card_kind']=='np'})
                    from execution_pages import np_ready
                    np_entities=[]
                    for card in op['action']['semantic']:
                        if card['card_kind']!='np':continue
                        owner=card['owner_ref'];np_ready(frame,owner)
                        button=(frame.get('np_cards') or {}).get(owner,{})
                        require(button.get('owner')==owner and button.get('slot')==frame['front'].get(owner) and
                            button.get('frame_id')==frame['frame_id'] and button.get('selectable') is True and button.get('entity_id'),
                            'required_np_button_unknown_or_unavailable')
                        np_entities.append(button['entity_id'])
                    require(len(set(np_entities))==len(np_entities),'np_entities_not_unique')
                require(not frame.get('selected_entities'),'v2_attack_hand_already_selected')
                slots=_attack_binding(frame,op['action']['semantic'])
                require(slots is not None,'v2_selected_group_missing_on_opened_hand')
                op['action']['slots']=slots
                op['attack_entities']={str(c['slot']):c['entity_id'] for c in frame['cards']}
                b.store.event(db,'native_v2_opened_hand_rebound',operation_id=op['operation_id'],
                    frame_id=frame['frame_id'],slots=slots,entities=op['attack_entities'])
            binding=binding_for(op,role,frame);point=control_point(frame,role,binding)
            if runtime.mode!='offline':
                from execution_trial import check
                check(runtime,role,op['action'].get('source_action_id',op['action'].get('group_id')))
            step=dict(step_id=op['operation_id']+':v2:'+str(len(steps)+1),role=role,binding=binding,
                frame_id=frame['frame_id'],status='intent',clock_domain=frame['clock']['domain_id'],
                dispatched_ms=None,returned_ms=None,point=point)
            steps.append(step);op['status']='dispatched'
            b.store.save_operation(db,op)
            b.store.event(db,'native_v2_step_intent',operation_id=op['operation_id'],step=step,clock=runtime.session.clock())
        try:
            runtime._input_permit=dict(frame_id=frame['frame_id'],point=[int(v) for v in point])
            def guard():
                runtime._check()
                runtime.validate_frame(frame['owned_frame'])
                now=runtime.session.clock()
                require(now['now_ms']<=op['native_timing']['deadline_ms'], 'v2_dispatch_deadline')
                if runtime.mode!='offline' or s.get('supervised_trial'):
                    from execution_trial import reserve
                    reserve(runtime,step['step_id'],role,op['action'].get('source_action_id',op['action'].get('group_id')),frame,point)
                step.update(status='dispatched',dispatched_ms=now['now_ms'])
                with b.store.transaction() as db:
                    latest=b.store.state(db)
                    latest['native_v2_dispatches']=latest.get('native_v2_dispatches',0)+1
                    if runner.transport.live:latest['game_actions']+=1
                    b.store.save(db,latest)
                    b.store.save_operation(db,op)
                    b.store.event(db,'native_v2_dispatched',operation_id=op['operation_id'],step=step,clock=now)
            reply=runner.transport.touch_once(point,frame,guard)
            step.update(status='returned',returned_ms=runtime.session.clock()['now_ms'],receipt=reply)
            op['status']='returned' if len(steps)==len(op['native_route']) else 'dispatched'
            with b.store.transaction() as db:
                s=b.store.state(db);b._sync_stop(db,s)
                stop=s.get('supervised_trial',{}).get('authorization',{}).get('stop_at',{})
                if stop.get('kind')=='first_leaf' and s['phase']!='stopped':
                    s.update(phase='paused',reason='supervised_first_leaf_stop_reconcile_pending')
                    b.store.save(db,s)
                b.store.save_operation(db,op)
                b.store.event(db,'native_v2_returned',operation_id=op['operation_id'],step=step,
                    effect_confirmed=False,clock=runtime.session.clock())
            return op
        except Exception as exc:
            with b.store.transaction() as db:
                s=b.store.state(db);b._sync_stop(db,s)
                step.update(status='uncertain',error=str(exc))
                op.update(status='uncertain')
                s['owned_runtime']['reconciliation_required']=True
                if s['phase']!='stopped':s.update(phase='uncertain',reason='native_v2_uncertain_no_retry')
                b.store.save_operation(db,op);b.store.save(db,s)
                b.store.event(db,'native_v2_uncertain',operation_id=op['operation_id'],error=str(exc),clock=runtime.session.clock())
            runtime.frames.clear();runtime.event=None
            return op
        finally:
            runtime._input_permit=None


def check_effect(runner,runtime,operation_id,frame):
    with runtime.session.mutex, runner.bridge.store.owner():
        execution_context(runner,runtime);b=runner.bridge
        with b.store.transaction() as db:
            s=b.store.state(db);b._sync_stop(db,s);op=b.store.operation(db,operation_id=operation_id)
            if op and op.get('native_v2_commit'):
                require(op['native_v2_commit']['frame_sha']==digest(frame),'v2_duplicate_effect_conflict')
                return deepcopy(op['native_v2_commit']['receipt'])
            require(op and op['status']=='returned' and op.get('native_steps'), 'v2_route_not_returned')
            review(runner,runtime,s,op,frame,effect=True)
            require(len(op['native_steps'])==len(op['native_route']), 'v2_route_not_complete')
            result=commit_effect(db,runner,runtime,s,op,frame)
        if op['action']['kind'] in ('swap','attack'):
            runtime.frames.clear();runtime.event=None;runtime.native_publications.clear()
        return result


def validate_observation(runtime,s,frame):
    from native_observation import binding_from_state
    runtime.validate_native_source(frame)
    require(frame.get('schema_version')=='automata-native-observation-2' and 'captured_at' not in frame,
            'v2_milliseconds_only')
    require(frame['binding']==binding_from_state(s),'v2_state_binding_mismatch')
    owned=frame['owned_frame']
    require(frame['frame_id']==owned['frame_id'] and frame['resolution']==owned['resolution'], 'v2_frame_geometry_mismatch')
    require(frame['clock']['captured_ms']==owned['capture_started']['now_ms'] and
            frame['clock']['published_ms']==owned['consumer_readable']['now_ms'] and
            all(frame['clock'].get(k)==owned['capture_started'].get(k) for k in ('host_id','boot_id','domain_id','source','unit')),
            'v2_clock_changed')
    if (s.get('battle_continuation_checkpoint') or {}).get('remaining_option') and s['cursor']==5:
        from execution_option_continue import current_page
        current_page(s,frame)
    elif (s.get('battle_continuation_checkpoint') or {}).get('remaining_master_close') and s['cursor']==6:
        from execution_master_close_continue import current_page
        current_page(s,frame)
    elif (s.get('battle_continuation_checkpoint') or {}).get('remaining_master') and s['cursor']==6:
        from execution_master_menu_continue import current_page
        current_page(s,frame)
    else:
        identity(frame)
        require(set(frame['party_slots'])=={m['party_member_id'] for m in s['handoff']['plan']['party']},'v2_party_incomplete')
        require(frame.get('field_evidence',{}).get('party_slots')==frame['frame_id'],'v2_identity_not_current')
        require(frame.get('battle_context')==dict(wave=s['wave'],turn=s['turn']),'v2_battle_context_unknown')
    require(s['phase'] not in ('stopped','paused','uncertain','succeeded','reentry_required','entry'), 'v2_task_not_actionable')
    return frame


def adapt_verified_projection(value,op=None):
    """Typed 06→01 mapping AFTER registry validation; no trust or clock upgrade."""
    f=deepcopy(value);fid=f['frame_id'];ev=f.get('field_evidence',{})
    for name in ('critical_observation','completion_observation'):
        observation=f.get(name)
        if observation is None:continue
        require(f.get('source')=='verified_field_projection' and ev.get(name)==fid,
                'local_observation_requires_independent_verified_field')
        require(op and op['status']=='returned' and observation.get('attempt_id')==op['operation_id'] and
                observation.get('frame_id')==fid and observation.get('captured_ms')==f['clock']['captured_ms'] and
                all(observation.get(k)==f['binding'].get(k) for k in ('session_id','wave','turn')),
                'local_observation_original_event_mismatch')
        require(observation.get('source')=='pixel_candidate','local_observation_not_original_candidate')
        if name=='critical_observation':
            steps=[x for x in op.get('native_steps',[]) if x['role'].startswith('card_')]
            pos=observation.get('position')
            require(type(pos)is int and 1<=pos<=3 and len(steps)==3 and
                observation.get('card_entity_id')==steps[pos-1]['binding']['entity_id'] and
                observation.get('actor_id')==steps[pos-1]['binding']['owner'], 'local_observation_card_entity_mismatch')
        observation['source']='verified_fusion'
    code=f.get('mystic_code')
    if ev.get('mystic_code')==fid and isinstance(code,dict):
        f['mystic_code_observed']=deepcopy(code)
        f['mystic_code']={k:code.get(k) for k in ('id','level')}
    support=f.get('support_list')
    if ev.get('support_list')==fid and isinstance(support,dict):
        f['list_generation']=support['list_generation'];f['support_rows']=deepcopy(support['rows'])
        # These are named Atlas identifier columns in the 03/02 contract,
        # never BBC action codes or inferred character identities.
        for row in f['support_rows']:
            row['id_namespaces']=dict(servant_id='atlas_svt_id',craft_essence_id='atlas_equip_id')
            for key in ('ce_slot2_id','ce_slot3_id'):
                if key in row['values']:row['id_namespaces'][key]='atlas_equip_id'
    result=f.get('attack_result')
    if ev.get('attack_result')==fid and isinstance(result,dict) and op:
        steps=[x for x in op.get('native_steps',[]) if x['role'].startswith('card_')]
        from execution_attack_continue import card_bindings
        selected=card_bindings(op)
        if (op['status']=='returned' and len(selected)==3 and all(x['status']=='returned' for x in steps) and
                result.get('operation_id')==op['operation_id'] and result.get('group_id')==op['action'].get('group_id') and
                result.get('slots')==op['action'].get('slots')):
            result['card_entities']=[x['entity_id'] for x in selected]
        enemy=f.get('enemy') or {}
        result['break_observed']=enemy.get('break_observed') if ev.get('enemy')==fid and enemy.get('binding_id')==result.get('enemy_binding_id') else None
    from current_t1_events01 import execution_observation_gaps
    f['result_conversion']=execution_observation_gaps(f)
    return f


def snapshot(s,frame):
    current_cards(frame)
    # NP evidence is independent of an all-normal-card turn. Recovery keeps
    # its own complete cards_and_np checkpoint and comparison requirements.
    from execution_plan import _turn
    if any(c['card_kind']!='normal' for g in _turn(s)['groups'] for c in g['attack_sequence']):
        cards_and_np(frame,{c['owner_ref'] for g in _turn(s)['groups'] for c in g['attack_sequence'] if c['card_kind']=='np'})
    require(not frame.get('selected_entities'), 'v2_card_gate_requires_unselected_hand')
    return dict(schema='automata-card-snapshot-ms-2',frame=deepcopy(frame),
        used_actions_sha256=digest(s['used_actions']),clock=deepcopy(frame['clock']),
        party_generation=s['party_generation'],card_generation=s['card_generation'],
        quest_attempt_id=s['quest_attempt_id'],execution_eligible=False)


def planning_view(runtime,s,frame):
    snap=s.get('native_v2_snapshot');require(snap is not None,'v2_post_skill_card_recheck_required')
    require(snap['used_actions_sha256']==digest(s['used_actions']) and
            all(snap[k]==s[k] for k in ('party_generation','card_generation','quest_attempt_id')),
            'v2_snapshot_invalidated')
    require(snap['frame']['party_slots']==frame['party_slots'],'v2_card_identity_changed')
    require(all(snap['clock'].get(k)==frame['clock'].get(k) for k in ('host_id','boot_id','domain_id')) and
            0<=runtime.session.clock()['now_ms']-snap['clock']['captured_ms']<=runtime.frame_max_age_ms(),'v2_card_snapshot_expired')
    obs=deepcopy(frame);obs['cards']=deepcopy(snap['frame']['cards'])
    return dict(s,observation=obs)


def observe(runner,runtime,frame):
    with runtime.session.mutex, runner.bridge.store.owner(), runner.bridge.store.transaction() as db:
        s=execution_context(runner,runtime);validate_observation(runtime,s,frame)
        require(not s['pending_operation'],'v2_pending_effect_required')
        old=s.get('native_v2_observation')
        if old:require(old['party_slots']==frame['party_slots'],'v2_unannounced_party_change')
        else:require(frame['party_slots']=={m['party_member_id']:m['initial_slot'] for m in s['handoff']['plan']['party']},
                     'v2_initial_party_mismatch')
        s['native_v2_observation']=deepcopy(frame);s['native_v2_active']=True
        if frame['scene']=='battle_cards':s['native_v2_snapshot']=snapshot(s,frame)
        if s['phase']=='awaiting_observation':s['phase']='regular'
        runner.bridge.store.save(db,s);runner.bridge.store.event(db,'native_v2_observed',frame_id=frame['frame_id'],clock=frame['clock'])
        return dict(status='observed',frame_id=frame['frame_id'],cursor=s['cursor'])


def initial_card_gate_fact(bridge,s,db=None):
    """A committed initial-policy verdict, never a reusable hand snapshot."""
    gate=s.get('native_v2_initial_card_gate') or {}
    if not gate.get('inspection_operation_id'):return None  # Old runtime facts retain their old path.
    context={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','turn_index')}
    if gate.get('context')!=context:return None
    hand=gate.get('hand_context') or {}
    if s['cursor']==0:
        if hand!={k:s[k] for k in ('party_generation','card_generation')}:return None
    else:
        from execution_plan import _turn
        actions=_turn(s)['regular_actions']
        require(gate.get('status')=='available' and actions and actions[0]['action_id'] in s['used_actions'],
                'initial_card_gate_not_started_by_original_first_action')
    op=bridge.store.operation(db,operation_id=gate['inspection_operation_id']) if db is not None else bridge.get_operation(gate['inspection_operation_id'])
    commit=(op or {}).get('native_v2_commit') or {}
    require(op is not None and op['action']['kind']=='inspect_cards' and op['status']=='effect_confirmed' and
            all(op['context'].get(k)==v for k,v in dict(context,**hand).items() if k!='turn_index') and
            commit.get('frame_sha')==gate.get('effect_frame_sha256') and
            commit.get('receipt',{}).get('frame_id')==gate.get('frame_id') and
            gate.get('status') in ('available','missing','unknown'),'initial_card_gate_receipt_mismatch')
    return gate


def inspected_hand_for_back(bridge,s,frame,db,*,runtime):
    """Back requires the actual original inspect commit, not a manually open page.

    Its old clock is historical only. The caller independently validates the
    current visible five-card frame under 1500ms before reaching this function.
    """
    snap=s.get('native_v2_snapshot') or {};old=snap.get('frame') or {}
    if not snap and (s.get('t1_recovery') or {}).get('commit'):
        # A reconciled restore may end on the card page. It authorizes only
        # Back, then a NEW original inspect; never reuse pre-close entities.
        row=s['t1_recovery'];old=s.get('native_v2_observation') or {}
        op=bridge.store.operation(db,operation_id=row['restore_id'])
        require(op and op['status']=='effect_confirmed' and op['action']['kind']=='restore' and
            row['commit']==op.get('native_v2_commit') and row['commit']['frame_sha']==digest(old) and
            old.get('operation_id')==row['restore_id'] and old.get('scene')=='battle_cards',
            'recovery_back_committed_hand_required')
        require(frame['owned_frame']['runtime_event'].get('event_id')=='restored:'+row['restore_id'] and
            all(old['binding'][k]==frame['binding'][k] for k in old['binding'] if k not in ('phase','state_version')) and
            old['binding']['phase']=='recovering' and s['phase']=='retry' and
            old['binding']['state_version']<frame['binding']['state_version'] and
            old['party_slots']==frame['party_slots'] and old['observed_used_skills']==s['used_actions'],
            'recovery_back_context_changed')
        current_cards(frame,old)
        require(frame.get('selected_entities')==[],'v2_back_selection_unknown_or_selected')
        return op['operation_id']
    op=bridge.store.operation(db,operation_id=old['operation_id']) if old.get('operation_id') else None
    commit=(op or {}).get('native_v2_commit') or {}
    require(op and op['status']=='effect_confirmed' and op['action']['kind']=='inspect_cards' and
        commit.get('frame_sha')==digest(old) and commit.get('receipt',{}).get('frame_id')==old.get('frame_id'),
        'card_gate_committed_inspection_required')
    require(snap.get('used_actions_sha256')==digest(s['used_actions']) and
        all(snap.get(k)==s[k] for k in ('party_generation','card_generation','quest_attempt_id')) and
        old['party_slots']==frame['party_slots'],'v2_back_inspection_context_changed')
    from execution_battle_continue import same_event
    require(same_event(runtime,s,old['owned_frame']['runtime_event']),
        'v2_back_inspection_event_changed')
    from execution_battle_continue import current_inspected_cards
    current_inspected_cards(runtime,s,frame,old)
    require(frame.get('selected_entities')==[],'v2_back_selection_unknown_or_selected')
    return op['operation_id']


def retry_skill_gate(bridge,s,db=None):
    """Historical card policy only. No old physical card/NP is made current."""
    gate=s.get('native_v2_sl_gate')
    if not gate or (s.get('retry') or {}).get('phase')!='skill':return None
    require(gate['context']=={k:s[k] for k in BIND} and
        gate['used_actions_sha256']==digest(s['used_actions']) and gate['retry_sha256']==digest(s['retry']),
        'retry_skill_gate_context_changed')
    op=bridge.store.operation(db,operation_id=gate['inspection_id']) if db is not None else bridge.get_operation(gate['inspection_id'])
    require(op and op['status']=='effect_confirmed' and op['action']['kind']=='inspect_cards' and
        op['native_v2_commit']['frame_sha']==gate['frame_sha256'],'retry_skill_gate_receipt_changed')
    require(gate['status']=='available','retry_skill_gate_not_available')
    return gate


def attack_observation_policy(value):
    """Ordinary observation cadence, not freshness or lifecycle authority."""
    require(isinstance(value,dict) and type(value.get('max_gap_ms')) is int and value['max_gap_ms']>0,
            'attack_observation_max_gap_ms_required')
    require(value.get('unit')=='ms' and isinstance(value.get('source_ref'),str) and value['source_ref'].strip(),
            'attack_observation_unit_or_source_missing')
    return {k:deepcopy(value[k]) for k in ('max_gap_ms','unit','source_ref')}


def request_intent(runner,runtime,request_id,frame,purpose='next',observation_policy=None):
    """Same PlanBridge policy/operations; no fake observation or wall-time route."""
    from core import uid
    from execution_plan import _turn
    with runtime.session.mutex,runner.bridge.store.owner():
        s=execution_context(runner,runtime);b=runner.bridge
        require(isinstance(request_id,str) and 0<len(request_id)<=160,'request_id_required')
        policy=attack_observation_policy(observation_policy) if observation_policy is not None else None
        request=dict(frame=frame,purpose=purpose)
        if policy is not None:request['observation_policy']=policy
        payload=digest(request)
        with b.store.transaction() as db:
            s=b.store.state(db);b._sync_stop(db,s);b._check_plan(s)
            old=b.store.operation(db,idem='v2:'+request_id)
            if old:
                require(old.get('request_sha256')==payload,'v2_idempotency_conflict')
                return old
            require(not s['pending_operation'] and not s.get('pause_requested'),'pending_or_paused')
            validate_observation(runtime,s,frame)
            oldobs=s.get('native_v2_observation')
            if oldobs:require(oldobs['party_slots']==frame['party_slots'],'v2_unannounced_party_change')
            else:require(frame['party_slots']=={m['party_member_id']:m['initial_slot'] for m in s['handoff']['plan']['party']},
                         'v2_initial_party_mismatch')
            if purpose=='resume_attack':
                from execution_attack_continue import action as remaining_attack_action
                action=remaining_attack_action(runtime,s,frame);match=None
                inspection_id=s['battle_continuation_checkpoint']['remaining_attack']['original_operation']['attack_inspection_id']
            elif purpose=='resume_target':
                from execution_target_continue import action as target_action
                action=target_action(runtime,s,frame);match=None
            elif purpose=='resume_option':
                from execution_option_continue import action as option_action
                action=option_action(runtime,s,frame);match=None
            elif purpose=='resume_master_close':
                from execution_master_close_continue import action as close_action
                action=close_action(runtime,s,frame);match=None
            elif purpose=='resume_master':
                from execution_master_menu_continue import action as master_action
                action=master_action(runtime,s,frame);match=None
            elif purpose in ('inspect_cards','back_from_cards'):
                require(frame['scene']==SCENES[purpose],'v2_card_gate_scene_wrong')
                action=dict(kind=purpose,semantic={});match=None
                if purpose=='back_from_cards':inspection_id=inspected_hand_for_back(b,s,frame,db,runtime=runtime)
            else:
                require(purpose=='next','v2_purpose_unsupported')
                regular=s['cursor']<len(_turn(s)['regular_actions'])
                gate_context={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','turn_index')}
                gate=s.get('native_v2_initial_card_gate') or {}
                fact=initial_card_gate_fact(b,s,db) if regular else None
                if regular and fact and fact['status']=='missing':
                    pause=s['handoff']['plan'].get('recovery',{}).get('missing_cards')=='pause_for_review'
                    s.update(phase='paused' if pause else 'reentry_required',reason='plan_pause_missing_cards' if pause else 'local_reentry_required_missing_cards')
                    b.store.save(db,s);b.store.event(db,'native_v2_reentry_required',reason=s['reason'],frame_id=frame['frame_id'])
                    return dict(status=s['phase'],reason=s['reason'],cursor=s['cursor'],device_dispatch=False)
                require(not fact or fact['status']!='unknown','v2_initial_card_gate_unknown')
                legacy_pass=(not gate.get('inspection_operation_id') and gate.get('context')==gate_context and gate.get('frame_id'))
                if regular and ((fact and fact['status']=='available') or legacy_pass):
                    # The initial card requirement already passed in this turn.
                    # This fact contains no reusable card entities. The next
                    # skill uses only its fresh, independently validated page.
                    if fact and s['cursor']==0:
                        back=b.store.operation(db,operation_id=fact['back_operation_id']) if fact.get('back_operation_id') else None
                        require(back and back['status']=='effect_confirmed' and
                            back['action']['kind']=='back_from_cards' and
                            back.get('inspection_operation_id')==fact['inspection_operation_id'] and
                            __import__('execution_battle_continue').same_event(runtime,s,back.get('runtime_event')) and
                            back.get('native_v2_commit',{}).get('receipt',{}).get('effect_confirmed') is True,
                            'v2_initial_back_effect_required')
                    a=_turn(s)['regular_actions'][s['cursor']]
                    checked=check_step(s['handoff']['plan'],a,frame)
                    require(not checked['blockers'],','.join(checked['blockers']))
                    require(a['action_id'] not in s['used_actions'],'used_skill_must_not_replay')
                    action=dict(kind=a['kind'],source_action_id=a['action_id'],semantic=checked['action'])
                    match=None
                elif not regular and retry_skill_gate(b,s,db):
                    skill_gate=retry_skill_gate(b,s,db)
                    back=b.store.operation(db,operation_id=skill_gate.get('back_operation_id')) if skill_gate.get('back_operation_id') else None
                    require(back and back['status']=='effect_confirmed' and back['action']['kind']=='back_from_cards' and
                        back.get('inspection_operation_id')==skill_gate['inspection_id'] and
                        __import__('execution_battle_continue').same_event(runtime,s,back.get('runtime_event')),
                        'retry_skill_back_effect_required')
                    action=b.choose_observed_retry_skill(s,frame);match=None
                else:
                    direct_cards=(not regular and frame['scene']=='battle_cards' and
                        (s.get('retry') or {}).get('phase','attack')=='attack')
                    if direct_cards:
                        inspection_id=inspected_hand_for_back(b,s,frame,db,runtime=runtime)
                        inspection=b.store.operation(db,operation_id=inspection_id)
                        require(inspection['action']['kind']=='inspect_cards','attack_original_inspect_required')
                        snapshot(s,frame)  # Actual current visible unselected hand, not a hidden refresh.
                        view=dict(s,observation=deepcopy(frame))
                    else:view=planning_view(runtime,s,frame)
                    if s.get('native_v2_refresh_retry_groups'):
                        fresh_match=b._match(view,current_view=True)
                        require(fresh_match['status']!='unknown' and not any(g['status']=='unknown' for g in fresh_match['groups']),
                                'post_SL_card_groups_unknown')
                        if fresh_match['status']=='available':
                            cur=b._retry(s,None)
                            cur.groups=[g['group_id'] for g in fresh_match['groups'] if g['status']=='available']
                            cur.group_index=0;s['retry']=deepcopy(cur.__dict__)
                            s['native_v2_refresh_retry_groups']=False
                    # Frozen policy still chooses the regular action, group or SL order.
                    try:action,match=b._choose_from_view(s,view,(s.get('retry') or {}).get('phase')=='restore',from_card_page=direct_cards)
                    except ValueError as exc:
                        if str(exc) in ('plan_pause_missing_cards','plan_pause_exhausted'):
                            s.update(phase='paused',reason=str(exc));b.store.save(db,s)
                            b.store.event(db,'native_v2_plan_pause',reason=str(exc),frame_id=frame['frame_id'])
                            return dict(status='paused',reason=str(exc),cursor=s['cursor'],device_dispatch=False)
                        if str(exc) in ('local_reentry_required_missing_cards','local_reentry_required_exhausted'):
                            s.update(phase='reentry_required',reason=str(exc));b.store.save(db,s)
                            b.store.event(db,'native_v2_reentry_required',reason=str(exc),frame_id=frame['frame_id'])
                            return dict(status='reentry_required',reason=str(exc),cursor=s['cursor'],device_dispatch=False)
                        raise
                    require(action['kind']!='restore','v2_restore_pending_D')
                    if direct_cards:
                        require(action['kind']=='attack','v2_direct_cards_not_attack')
                        runtime.validate_frame(frame['owned_frame'])
                    if regular:
                        # Persist atomically with the first intent only after
                        # the original policy matched a fresh five-card hand.
                        s['native_v2_initial_card_gate']=dict(context=gate_context,
                            frame_id=s['native_v2_snapshot']['frame']['frame_id'])
            ref=action.get('source_action_id',action.get('group_id'))
            if ref:require(ref in (runtime.event or {}).get('action_refs',[]),'v2_action_event_mismatch')
            if runtime.mode!='offline':
                from execution_trial import check
                check(runtime,action_ref=ref)
            now=runtime.session.clock();s['native_v2_active']=True
            s['native_v2_observation']=deepcopy(frame)
            if action['kind']=='attack' and purpose!='resume_attack':
                cur=b._retry(s,match);s['retry']=deepcopy(cur.__dict__)
            if s['phase']=='awaiting_observation':s['phase']='regular'
            opid=uid();s['pending_operation']=opid;s['state_version']+=1
            limit=120000 if action['kind']=='attack' else 30000
            deadline=min(now['now_ms']+limit,s.get('supervised_trial',{}).get('authorization',{}).get('expires_ms',now['now_ms']+limit))
            op=dict(operation_id=opid,action_id=ref or purpose,idempotency_key='v2:'+request_id,
                request_sha256=payload,action=action,context={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation')},
                status='intent',device_dispatch=False,executor='owned_adb_v2',
                native_timing=dict(clock={k:now.get(k) for k in ('host_id','boot_id','domain_id','source','unit')},
                    created_ms=now['now_ms'],deadline_ms=deadline),
                owned_binding=deepcopy(runtime.session.lease.owner),owned_scope=deepcopy(runtime.scope),
                runtime_event=deepcopy(runtime.event))
            if purpose=='resume_attack':
                from execution_attack_continue import ROUTE,card_bindings
                proof=deepcopy(s['battle_continuation_checkpoint']['remaining_attack'])
                op['attack_continuation']=proof
                op['native_route']=ROUTE[len(card_bindings(proof['original_operation'])):]
            if purpose=='resume_target':
                op['target_continuation']=deepcopy(s['battle_continuation_checkpoint']['remaining_target'])
                op['native_route']=['target']
            if purpose=='resume_option':
                op['option_continuation']=deepcopy(s['battle_continuation_checkpoint']['remaining_option'])
                op['native_route']=['special_option']
            if purpose=='resume_master_close':
                op['master_close_continuation']=deepcopy(s['battle_continuation_checkpoint']['remaining_master_close'])
                op['native_route']=['master_menu_close']
            if purpose=='resume_master':
                op['master_continuation']=deepcopy(s['battle_continuation_checkpoint']['remaining_master'])
                op['native_route']=route_for(action,frame.get('input_profile'))[1:]
            if action['kind']=='attack':
                op['attack_origin_scene']=frame['scene']
                op['attack_origin_observation']=deepcopy(frame)
                if frame['scene']=='battle_cards':op['attack_inspection_id']=inspection_id
                op['attack_observation_policy']=policy
                op['attack_entities']={} if frame['scene']=='battle_cards' else {str(c['slot']):c['entity_id'] for c in view['observation']['cards']}
                op['enemy_binding_id']=(frame.get('enemy') or {}).get('binding_id')
            if action['kind']=='back_from_cards':op['inspection_operation_id']=inspection_id
            b.store.save_operation(db,op);b.store.save(db,s)
            b.store.event(db,'native_v2_intent',operation_id=opid,action=action,clock=now)
        return op


def commit_effect(db,runner,runtime,s,op,frame):
    """Atomic effect AND original cursor update. No old seconds evidence."""
    b=runner.bridge;a=op['action'];kind=a['kind'];before=s['cursor'];outcome=None
    require(s['pending_operation']==op['operation_id'],'v2_pending_operation_changed')
    if s.get('result_checkpoints') or s['handoff']['plan'].get('status_rules'):
        from execution_results import guard_effect_commit
        guard_effect_commit(s,op['operation_id'])
    if kind in ('skill','swap','sl_skill'):
        from execution_master_observe import applies,commit
        master_observation=commit(op,frame) if applies(a) else None
        if master_observation is None:
            effect_before=(op['option_continuation']['original_operation']['pre_observation'] if op.get('option_continuation') else op['pre_observation'])
            skill_effect(a,effect_before,frame)
        aid=a['source_action_id'];require(aid not in s['used_actions'],'used_skill_must_not_replay')
        s['used_actions'].append(aid)
        s.pop('native_v2_sl_gate',None)
        if kind=='sl_skill':
            cur=b._retry(s,None);cur.acknowledge('skill','passed');s['retry']=deepcopy(cur.__dict__)
            s['native_v2_refresh_retry_groups']=True
        else:s['cursor']+=1
        s['native_v2_snapshot']=None;s['card_snapshot']=None
        if kind=='swap':
            s['party_generation']+=1;s['card_generation']+=1;s['entity_bindings']=None
    elif kind=='inspect_cards':
        require(frame['party_slots']==op['pre_observation']['party_slots'],'card_inspection_party_changed')
        from execution_plan import _turn
        initial=s['cursor']==0 and not s['used_actions'] and bool(_turn(s)['regular_actions'])
        if not initial:
            s['native_v2_snapshot']=snapshot(s,frame)
            if (s.get('retry') or {}).get('phase')=='skill':
                matched=b._match(dict(s,observation=deepcopy(frame)),current_view=True)
                status='unknown' if any(g['status']=='unknown' for g in matched['groups']) else matched['status']
                runtime.validate_frame(frame['owned_frame'])
                s['native_v2_sl_gate']=dict(context={k:s[k] for k in BIND},retry_sha256=digest(s['retry']),
                    used_actions_sha256=digest(s['used_actions']),inspection_id=op['operation_id'],frame_sha256=digest(frame),status=status)
                if status=='missing':s.update(phase='reentry_required',reason='local_reentry_required_missing_cards')
                elif status=='unknown':s.update(phase='paused',reason='v2_retry_card_gate_unknown')
        else:
            # Evaluate while THIS five-card effect frame is fresh. Unknown
            # policy data confirms no regular action and pauses independently.
            status='unknown';reason=None;snap=None
            try:
                snap=snapshot(s,frame)
                matched=b._match(dict(s,observation=deepcopy(frame)),current_view=True)
                status=matched['status']
                if any(g['status']=='unknown' for g in matched['groups']):status='unknown'
            except ValueError as exc:
                if str(exc) not in ('card_identity_or_availability_unknown','five_complete_selectable_cards_required'):raise
                reason=str(exc)
            runtime.validate_frame(frame['owned_frame'])  # Policy work must also finish inside the original 1500ms.
            s['native_v2_snapshot']=snap
            s['native_v2_initial_card_gate']=dict(
                context={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','turn_index')},
                hand_context={k:s[k] for k in ('party_generation','card_generation')},status=status,reason=reason,
                inspection_operation_id=op['operation_id'],frame_id=frame['frame_id'],effect_frame_sha256=digest(frame))
            if status=='missing':
                pause=s['handoff']['plan'].get('recovery',{}).get('missing_cards')=='pause_for_review'
                s.update(phase='paused' if pause else 'reentry_required',reason='plan_pause_missing_cards' if pause else 'local_reentry_required_missing_cards')
            elif status=='unknown':s.update(phase='paused',reason='v2_initial_card_gate_unknown')
    elif kind=='back_from_cards':
        require(frame['scene']=='battle_attack_marker' and frame['party_slots']==op['pre_observation']['party_slots'],
                'card_return_not_observed')
        gate=s.get('native_v2_initial_card_gate') or {}
        if gate.get('inspection_operation_id')==op.get('inspection_operation_id'):
            gate['back_operation_id']=op['operation_id']
        skill_gate=s.get('native_v2_sl_gate') or {}
        if skill_gate.get('inspection_id')==op.get('inspection_operation_id'):
            skill_gate['back_operation_id']=op['operation_id']
    elif kind=='attack':
        from execution_plan import _turn
        from card_rules import evaluate_result
        from plan_semantics import transition
        result=frame.get('attack_result',{})
        require(frame.get('field_evidence',{}).get('attack_result')==frame['frame_id'],'v2_result_not_current')
        from execution_attack_continue import card_bindings
        selected=[x['entity_id'] for x in card_bindings(op)]
        require(result.get('operation_id')==op['operation_id'] and result.get('group_id')==a['group_id'] and
                result.get('slots')==a['slots'] and result.get('card_entities')==selected and len(set(selected))==3,
                'v2_result_card_binding_mismatch')
        requirements=_turn(s)['result_requirements']
        if requirements['require_break']:
            require(result.get('enemy_binding_id')==op.get('enemy_binding_id') and op.get('enemy_binding_id'), 'v2_result_enemy_unbound')
        required=[c['require_critical'] if c['card_kind']=='normal' else False for c in a['semantic']]
        complete=result.get('attack_finished') is True
        if requirements.get('require_extra',True):complete=complete and result.get('extra_finished') is True
        if requirements.get('require_settlement'):
            complete=complete and result.get('battle_finished') is True and result.get('settlement_observed') is True
        outcome=evaluate_result(required,result.get('actual_critical',[]),_turn(s)['result_requirements']['require_break'],
            result.get('break_observed'),complete)
        if s.get('t1_recovery',{}).get('attack_id')==op['operation_id'] and outcome=='failed':
            raise ValueError('armed_failure_requires_local_timed_evidence')
        cur=b._retry(s,None);cur.acknowledge('attack',outcome);s['retry']=deepcopy(cur.__dict__)
        if outcome=='passed':
            # Respect saved successful stop AND the immutable bound turn range.
            if transition(s['handoff']['plan'],s['turn_index'])['on_success']=='stop' or s['turn_index']+1>=s['requested_scope']['last_turn']:
                s.update(phase='succeeded',reason='plan_success_stop')
            else:s.update(phase='paused',reason='v2_next_turn_not_in_this_trial')
        elif outcome=='failed':
            pause=s['handoff']['plan'].get('recovery',{}).get('failed_attempt')=='pause_for_review'
            s.update(phase='paused' if pause or cur.phase!='retreat_required' else 'reentry_required',
                reason='plan_pause_failed_attempt' if pause else 'v2_failure_recovery_pending_D')
        else:s.update(phase='paused',reason='v2_attack_result_unknown')
        s['native_v2_snapshot']=None;s['card_snapshot']=None;s['card_generation']+=1
    else:raise ValueError('v2_effect_semantics_unsupported')
    s['native_v2_observation']=deepcopy(frame);s['pending_operation']=None;s['state_version']+=1
    stop=s.get('supervised_trial',{}).get('authorization',{}).get('stop_at',{})
    if stop.get('kind')=='after_effect' and stop.get('action_ref')==a.get('source_action_id',a.get('group_id',kind)) and s['phase'] not in ('succeeded','stopped'):
        s.update(phase='paused',reason='supervised_effect_stop')
    if s.get('pause_requested') and s['phase'] not in ('succeeded','stopped'):s.update(phase='paused',reason='pause_at_boundary')
    receipt=dict(status='effect_committed',cursor_advanced=s['cursor']!=before,effect_confirmed=True,
        semantic_effect_verified=True,
        operation_id=op['operation_id'],frame_id=frame['frame_id'],cursor=s['cursor'],outcome=outcome,
        phase=s['phase'],clock=runtime.session.clock(),production_accepted=False)
    op.update(status='effect_confirmed',native_v2_commit=dict(frame_sha=digest(frame),receipt=receipt))
    if kind=='skill' and master_observation is not None:receipt['master_effect_observation']=master_observation
    b.store.save_operation(db,op);b.store.save(db,s)
    b.store.event(db,'native_v2_effect_committed',receipt=receipt,used_actions=s['used_actions'],retry=s['retry'])
    return receipt
