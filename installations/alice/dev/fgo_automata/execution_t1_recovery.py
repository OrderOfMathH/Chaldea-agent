"""T1 adapter over original monitors, restore operations, Store and sole owner.

No worker, connection, model or second recovery cursor. Scoped trials are not
global SL acceptance. All evidence must originate in the current owned frame.
"""
from copy import deepcopy
import json
from execution_native import require, finite, cards_and_np, control_point
from execution_pages import digest
from execution_local import LocalAttackObserver, recovery_review, single_boss_requirements
from critical_close import LocalCloseController
from critical_monitor import verify_recovery
from device_session import PACKAGE, DeviceError

from recovery_auth06 import (SCHEMA as RECOVERY_AUTH06_SCHEMA, lifecycle_install_guard, lifecycle_guard)

IDENTITY=('instance_identity','serial','android_boot_id','package')
PROGRESS=('cursor','used_actions','retry')


def recovery_lifecycle_proof(r, frame):
    """Read original close/launch and collector-rebind receipts; never rebind here."""
    s,trial=check(r);row=s['t1_recovery'];before=row['frame'];old=before['owned_frame'];new=frame['owned_frame']
    r.validate_frame(new)
    require(old['device_session_id']==new['device_session_id']==r.session.session_id,'recovery_device_session_changed')
    require(all(old['binding'].get(k)==new['binding'].get(k) for k in IDENTITY),'recovery_stable_device_changed')
    require(all(before['clock'].get(k)==frame['clock'].get(k) for k in ('host_id','boot_id','domain_id','source','unit')),
            'recovery_clock_domain_changed')
    generation=old['lifecycle_generation'];previous=before.get('collector');original=deepcopy(previous);request_ids=[]
    with r.bridge.store.connect() as db:
        events=[json.loads(x[0]) for x in db.execute("SELECT body FROM events WHERE body LIKE '%collector_lifecycle_rebound%' ORDER BY seq")]
    for action,status in (('close','app_closed_observed'),('launch','app_present_observed')):
        rid=row['restore_id']+':'+action;request_ids.append(rid);command=trial['requests'].get(rid) or {};receipt=row.get(action)
        require(command.get('status')=='returned' and receipt and command.get('receipt')==receipt and
                receipt.get('status')==status,'recovery_lifecycle_return_missing:'+action)
        generation+=1
        require(receipt.get('lifecycle_generation')==generation and
                all(receipt['binding'].get(k)==old['binding'].get(k) for k in IDENTITY),'recovery_lifecycle_binding_changed')
        require(receipt['binding'].get('app_pids')==[] if action=='close' else bool(receipt['binding'].get('app_pids')),
                'recovery_process_absence_or_launch_missing')
        if previous is not None:
            matches=[x for x in events if x.get('event')=='collector_lifecycle_rebound' and x.get('request_id')==rid]
            require(len(matches)==1,'recovery_collector_rebind_receipt_missing')
            change=matches[0];a=change['before']['identity'];b=change['after']['identity']
            keys=('collector_id','capture_session_id','generation','device_session_id')
            require(all(a.get(k)==previous.get(k) for k in keys) and
                    change['lifecycle_receipt']==receipt and b.get('generation')==generation and
                    all(a.get(k)==b.get(k) for k in keys if k!='generation'), 'recovery_collector_rebind_changed')
            previous=b
    require(new['lifecycle_generation']==generation and new['binding']==row['launch']['binding'] and
            frame['clock']['captured_ms']>trial['requests'][request_ids[-1]]['clock']['now_ms'],
            'recovery_frame_precedes_launch_or_binding_changed')
    current=frame.get('collector')
    require((previous is None and current is None) or previous is not None and current is not None and
        all(previous.get(k)==current.get(k) for k in ('collector_id','capture_session_id','generation','device_session_id')) and
        s.get('collector_binding',{}).get('identity')==previous,'recovery_current_collector_changed')
    return dict(before=deepcopy(original),after=deepcopy(current),request_ids=request_ids,
        before_device=deepcopy(old['binding']),after_device=deepcopy(new['binding']),
        deadline_ms=trial['authorization']['expires_ms'],launch_requested_ms=trial['requests'][request_ids[-1]]['clock']['now_ms'])


