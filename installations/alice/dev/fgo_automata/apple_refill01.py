"""Blue apple leaves on the original ReentrySession; no transport or executor.

Item104 is Chaldea Item.blueAppleId / RecoverId.blueApple. The configured
maximum is explicit; ordinary zero-refill scopes remain unable to use a fruit.
Native page/item/count/AP calibration is required separately before live use.
"""
from copy import deepcopy
from execution_native import require

SCHEMA='automata-apple-refill-1'
ITEM_ID=104
LEAVES=('ap_refill_scroll','select_apple','confirm_apple')


def policy(authorization):
    p=authorization.get('apple_refill')
    require(isinstance(p,dict) and set(p)=={'item_id','max_count'} and
        type(p['item_id']) is int and p['item_id']==ITEM_ID and
        type(p['max_count']) is int and 0<p['max_count']<=3,'explicit_blue_apple_policy_required')
    costs=authorization['costs'];limits=authorization['leaf_limits']
    require(0<costs['refills']<=p['max_count'] and costs['quartz']==costs['command_spells']==0 and
        0<limits.get('confirm_apple',0)<=costs['refills'],'apple_scope_count_or_cost_mismatch')
    return deepcopy(p)


def current(frame,key):
    require(frame.get('field_evidence',{}).get(key)==frame['frame_id'],'current_apple_field_required:'+key)
    return frame.get(key)


def ap_value(frame):
    value=current(frame,'ap_current')
    require(type(value) is int and value>=0,'current_numeric_AP_required')
    return value


def rows(frame):
    value=current(frame,'apple_rows')
    require(isinstance(value,list) and all(isinstance(row,dict) for row in value),'current_apple_rows_required')
    return value


def selected(frame):
    value=current(frame,'apple_confirmation')
    require(isinstance(value,dict) and value.get('item_id')==ITEM_ID and
        type(value.get('quantity')) is int and value['quantity']==1 and value.get('enabled') is True,
        'one_current_blue_apple_confirmation_required')
    return value


def bind(runtime):
    from execution_trial import check
    row=check(runtime);p=policy(row['authorization']);s=runtime._check()
    require((s.get('player_entry_declaration') or {}).get('declaration',{}).get('allow_apples') is True,
        'player_apple_permission_required')
    entry=getattr(runtime,'entry_session',None)
    if entry is not None:
        old=entry.state.get('apple_refill_policy')
        require(old is None or old==p,'apple_policy_changed_in_entry')
        entry.state['apple_refill_policy']=p;entry.save()
    return row


def binding(entry,ticket,frame):
    """Recheck the current physical control before the existing native guard."""
    require(entry.state.get('apple_refill_policy',{}).get('item_id')==ITEM_ID,'apple_policy_missing')
    role=ticket['kind'];target=ticket['target'];result=dict(quest_identity=ticket['quest_identity'])
    if role=='ap_refill_scroll':
        require(current(frame,'ap_scroll_available') is True,'current_AP_scroll_required')
        return result
    if role=='select_apple':
        matches=[r for r in rows(frame) if r.get('row_id')==target['row_id']]
        require(len(matches)==1 and matches[0].get('item_id')==ITEM_ID and matches[0].get('enabled') is True and
            matches[0].get('inventory')==target['inventory_before'] and type(matches[0].get('inventory')) is int and
            matches[0]['inventory']>0,'same_current_blue_apple_row_required')
        result.update(item_id=ITEM_ID,quantity=1,row_id=target['row_id'])
    elif role=='confirm_apple':
        selected(frame);opened=entry.state.get('apple_selected',{})
        require(opened.get('action',{}).get('action_id')==target.get('selection_action_id') and
            opened['action']['dispatch_state']=='awaiting_effect','original_apple_selection_return_required')
        result.update(item_id=ITEM_ID,quantity=1)
    else:raise ValueError('unsupported_apple_leaf')
    return result


def reserve_cost(runtime,ticket,frame):
    row=bind(runtime);binding(runtime.entry_session,ticket,frame)
    if ticket['kind']!='confirm_apple':
        require(row['costs_used']['refills']<row['authorization']['costs']['refills'],'apple_refill_ceiling_reached')
        return {}
    require(ticket['target'].get('item_id')==ITEM_ID and ticket['target'].get('quantity')==1,
        'only_one_blue_apple_resource_cost')
    return dict(refills=1)


