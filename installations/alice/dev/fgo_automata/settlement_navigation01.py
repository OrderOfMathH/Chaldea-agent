"""Result navigation on the original entry tickets, after a completed episode.

No input loop, replayed battle progress, resource choice, or inferred page turn.
Pixel controls are supplied by the current frame's registered reader.
"""
from copy import deepcopy
from execution_native import require

LEAVES=('settlement_next','decline_friend_request','repeat_quest')
PAGES=('bond','exp','loot','friend_request','continue')


def completed_parent(service,task_id,state):
    """Resolve the existing generation's completed predecessor, not a new grant."""
    if state.get('unstarted_settlement'):
        from execution_unstarted_settlement import inherited_source
        return inherited_source(service,task_id,state)
    from task_runs import assert_settled
    with service.registry.connect() as db:
        child=service._row(db,task_id)
    if child.get('completed_batch_origin') and child.get('run_generation')==0:
        from completed_batch06 import validate_source
        source=validate_source(service,child)['source']
        require(state['cursor']==0 and not state['used_actions'] and not state.get('pending_operation'),
            'settlement_new_episode_progress_required')
        bridge=service._bridge(source['completed_task_id'])
        with bridge.store.connect() as db:old=bridge.store.state(db)
        return dict(task_id=source['completed_task_id'],operation_id=source['operation_id'],frame_id=source['frame_id'],
            quest_attempt_id=old['quest_attempt_id'],quest_identity=old['handoff']['plan']['quest_reentry']['quest_identity'],
            plan_sha256=old['plan_sha256'],new_plan_sha256=state['plan_sha256'],
            basis='previous_batch_committed_settlement',current_quest_title_pixels=False)
    with service.registry.connect() as db:
        require(child.get('previous_task_id'),'settlement_previous_episode_required')
        parent=service._row(db,child['previous_task_id'])
    require(child['run_family']==parent['run_family'] and
        child['run_generation']==parent['run_generation']+1 and
        child['frozen_budget']==parent['frozen_budget'] and child['binding']==parent['binding'],
        'settlement_episode_family_changed')
    require(state['cursor']==0 and not state['used_actions'] and not state.get('pending_operation'),
        'settlement_new_episode_progress_required')
    assert_settled(service,parent)
    bridge=service._bridge(parent['task_id'])
    with bridge.store.connect() as db:old=bridge.store.state(db)
    observed=old.get('native_v2_observation') or {};result=observed.get('attack_result') or {}
    op=bridge.get_operation(observed.get('operation_id')) if observed.get('operation_id') else None
    receipt=(op or {}).get('native_v2_commit',{}).get('receipt',{})
    require(op and op['status']=='effect_confirmed' and op['action']['kind']=='attack' and
        receipt.get('phase')=='succeeded' and receipt.get('outcome')=='passed' and
        result.get('operation_id')==op['operation_id'] and result.get('settlement_observed') is True and
        old['plan_sha256']==state['plan_sha256'],'settlement_completed_attack_required')
    return dict(task_id=parent['task_id'],operation_id=op['operation_id'],frame_id=observed['frame_id'],
        quest_attempt_id=old['quest_attempt_id'],quest_identity=old['handoff']['plan']['quest_reentry']['quest_identity'],
        basis='previous_episode_committed_settlement',current_quest_title_pixels=False)


def origin(runtime):
    from task_service import TaskService
    service=TaskService(runtime.bridge.store.directory.parent.parent)
    return completed_parent(service,runtime._state()['task_id'],runtime._state())


def page(frame):
    require(frame.get('field_evidence',{}).get('settlement_page')==frame['frame_id'] and
        frame.get('settlement_page') in PAGES,'current_settlement_page_required')
    return frame['settlement_page']


def binding(entry,ticket,frame):
    require(entry.state.get('previous_settlement'),'settlement_previous_episode_required')
    p=page(frame)
    require(p==ticket['target']['page'],'settlement_page_changed_before_input')
    role=ticket['kind']
    require((role=='settlement_next' and p in ('bond','exp','loot')) or
        (role=='decline_friend_request' and p=='friend_request') or
        (role=='repeat_quest' and p=='continue'),'settlement_control_does_not_match_page')
    return dict(quest_identity=ticket['quest_identity'],page=p)


def observe(entry,frame,now_ms):
    """After original freshness/context checks; one current control per ticket."""
    s=entry.state;require(s.get('previous_settlement'),'settlement_previous_episode_required')
    pending=s.get('pending');scene=frame.get('scene')
    if pending:
        require(pending['kind'] in LEAVES,'settlement_unrelated_pending_operation')
        if pending['dispatch_state']=='requested':return entry.pause('new_frame_before_dispatch_review_required')
        if pending['dispatch_state']!='awaiting_effect':return entry.pause('dispatch_outcome_uncertain')
        if frame['captured_ms']<=pending['dispatch_ms']:return entry.view('awaiting_fresh_settlement_poststate')
        if pending['kind']=='repeat_quest':
            if scene!='support_list':return entry.view('awaiting_same_quest_support')
            s['repeat_support']=dict(action=deepcopy(pending),frame_id=frame['frame_id'],scene='support_list')
            s['pending']=None;s['phase']='support'
            entry.record('effect_observed',action_id=pending['action_id'],frame_id=frame['frame_id'],scene=scene)
            entry.save();return entry.view('same_quest_support_observed')
        if scene!='battle_result':return entry.view('awaiting_identified_settlement_page')
        p=page(frame)
        if p==pending['target']['page']:return entry.view('awaiting_settlement_page_change')
        s['pending']=None;s['phase']='settlement'
        entry.record('effect_observed',action_id=pending['action_id'],frame_id=frame['frame_id'],scene=scene,page=p)
        entry.save();return entry.view('settlement_page_change_observed')
    require(scene=='battle_result','current_settlement_scene_required')
    p=page(frame)
    role='repeat_quest' if p=='continue' else 'decline_friend_request' if p=='friend_request' else 'settlement_next'
    # control_point in the original native adapter requires this exact current
    # role/binding and a positive enabled control before it can dispatch.
    return entry._action(role,frame,'support_list' if role=='repeat_quest' else 'battle_result',
        'support' if role=='repeat_quest' else 'settlement',page=p)