def authorize(r, a):
    with r.session.mutex, r.bridge.store.transaction() as db:
        s=r._check();a=deepcopy(a);now=r.session.clock()
        require(not s.get('result_review_only'),'review_task_cannot_authorize_recovery')
        require(a.get('schema')=='automata-t1-lifecycle-trial-1','lifecycle_trial_schema')
        require(a.get('task_binding')==r.task_binding and a.get('scope')==r.scope and
                a.get('owner')==r.session.lease.owner and a.get('device')==r.session.binding,'lifecycle_trial_binding')
        require(a.get('clock')=={k:now[k] for k in ('host_id','boot_id','domain_id','unit')},'lifecycle_trial_clock')
        require(finite(a.get('expires_ms')) and now['now_ms']<a['expires_ms']<=now['now_ms']+600000,'lifecycle_trial_expiry')
        require(a.get('operator') and a.get('authorization_ref'),'explicit_lifecycle_authorization_required')
        require(a.get('evidence_kind')==('offline_fixture' if r.mode=='offline' else 'supervised_real'),'lifecycle_trial_source')
        require(set(a.get('limits',{}))=={'close','launch'} and all(type(x) is int and 0<=x<=100 for x in a['limits'].values()),'bounded_lifecycle_limits')
        require(a.get('stop_at') in ('absence','launch','reconciled'),'lifecycle_stop_point')
        require(a.get('failure_branch') in ('critical','break','either','probe'),'explicit_failure_branch')
        if r.mode!='offline':
            from execution_trial import check
            check(r);require(s['mode']=='supervised_trial','supervised_task_required')
        lifecycle_install_guard(r,a,s)
        old=s.get('t1_lifecycle_trial')
        if old:
            require(old['authorization']==a,'lifecycle_trial_immutable');return deepcopy(old)
        row=dict(authorization=a,sha256=digest(a),used=dict(close=0,launch=0),requests={},rebound_device=None)
        s['t1_lifecycle_trial']=row;r.bridge.store.save(db,s)
        r.bridge.store.event(db,'t1_lifecycle_authorized',trial=row,clock=now,production_accepted=False)
        return deepcopy(row)


def check(r):
    s=r._check();row=s.get('t1_lifecycle_trial');require(row is not None,'t1_lifecycle_trial_required')
    a=row['authorization'];now=r.session.clock()
    require(row['sha256']==digest(a) and a['task_binding']==r.task_binding and a['scope']==r.scope and
            a['owner']==r.session.lease.owner,'lifecycle_trial_changed')
    require(a['clock']=={k:now[k] for k in ('host_id','boot_id','domain_id','unit')} and
            now['now_ms']<=a['expires_ms'],'lifecycle_trial_expired')
    require(all(a['device'][k]==r.session.binding[k] for k in IDENTITY),'recovery_device_boot_changed')
    require(r.session.binding==a['device'] or r.session.binding==row['rebound_device'],'unapproved_pid_display_change')
    return s,row