def confirmation_effect(state,action,frame):
    """Returned blue-one plus observed result; never infer hidden AP/stock."""
    target=action.get('target') or {};opened=(state.get('apple_selected') or {}).get('action') or {}
    require(action.get('kind')=='confirm_apple' and action.get('dispatch_state')=='awaiting_effect' and
        target.get('item_id')==ITEM_ID and type(target.get('quantity')) is int and target['quantity']==1 and
        type(target.get('ap_before')) is int and target['ap_before']>=0 and
        type(target.get('inventory_before')) is int and target['inventory_before']>0 and
        opened.get('kind')=='select_apple' and opened.get('dispatch_state')=='awaiting_effect' and
        opened.get('action_id')==target.get('selection_action_id') and
        all(opened.get('target',{}).get(k)==target.get(k) for k in ('item_id','quantity','ap_before','inventory_before')),
        'original_blue_one_selection_and_confirmation_required')
    fid=frame['frame_id'];scene=frame.get('scene');proof=frame.get('field_evidence') or {}
    transition=(scene=='support_list' and proof.get('scene')==fid and
        proof.get('ap_recovery_closed')==fid and frame.get('ap_recovery_closed') is True)
    if transition:
        interrupted=state.get('apple_interrupted_entry') or {}
        require(interrupted.get('kind')=='repeat_quest' and interrupted.get('dispatch_state')=='awaiting_effect' and
            interrupted.get('after_scene')=='support_list' and interrupted.get('next_phase')=='support' and
            interrupted.get('quest_identity')==action.get('quest_identity') and state.get('previous_settlement'),
            'original_repeat_AP_interruption_required')
    elif scene not in ('ap_refill','support_list','quest_list'):
        return None,'awaiting_AP_recovery_poststate'
    has_ap=proof.get('ap_current')==fid and type(frame.get('ap_current')) is int
    if not transition and not has_ap:return None,'awaiting_current_numeric_AP_after_refill'
    if has_ap and ap_value(frame)<target['ap_before']+40:
        return None,'awaiting_observed_blue_apple_AP_increase'
    inventory_verified=False
    if proof.get('apple_rows')==fid:
        visible=[r for r in rows(frame) if r.get('item_id')==ITEM_ID]
        if visible:
            require(len(visible)==1 and visible[0].get('inventory')==target['inventory_before']-1,
                'current_blue_apple_inventory_conflicts_with_use')
            inventory_verified=True
    return dict(action=deepcopy(action),frame_id=fid,current_ap=frame['ap_current'] if has_ap else None,
        basis='returned_blue_confirmation_and_positive_support_page' if transition else
            'returned_one_blue_confirmation_and_current_AP_increase',
        page_transition_completed=transition,ap_increase_verified=has_ap,
        inventory_change_verified=inventory_verified),None


def apply_confirmation(state,action,frame,effect):
    state.setdefault('apple_refill_effects',[]).append(deepcopy(effect))
    state['pending']=None
    state['phase']={'ap_refill':'ap_refill','support_list':'support','quest_list':'same_quest'}[frame['scene']]
    state.pop('apple_selected',None)
    interrupted=state.get('apple_interrupted_entry')
    if interrupted and frame['scene']==interrupted['after_scene']:
        if interrupted['kind']=='repeat_quest' and frame['scene']=='support_list':
            state['repeat_support']=dict(action=deepcopy(interrupted),frame_id=frame['frame_id'],scene=frame['scene'])
        state['phase']=interrupted['next_phase'];state.pop('apple_interrupted_entry')
        return interrupted


def support_return_report(reader,frame,plan,entry):
    """Reuse the original positive Support + undimmed refresh page test.

    The refresh matcher requires NCC >= .975 and mean colour error <= 12.
    This is positive page evidence, never `AP detector returned unknown`.
    Mash runner/ap_recovery.rs also leaves Unknown pending after confirmation.
    """
    from execution_player_restore import pixel_report
    result=pixel_report(reader,frame,plan,entry)
    refresh=(result['support_report'].get('navigation03') or {}).get('refresh') or {}
    positive=result.get('scene')=='support_list' and refresh.get('present') is True
    anchor=result['evidence']['restore_anchor']
    result.update(frame_id=frame['frame_id'],ap_recovery_closed=True if positive else None,
        ap_current=None,apple_rows=None)
    result['evidence']['ap_recovery_closed']=dict(anchor,
        method='positive_Support_and_undimmed_refresh_not_missing_AP',value=True if positive else None,
        scene_evidence=deepcopy(result['evidence']['scene']),refresh=deepcopy(refresh))
    if not positive:result['scene']=None
    return result