def consume(runtime,frame):
    if getattr(runtime,'entry_session',None) is None:
        result=runtime.begin_entry(frame,initial=True)
        return dict(stage='settlement_navigation',result=result)
    result=runtime.observe_entry(frame);ticket=result.get('action')
    if ticket and ticket['dispatch_state']=='requested':result=runtime.dispatch_entry(ticket['action_id'])
    return dict(stage='settlement_navigation',result=result)


def project_fields(packet):
    """Map positive same-frame pixel leaves; no predicted next-page controls."""
    from t1_event_evidence03 import get
    require(get(packet,'scene')=='battle_result' and get(packet,'settlement.visible') is True,
        'current_settlement_scene_required')
    p=get(packet,'settlement.page');require(p in PAGES,'current_settlement_page_required')
    key=('settlement.repeat.control' if p=='continue' else
        'settlement.skip_friend.control' if p=='friend_request' else 'settlement.touch.control')
    role='repeat_quest' if p=='continue' else 'decline_friend_request' if p=='friend_request' else 'settlement_next'
    require(get(packet,key) is True,'current_settlement_control_required')
    evidence=packet['evidence'][key]
    require(evidence['frame_id']==packet['frame_id'] and evidence['frame_sha256']==packet['frame_sha256'],
        'settlement_control_source_changed')
    return dict(scene='battle_result',settlement_page=p,field_evidence=dict(settlement_page=packet['frame_id'])),role,deepcopy(evidence)


def project(runtime,raw,encoding,pins):
    from settlement_pixels03 import SettlementPixels03
    from team_native_projection03_v1 import native_source_evidence
    from native_observation import binding_from_state
    from execution_trial import check
    with runtime.session.mutex:
        png=runtime.validate_frame(raw);state=runtime._check();check(runtime)
        source=native_source_evidence(runtime.session,raw,png)
        report=SettlementPixels03().read(raw['original_path'],frame_id=raw['frame_id'],context=binding_from_state(state))
        require(report['frame_sha256']==raw['sha256'],'settlement_current_png_changed')
        entry=getattr(runtime,'entry_session',None)
        pending=(entry.state.get('pending') or {}) if entry else {}
        if not report['values'].get('settlement.visible') and pending.get('kind')=='repeat_quest':
            from owned_task_loop import project_support
            return project_support(runtime,raw,encoding,pins)
        fields,role,evidence=project_fields(report)
        quest=state['handoff']['plan']['quest_reentry']['quest_identity']
        clock={k:raw['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=raw['capture_started']['now_ms'],published_ms=raw['consumer_readable']['now_ms'])
        value=dict(fields,schema_version='automata-native-observation-2',frame_id=raw['frame_id'],owned_frame=deepcopy(raw),
            binding=binding_from_state(state),clock=clock,resolution=raw['resolution'],region='JP',
            quest_identity=quest,quest_identity_source=dict(kind='previous_episode_route_reference',visual_verified=False),
            source_evidence=source,settlement_report=report,source='owned_current_settlement_pixels',production_accepted=False,
            controls=[dict(role=role,frame_id=raw['frame_id'],enabled=True,rect=evidence['roi_original_xyxy'],
                binding=dict(quest_identity=quest,page=fields['settlement_page']),evidence_id=evidence['evidence_id'])])
        runtime.validate_frame(raw);check(runtime);runtime._pin_native(value)
        return value


REVIEW_KINDS=('settlement_page_changed','repeat_support')


def review_contract(action,kind):
    repeat=kind=='repeat_support'
    require(kind in REVIEW_KINDS and action and action.get('dispatch_state')=='awaiting_effect' and
        action.get('kind') in (('repeat_quest',) if repeat else ('settlement_next','decline_friend_request')) and
        action.get('after_scene')==('support_list' if repeat else 'battle_result') and
        action.get('next_phase')==('support' if repeat else 'settlement') and
        action.get('target',{}).get('page') in (('continue',) if repeat else ('bond','exp','loot','friend_request')),
        'settlement_review_original_returned_ticket_required')
    return (kind+'_verified','support' if repeat else 'settlement','owned_verified_'+kind)


def load_review_reader(kind):
    if kind=='repeat_quest':
        from execution_player_restore import load_reader
        return load_reader()
    from settlement_pixels03 import SettlementPixels03,HERE
    import hashlib
    reader=SettlementPixels03()
    return reader,dict(module='settlement_pixels03',assets_sha256=hashlib.sha256((HERE/'templates.json').read_bytes()).hexdigest())


def review_report(reader,frame,plan,entry,kind):
    if kind=='repeat_support':
        from execution_player_restore import pixel_report
        return pixel_report(reader,frame,plan,entry)
    from t1_event_evidence03 import get
    raw=reader.read(frame['original_path'],frame_id=frame['frame_id'],context={})
    evidence={}
    for field,key in (('scene','scene'),('settlement_page','settlement.page')):
        source=raw.get('evidence',{}).get(key) or {}
        evidence[field]=dict(source,current_png_sha256=source.get('frame_sha256'),roi=source.get('roi_xyxy'))
    return dict(source_png_sha256=raw['frame_sha256'],scene=get(raw,'scene'),
        settlement_page=get(raw,'settlement.page'),settlement_report=raw,evidence=evidence)