def checkpoint(r, frame):
    r.validate_native_source(frame);s=r._state()
    from native_observation import binding_from_state
    require(frame['binding']==binding_from_state(s),'recovery_current_binding_required')
    require(frame.get('scene') in ('battle_attack_marker','battle_cards'),'recovery_wrong_page')
    needed=('hp','np','cooldowns','effects','enemy','party_slots','observed_used_skills','quest_identity')
    require(frame.get('recovery_complete') is True and all(frame.get(k) is not None and
            frame.get('field_evidence',{}).get(k)==frame['frame_id'] for k in needed),'recovery_fields_incomplete')
    cards_and_np(frame)
    require(frame['observed_used_skills']==s['used_actions'],'observed_used_skills_mismatch')
    require(all(x in frame['cooldowns'] for x in s['used_actions']),'used_skill_cooldowns_missing')
    e=frame['enemy'];require(e.get('count')==1 and e.get('binding_id') and e.get('identity_ref') and finite(e.get('hp')) and
        type(e.get('bars')) is int and e['bars']>=0,'recovery_enemy_hp_bars_unknown')
    require(frame['quest_identity']==s['handoff']['plan']['quest_reentry']['quest_identity'],'recovery_quest_mismatch')
    result=dict(source='manual_annotation' if r.mode=='offline' or frame['source']=='supervised_pixel_review' else 'verified_fusion',
        phase='player_command',evidence_id=frame['frame_id'],complete=True,frame_id=frame['frame_id'],
        captured_ms=frame['clock']['captured_ms'],session_id=s['session_id'],plan_sha256=s['plan_sha256'],
        quest_attempt_id=s['quest_attempt_id'],party_generation=s['party_generation'],card_generation=s['card_generation'],
        wave=frame['battle_context']['wave'],turn=frame['battle_context']['turn'],party=sorted(frame['party_slots']),
        used_skills=deepcopy(frame['observed_used_skills']),cards=[c['owner']+':'+c['color'] for c in frame['cards']])
    for k in needed:
        if k!='observed_used_skills':result[k]=deepcopy(frame[k])
    require(verify_recovery(result,result,r.session.clock()['now_ms'])['verified'],'recovery_checkpoint_invalid')
    require(recovery_review(result,dict(result,party_generation=s['party_generation']+1,
        card_generation=s['card_generation']+1),r.session.clock()['now_ms'],
        {k:s[k] for k in PROGRESS},{k:s[k] for k in PROGRESS})['verified'],'recovery_checkpoint_incomplete')
    return result


def arm(r, operation_id, frame, policy):
    """Before any card input: freeze actual checkpoint, never inferred plan HP."""
    with r.session.mutex, r.bridge.store.transaction() as db:
        s,_=check(r);op=r.bridge.store.operation(db,operation_id=operation_id)
        roles=[x['role'] for x in (op or {}).get('native_steps',[])]
        require(op and s['pending_operation']==operation_id and op['action']['kind']=='attack' and
            op['status'] in ('intent','dispatched') and roles in ([],['attack_open']),'pre_attack_intent_required')
        require(s['requested_scope']['first_turn']==s['requested_scope']['last_turn']==1 and s['turn']==1 and
            not s['handoff']['plan'].get('status_rules'),'T1_recovery_only_no_v3')
        require(all(x['card_kind']=='normal' and x['require_critical'] is True for x in op['action']['semantic']),
            'T1_three_required_normal_cards_only')
        require(set(policy)=={'confidence','stable_frames','stable_ms','max_gap_ms','max_age_ms','deadline_ms','exit_timeout_ms','close_not_after_ms'},'explicit_recovery_timing_policy')
        require(0<policy['max_age_ms']<=1500 and finite(policy['close_not_after_ms']) and
            r.session.clock()['now_ms']<policy['close_not_after_ms']<=s['t1_lifecycle_trial']['authorization']['expires_ms'],
            'bounded_current_close_deadline_required')
        cp=checkpoint(r,frame);require((cp['wave'],cp['turn'])==(s['wave'],s['turn']),'pre_attack_wave_turn_mismatch')
        require(cp['enemy']['binding_id']==op.get('enemy_binding_id'),'pre_attack_boss_binding_changed')
        context=dict(session_id=s['session_id'],attempt_id=operation_id,wave=s['wave'],turn=s['turn'],started_ms=r.session.clock()['now_ms'])
        baseline=dict(context,source=cp['source'],phase='pre_attack',captured_ms=frame['clock']['captured_ms'],
            enemy_binding_id=cp['enemy']['binding_id'],enemies={cp['enemy']['slot']:dict(value=cp['enemy']['bars'],confidence=1,evidence_id=frame['frame_id'])})
        req=single_boss_requirements(s['handoff']['plan']['turns'][0],op['action']['group_id'],cp['enemy'])
        old=s.get('t1_recovery')
        require(not old or old.get('commit') or old.get('attack_id')==operation_id,'unresolved_recovery_exists')
        if old and old.get('attack_id')==operation_id:raise ValueError('recovery_already_armed')
        row=dict(attack_id=operation_id,checkpoint=cp,progress={k:deepcopy(s[k]) for k in PROGRESS},
            policy=deepcopy(policy),context=context,baseline=baseline,requirements=req,frame=deepcopy(frame),
            failure=None,restore_id=None,commit=None,close=None,launch=None)
        # Construct the original monitors now to reject malformed timing before input.
        make_observer(r,row)
        s['t1_recovery']=row;r.bridge.store.save(db,s)
        r.bridge.store.event(db,'t1_recovery_armed',checkpoint=row,clock=r.session.clock())
        return dict(status='armed',operation_id=operation_id,production_accepted=False)