def observe(entry,frame,now_ms):
    """Called only after the original context/freshness/dedup checks."""
    s=entry.state;p=s.get('apple_refill_policy');require(p and p['item_id']==ITEM_ID,'apple_policy_missing')
    pending=s.get('pending');scene=frame.get('scene')
    if pending and pending['kind'] not in LEAVES:
        require(pending['kind'] in ('open_same_quest','repeat_quest') and pending['dispatch_state']=='awaiting_effect' and
            scene=='ap_refill' and frame['captured_ms']>pending['dispatch_ms'],
            'non_apple_pending_requires_reconciliation')
        s['apple_interrupted_entry']=deepcopy(pending);s['pending']=pending=None
    if pending:
        if pending['dispatch_state']=='requested':return entry.pause('new_frame_before_apple_dispatch_review_required')
        if pending['dispatch_state']!='awaiting_effect':return entry.pause('apple_dispatch_outcome_uncertain')
        if frame['captured_ms']<=pending['dispatch_ms']:return entry.view('awaiting_fresh_apple_poststate')
        role=pending['kind']
        if role=='select_apple':
            if scene!='ap_refill_confirm':return entry.view('awaiting_current_apple_confirmation')
            selected(frame);s['apple_selected']=dict(action=deepcopy(pending),confirmation_frame_id=frame['frame_id'])
            s['pending']=None;s['phase']='ap_refill_confirm'
            entry.record('apple_selection_dialog_observed',action_id=pending['action_id'],frame_id=frame['frame_id'])
        elif role=='ap_refill_scroll':
            if scene!='ap_refill':return entry.view('awaiting_current_AP_list')
            rows(frame);s['pending']=None;s['phase']='ap_refill'
            entry.record('AP_list_reacquired',action_id=pending['action_id'],frame_id=frame['frame_id'],movement_verified=False)
        elif role=='confirm_apple':
            effect,waiting=confirmation_effect(s,pending,frame)
            if waiting:return entry.view(waiting)
            interrupted=apply_confirmation(s,pending,frame,effect)
            if interrupted:
                entry.record('effect_observed',action_id=interrupted['action_id'],frame_id=frame['frame_id'],scene=scene)
            entry.record('apple_refill_effect_observed',action_id=pending['action_id'],frame_id=frame['frame_id'],
                basis=effect['basis'],ap_increase_verified=effect['ap_increase_verified'])
            entry.save();return entry.view('apple_refill_effect_verified')
    if scene=='ap_refill_confirm':
        selected(frame);opened=s.get('apple_selected',{}).get('action')
        require(opened and opened['dispatch_state']=='awaiting_effect','original_apple_selection_missing')
        return entry._action('confirm_apple',frame,'ap_refill_effect','ap_refill_effect',item_id=ITEM_ID,quantity=1,
            selection_action_id=opened['action_id'],ap_before=opened['target']['ap_before'],inventory_before=opened['target']['inventory_before'])
    require(scene=='ap_refill','current_AP_list_required')
    require(len(s.get('apple_refill_effects',[]))<p['max_count'],'apple_refill_effect_ceiling_reached')
    options=[r for r in rows(frame) if r.get('item_id')==ITEM_ID]
    if not options:
        require(current(frame,'ap_scroll_available') is True,'blue_apple_not_observed')
        return entry._action('ap_refill_scroll',frame,'ap_refill','ap_refill')
    require(len(options)==1,'ambiguous_blue_apple_row')
    row=options[0];require(row.get('enabled') is True and type(row.get('inventory')) is int and row['inventory']>0,
        'blue_apple_unavailable_or_inventory_unknown')
    require(isinstance(row.get('row_id'),str) and row['row_id'],'current_apple_row_identity_required')
    return entry._action('select_apple',frame,'ap_refill_confirm','ap_refill_confirm',item_id=ITEM_ID,quantity=1,
        row_id=row['row_id'],inventory_before=row['inventory'],ap_before=ap_value(frame))


def consume(runtime,frame):
    """Original entry observe/dispatch only; no separate loop or input path."""
    bind(runtime)
    if getattr(runtime,'entry_session',None) is None:
        result=runtime.begin_entry(frame,initial=True);bind(runtime)
        return dict(stage='apple_refill',result=result)
    row=bind(runtime);entry=runtime.entry_session
    if entry.state.get('pending') is None:
        require(row['costs_used']['refills']<row['authorization']['costs']['refills'],'apple_refill_ceiling_reached')
    result=runtime.observe_entry(frame);ticket=result.get('action')
    if ticket and ticket['dispatch_state']=='requested':result=runtime.dispatch_entry(ticket['action_id'])
    return dict(stage='apple_refill',result=result)