def make_observer(r,row):
    p=row['policy'];context=row['context']
    adapter=OwnedCloseLeaf(r)
    controller=LocalCloseController(r.bridge.store.directory/('t1-close-'+row['attack_id']),adapter,context,
        dry_run=False,max_age_ms=p['max_age_ms'],exit_timeout_ms=p['exit_timeout_ms'],
        clock=lambda:r.session.clock()['now_ms'],cancel=r.session.cancel,
        owner_guard=lambda:r.session.lease.held(),stop_check=lambda:r.bridge.store.stop_file.exists(),
        scoped_dispatch=lambda request:check_close(r,request))
    op=r.bridge.get_operation(row['attack_id'])
    observer=LocalAttackObserver(context,[x['owner_ref'] for x in op['action']['semantic']],row['requirements'],
        row['baseline'],p,controller,lambda:r.bridge.store.stop_file.exists() or r.session.cancel.is_set())
    observer.critical.max_gap_ms=p['max_gap_ms'];observer.critical.deadline_ms=p['deadline_ms']
    r._t1_observer=observer
    return observer


def check_close(r, request):
    s,_=check(r);row=s['t1_recovery'];p=row['policy'];now=r.session.clock()['now_ms']
    require(row['failure'] and row['failure']['request']==request,'persisted_current_failure_required')
    require(now<=p['close_not_after_ms'] and 0<=now-request['captured_ms']<=p['max_age_ms'],'close_deadline_or_freshness_exceeded')
    require(s['phase'] not in ('stopped','uncertain','reentry_required'),'recovery_not_actionable')


class OwnedCloseLeaf:
    """LocalCloseController facade; all commands stay inside DeviceSession."""
    def __init__(self,r):self.r=r
    def app(self,action,before_dispatch):
        require(action=='close','close_leaf_only')
        return lifecycle(self.r,'close',before_dispatch)
    def state(self):
        row=self.r._state()['t1_recovery'];require(row['close'] and row['close']['status']=='app_closed_observed','successful_process_query_required')
        return dict(pids=row['close']['binding']['app_pids'])


def feed(r, frame, kind):
    """Synchronous local observer entry, never exposed as model decision logic."""
    with r.session.mutex:
        s,_=check(r);row=s.get('t1_recovery');require(row is not None,'recovery_not_armed')
        if row['failure']:return dict(status='already_recorded',failure=deepcopy(row['failure']),close=row['close'])
        r.validate_native_source(frame)
        from native_observation import binding_from_state
        require(frame['binding']==binding_from_state(s),'failure_current_binding_required')
        op=r.bridge.get_operation(row['attack_id'])
        require(s['pending_operation']==op['operation_id'] and op['status']=='returned','dispatched_attack_required')
        require(frame['battle_context']==dict(wave=s['wave'],turn=s['turn']),'failure_wave_turn_changed')
        require(kind in ('critical','break'),'T1_failure_kind_unsupported')
        require(s['t1_lifecycle_trial']['authorization']['failure_branch'] in (kind,'either'),'failure_branch_not_authorized')
        field='critical_observation' if kind=='critical' else 'completion_observation'
        o=deepcopy(frame.get(field,{}))
        require(frame.get('field_evidence',{}).get(field)==frame['frame_id'] and
            o.get('frame_id')==frame['frame_id'] and o.get('captured_ms')==frame['clock']['captured_ms'],'failure_not_current_pixels')
        require(all(o.get(k)==v for k,v in row['context'].items() if k!='started_ms'),'failure_event_mismatch')
        require(o.get('source')==row['checkpoint']['source'],'failure_source_mismatch')
        if kind=='critical':
            pos=o.get('position');selected=[x['binding']['entity_id'] for x in op['native_steps'] if x['role'].startswith('card_')]
            require(type(pos) is int and 1<=pos<=3 and len(selected)==3 and
                o.get('card_entity_id')==selected[pos-1],'failure_card_entity_mismatch')
        else:
            require(o.get('enemy_binding_id')==row['checkpoint']['enemy']['binding_id'],'failure_boss_mismatch')
            require(o.get('coverage',{}).get('complete') is True and o['coverage'].get('occluded') is False,
                'break_complete_coverage_required')
        observer=getattr(r,'_t1_observer',None)
        require(observer is not None,'observer_restart_requires_reconciliation')
        # Persist confirmed failure BEFORE the synchronous local close request.
        original=observer.close.request
        def durable_close(request):
            acknowledge_failure(r,frame,kind,request)
            if r._state()['phase']=='reentry_required':return dict(status='exhausted_reentry_required',game_actions=0)
            return original(request)
        observer.close.request=durable_close
        try:
            value=observer.feed_critical(o,r.session.clock()['now_ms']) if kind=='critical' else observer.feed_completion(o,r.session.clock()['now_ms'])
        finally:observer.close.request=original
        with r.bridge.store.transaction() as db:
            state=r.bridge.store.state(db);state['t1_recovery']['last_observer_result']=deepcopy(value)
            close=value.get('close_result')
            r.bridge._sync_stop(db,state)
            if close and close['status'] not in ('process_absent_observed','exhausted_reentry_required') and state['phase'] not in ('stopped','uncertain'):
                state.update(phase='paused',reason='t1_close_not_confirmed_reconcile')
            r.bridge.store.save(db,state);r.bridge.store.event(db,'t1_local_result',result=value,clock=r.session.clock())
        return value


def acknowledge_failure(r, frame, kind, request):
    from core import uid
    with r.bridge.store.transaction() as db:
        s=r._check();row=s['t1_recovery'];require(not row['failure'],'duplicate_failure')
        op=r.bridge.store.operation(db,operation_id=row['attack_id'])
        require(s['pending_operation']==op['operation_id'],'failure_operation_changed')
        cur=r.bridge._retry(s,None)
        if kind=='probe':
            require(op['status'] in ('intent','dispatched') and
                [x['role'] for x in op.get('native_steps',[])] in ([],['attack_open']),'probe_no_dispatched_attack')
        else:cur.acknowledge('attack','failed')
        s['retry']=deepcopy(cur.__dict__)
        receipt=dict(status='window_probe' if kind=='probe' else 'local_failure_committed',kind=kind,
            request=deepcopy(request),clock=r.session.clock(),frame_id=frame['frame_id'])
        row['failure']=receipt;row['restore_progress']={k:deepcopy(s[k]) for k in PROGRESS}
        cancelled='cancelled_before_card_input' if op.get('native_steps') else 'cancelled_before_dispatch'
        op.update(status=cancelled if kind=='probe' else 'effect_confirmed',native_v2_commit=dict(frame_sha=digest(frame),receipt=receipt))
        r.bridge.store.save_operation(db,op)
        s['native_v2_snapshot']=None;s['card_snapshot']=None;s['state_version']+=1
        if cur.phase=='retreat_required':
            s.update(phase='reentry_required',reason='local_reentry_required_exhausted',pending_operation=None)
        else:
            rid=uid();row['restore_id']=rid
            restore=dict(operation_id=rid,idempotency_key='t1-restore:'+op['operation_id'],status='intent',
                action=dict(kind='restore',semantic=dict(rule='same_turn_checkpoint_no_regular_replay')),
                native_steps=[],context=deepcopy(op['context']),recovery_before=deepcopy(row['checkpoint']),
                native_timing=dict(clock=deepcopy(op['native_timing']['clock']),created_ms=r.session.clock()['now_ms'],
                    deadline_ms=s['t1_lifecycle_trial']['authorization']['expires_ms']),device_dispatch=False)
            r.bridge.store.save_operation(db,restore)
            s.update(phase='recovering',reason='t1_restore_pending',pending_operation=rid)
            s['owned_runtime']['recovery_required']=True
        r.bridge.store.save(db,s);r.bridge.store.event(db,'t1_failure_committed',receipt=receipt,clock=r.session.clock())
    log=r.receipts[frame['frame_id']];r.lifecycle_timing=log;r.lifecycle_frame_id=frame['frame_id']
    log.record('decision',evidence_level='synthetic' if r.mode=='offline' else 'supervised_host',details=receipt)