def project_fields(packet, quest_identity):
    """Map same-frame AP pixels to the original entry fields and controls."""
    from execution_pages import digest
    from t1_event_evidence03 import known
    values=packet['values'];evidence=packet['evidence'];fid=packet['frame_id'];hsh=packet['frame_sha256']
    fields=dict(frame_id=fid,controls=[],field_evidence={})
    def observed(key):
        value=values.get(key)
        if value is None:return None
        e=evidence.get(key) or {}
        require(e.get('frame_id')==fid and e.get('frame_sha256')==hsh,'apple_pixel_source_changed:'+key)
        return deepcopy(value)
    scene=observed('scene')
    require(scene in ('ap_refill','ap_refill_confirm','support_list','quest_list'),'current_apple_scene_required')
    for key in ('scene','ap_current','apple_rows','apple_confirmation','ap_scroll_available','ap_recovery_closed'):
        value=observed(key)
        if value is not None and known(value):fields[key]=value;fields['field_evidence'][key]=fid
    controls=(('apple.select.control','select_apple'),('apple.confirm.control','confirm_apple'),
        ('apple.scroll.control','ap_refill_scroll'))
    for key,role in controls:
        if observed(key) is not True:continue
        b=dict(quest_identity=quest_identity)
        if role=='select_apple':
            require(scene=='ap_refill','apple_control_scene_changed');ap_value(fields)
            options=[r for r in rows(fields) if r.get('item_id')==ITEM_ID]
            require(len(options)==1,'ambiguous_blue_apple_row')
            row=options[0]
            require(row.get('enabled') is True and type(row.get('inventory')) is int and row['inventory']>0 and
                isinstance(row.get('row_id'),str) and row['row_id'],'blue_apple_unavailable_or_inventory_unknown')
            require(evidence[key].get('row_id')==row['row_id'],'apple_control_row_changed')
            b.update(item_id=ITEM_ID,quantity=1,row_id=row['row_id'])
        elif role=='confirm_apple':
            require(scene=='ap_refill_confirm','apple_control_scene_changed');selected(fields)
            b.update(item_id=ITEM_ID,quantity=1)
        else:
            require(scene=='ap_refill' and current(fields,'ap_scroll_available') is True,'current_AP_scroll_required')
        e=evidence[key]
        control=dict(role=role,binding=b,frame_id=fid,enabled=True,rect=deepcopy(e['roi_original_xyxy']),
            evidence_id=digest(dict(frame=hsh,field=key,evidence=e)))
        if role=='ap_refill_scroll':control['gesture']=deepcopy(e['gesture'])
        fields['controls'].append(control)
    return fields


def project(runtime,raw,report):
    """Publish an already-read AP report; no second scan or separate executor."""
    from team_native_projection03_v1 import native_source_evidence
    from native_observation import binding_from_state
    from execution_trial import check
    with runtime.session.mutex:
        png=runtime.validate_frame(raw);state=runtime._check();check(runtime)
        require(report['frame_id']==raw['frame_id'] and report['frame_sha256']==raw['sha256'],'apple_current_png_changed')
        source=native_source_evidence(runtime.session,raw,png)
        quest=state['handoff']['plan']['quest_reentry']['quest_identity']
        pending=(getattr(runtime,'entry_session',None).state.get('pending') or {}) if getattr(runtime,'entry_session',None) else {}
        if pending.get('kind')=='confirm_apple' and report['values'].get('scene') is None:
            from execution_player_restore import load_reader
            reader,_=load_reader()
            recovered=support_return_report(reader,raw,state['handoff']['plan'],runtime.entry_session.state)
            if recovered['ap_recovery_closed'] is True:
                report=deepcopy(report)
                for key in ('scene','ap_recovery_closed'):
                    e=recovered['evidence'][key]
                    report['values'][key]=recovered[key]
                    report['evidence'][key]=dict(e,frame_id=raw['frame_id'],frame_sha256=raw['sha256'],
                        roi_original_xyxy=e['roi'])
                report['support_return_report']=recovered
        fields=project_fields(report,quest)
        # A returned input may still show its old page. Observe it without
        # another input; the original consumer owns the transition.
        waiting=(pending.get('kind')=='confirm_apple' or
            pending.get('kind')=='select_apple' and fields['scene']=='ap_refill')
        if not waiting:
            roles={c['role'] for c in fields['controls']}
            wanted={'confirm_apple'} if fields['scene']=='ap_refill_confirm' else {'select_apple','ap_refill_scroll'}
            require(len(roles & wanted)==1,'current_apple_control_unknown')
        clock={k:raw['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=raw['capture_started']['now_ms'],published_ms=raw['consumer_readable']['now_ms'])
        value=dict(fields,schema_version='automata-native-observation-2',owned_frame=deepcopy(raw),
            binding=binding_from_state(state),clock=clock,resolution=raw['resolution'],region='JP',
            quest_identity=quest,quest_identity_source=dict(kind='original_entry_route_reference',visual_verified=False),
            source_evidence=source,apple_report=deepcopy(report),source='owned_current_apple_pixels',production_accepted=False)
        runtime.validate_frame(raw);check(runtime);runtime._pin_native(value)
        return value