def probe(r,frame):
    """Explicit lifecycle-only window trial, never labels an attack as failed."""
    with r.session.mutex:
        s,t=check(r);require(t['authorization']['failure_branch']=='probe','explicit_window_probe_scope_required')
        row=s['t1_recovery'];require(not row['failure'],'probe_already_requested')
        r.validate_native_source(frame)
        require(frame==row['frame'],'probe_requires_frozen_current_frame')
        request=dict(row['context'],captured_ms=frame['clock']['captured_ms'],reason='supervised_window_probe',
            evidence_id=frame['frame_id'],source=row['checkpoint']['source'])
        acknowledge_failure(r,frame,'probe',request)
        return lifecycle(r,'close')


def check_lifecycle_permit(r,action,expected):
    s,row=check(r);permit=getattr(r,'_lifecycle_permit',None)
    require(permit and permit['action']==action and permit['expected']==expected and
        row['requests'].get(permit['id'],{}).get('status')=='intent','owned_lifecycle_permit_required')
    if action=='close':check_close(r,s['t1_recovery']['failure']['request'])


def lifecycle(r,action,before_dispatch=None):
    with r.session.mutex:
        s,trial=check(r);row=s['t1_recovery'];require(row['restore_id'],'restore_operation_required')
        require(s['phase']=='recovering','recovery_paused_or_stopped')
        rid=row['restore_id']+':'+action
        old=trial['requests'].get(rid)
        if old:
            require(old['status']=='returned','lifecycle_uncertain_no_redispatch');return deepcopy(old['receipt'])
        require(action in ('close','launch') and trial['used'][action]<trial['authorization']['limits'][action],'lifecycle_budget_exhausted')
        if action=='launch':
            require(row['close'] and row['close']['status']=='app_closed_observed','successful_absence_required')
            require(trial['authorization']['stop_at']!='absence','trial_stops_at_absence')
        lifecycle_guard(r,action)
        prior_generation=r.generation;attachment=deepcopy(s.get('collector_binding'))
        if attachment:
            ident=attachment['identity']
            require(ident['device_session_id']==r.session.session_id and
                ident['generation']==prior_generation,'recovery_collector_owner_changed')
        expected=dict(app_pids=[] if action=='close' else None,foreground_package=None if action=='close' else PACKAGE,
            logical_display_id=None,physical_display_id=None)
        with r.bridge.store.transaction() as db:
            s=r.bridge.store.state(db);t=s['t1_lifecycle_trial'];t['used'][action]+=1
            t['requests'][rid]=dict(status='intent',clock=r.session.clock())
            r.bridge.store.save(db,s);r.bridge.store.event(db,'t1_lifecycle_intent',action=action,request_id=rid,clock=r.session.clock())
        r._lifecycle_permit=dict(id=rid,action=action,expected=expected)
        r.frames.clear();r.native_publications.clear();r.event=None
        def guard():
            check_lifecycle_permit(r,action,expected)
            if before_dispatch:before_dispatch()
        try:
            result=r.session.controlled_app(action,expected,synthetic=r.mode=='offline',before_dispatch=guard,
                timing=r.lifecycle_timing,frame_id=r.lifecycle_frame_id)
            r.generation=r.session.lifecycle_generation
            with r.bridge.store.transaction() as db:
                s=r.bridge.store.state(db);t=s['t1_lifecycle_trial'];t['rebound_device']=deepcopy(r.session.binding)
                require(s.get('collector_binding')==attachment and r.generation==prior_generation+1,
                    'recovery_collector_lifecycle_changed')
                if attachment:
                    # Original lifecycle receipt is the only authority to rebind
                    # this attached producer while restore is pending. This is
                    # not bind_monitor's general idle-session escape hatch.
                    rebound=deepcopy(attachment);rebound['identity']['generation']=r.generation
                    s['collector_binding']=rebound
                    r.bridge.store.event(db,'collector_lifecycle_rebound',request_id=rid,
                        before=attachment,after=rebound,lifecycle_receipt=deepcopy(result))
                t['requests'][rid].update(status='returned',receipt=deepcopy(result))
                s['t1_recovery'][action]=deepcopy(result);s['owned_runtime']['generation']=r.generation
                s['owned_runtime']['last_frame']=None;s['entity_bindings']=None;s['collector_watermark']=None
                s['native_v2_observation']=None;s['native_v2_snapshot']=None;s['card_snapshot']=None
                if action=='close':s['party_generation']+=1;s['card_generation']+=1
                if action=='launch':
                    op=r.bridge.store.operation(db,operation_id=s['pending_operation']);op['status']='returned'
                    op['native_return']=deepcopy(result);r.bridge.store.save_operation(db,op)
                s['state_version']+=1;r.bridge.store.save(db,s)
                r.bridge.store.event(db,'t1_lifecycle_returned',action=action,result=result,clock=r.session.clock())
            return result
        except Exception as exc:
            with r.bridge.store.transaction() as db:
                s=r.bridge.store.state(db);s['t1_lifecycle_trial']['requests'][rid].update(status='uncertain',error=str(exc))
                r.bridge._sync_stop(db,s)
                if s['phase']!='stopped':s.update(phase='uncertain',reason='t1_lifecycle_uncertain_reconcile')
                s['owned_runtime']['reconciliation_required']=True
                r.bridge.store.save(db,s);r.bridge.store.event(db,'t1_lifecycle_uncertain',error=str(exc),clock=r.session.clock())
            raise
        finally:r._lifecycle_permit=None


def navigate(r,request_id,frame):
    """One verified continue-dialog leaf on the ORIGINAL restore operation."""
    with r.session.mutex:
        s,_=check(r);row=s['t1_recovery'];require(row['launch'] and s['phase']=='recovering','restore_launch_required')
        require(s['t1_lifecycle_trial']['authorization']['stop_at']!='launch','trial_stops_at_launch')
        require(frame.get('operation_id')==row['restore_id'] and frame.get('scene')=='continue_battle' and
            frame.get('quest_identity')==row['checkpoint']['quest_identity'],'recovery_continue_page_required')
        op=r.bridge.get_operation(row['restore_id']);payload=digest(frame)
        old=next((x for x in op['native_steps'] if x['step_id']==request_id),None)
        if old:require(old['frame_sha']==payload and old['status']=='returned','navigation_uncertain_or_conflicting');return old
        r.validate_native_source(frame)
        require(not op['native_steps'],'single_continue_only_no_navigation_guess')
        point=control_point(frame,'recovery_continue',dict(quest_identity=row['checkpoint']['quest_identity'],operation_id=row['restore_id']))
        step=dict(step_id=request_id,role='recovery_continue',frame_sha=payload,status='intent',clock=r.session.clock())
        with r.bridge.store.transaction() as db:
            op['native_steps'].append(step);r.bridge.store.save_operation(db,op)
        try:
            if r.mode!='offline':
                from execution_trial import reserve
                reserve(r,request_id,'recovery_continue',None,frame,[int(x) for x in point])
                r._input_permit=dict(frame_id=frame['frame_id'],point=[int(x) for x in point])
            reply=r.runner.transport.touch_once(point,frame,lambda:check(r))
            step.update(status='returned',receipt=reply)
        except Exception as exc:
            step.update(status='uncertain',error=str(exc))
            with r.bridge.store.transaction() as db:
                state=r.bridge.store.state(db);r.bridge._sync_stop(db,state)
                if state['phase']!='stopped':state.update(phase='uncertain',reason='recovery_navigation_uncertain')
                state['owned_runtime']['reconciliation_required']=True;r.bridge.store.save(db,state)
            raise
        finally:
            r._input_permit=None
            with r.bridge.store.transaction() as db:
                op['native_steps'][-1]=step;r.bridge.store.save_operation(db,op)
                r.bridge.store.event(db,'t1_recovery_navigation',step=step,clock=r.session.clock())
        return step


def commit(r,operation_id,frame):
    """Reconcile and commit the ORIGINAL restore op exactly once; no replay."""
    with r.session.mutex, r.bridge.store.owner(), r.bridge.store.transaction() as db:
        s,_=check(r);row=s['t1_recovery'];require(operation_id==row['restore_id'],'restore_operation_mismatch')
        if row['commit']:
            require(row['commit']['frame_sha']==digest(frame),'recovery_commit_conflict');return deepcopy(row['commit']['receipt'])
        require(frame.get('operation_id')==operation_id,'recovery_frame_operation_mismatch')
        require(row['close'] and row['launch'] and s['phase']=='recovering','close_launch_not_complete')
        require(s['t1_lifecycle_trial']['authorization']['stop_at']=='reconciled','trial_stops_before_reconciliation')
        op=r.bridge.store.operation(db,operation_id=operation_id)
        require(s['pending_operation']==operation_id and op['status']=='returned','restore_not_awaiting_effect')
        lifecycle_proof=recovery_lifecycle_proof(r,frame)
        old_cards={c['entity_id'] for c in row['frame']['cards']}
        require(not old_cards.intersection(c.get('entity_id') for c in frame.get('cards',[])), 'recovery_old_card_entity_reused')
        after=checkpoint(r,frame);before=row['checkpoint'];now=r.session.clock()
        review=recovery_review(before,after,now['now_ms'],row['restore_progress'],{k:s[k] for k in PROGRESS})
        # Tracking/evidence IDs must be newly bound after launch. Compare the
        # verified stable enemy identity and actual bars/HP, not old frame IDs.
        if any(before['enemy'].get(k)!=after['enemy'].get(k) for k in ('count','identity_ref','hp','bars','slot')):
            review=dict(verified=False,reason='enemy_state_saved_or_changed',replay_allowed=False)
        classification='same_turn_verified' if review['verified'] else ('next_turn_observed' if (before['wave'],before['turn'])!=(after['wave'],after['turn']) else 'partial_or_saved_state_mismatch')
        review.update(classification=classification,server_save_point_known=False,frame_id=frame['frame_id'],lifecycle_proof=lifecycle_proof)
        level='synthetic' if r.mode=='offline' else 'supervised_host'
        r.lifecycle_timing.record('recovery_observed',evidence_level=level,details=dict(frame_id=frame['frame_id']))
        r.lifecycle_timing.record('recovery_reconciled',evidence_level=level,details=review)
        row['review']=review
        if not review['verified']:
            s.update(phase='paused',reason='t1_recovery_not_rollback:'+classification)
            r.bridge.store.save(db,s);r.bridge.store.event(db,'t1_restore_mismatch',review=review,clock=now)
            return dict(status='blocked',review=review,retry_allowed=False)
        cur=r.bridge._retry(s,None)
        if row['failure']['kind']=='probe':cur.restart_count+=1
        else:cur.acknowledge('restore','passed')
        s['retry']=deepcopy(cur.__dict__)
        s.update(phase='retry',reason='t1_recovery_committed',pending_operation=None,state_version=s['state_version']+1,
            native_v2_observation=deepcopy(frame),native_v2_snapshot=None,card_snapshot=None)
        s['owned_runtime']['recovery_required']=False
        receipt=dict(status='restore_effect_committed',operation_id=operation_id,cursor=s['cursor'],used_actions=deepcopy(s['used_actions']),
            retry=deepcopy(s['retry']),review=review,production_accepted=False,clock=now)
        row['commit']=dict(frame_sha=digest(frame),receipt=receipt);op.update(status='effect_confirmed',native_v2_commit=deepcopy(row['commit']))
        r.bridge.store.save_operation(db,op);r.bridge.store.save(db,s);r.bridge.store.event(db,'t1_restore_committed',receipt=receipt)
        return receipt
