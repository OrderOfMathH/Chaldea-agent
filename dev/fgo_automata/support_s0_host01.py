"""One independently admitted Support exposure under the original host and device locks."""
from copy import deepcopy
from contextlib import ExitStack
import hashlib
import json
import math
from pathlib import Path
import threading

from clock_contract import read_clock
from device_session import command
from execution_timing import CLOCK, valid_clock
from store import Store

DOMAINS = (*CLOCK, 'source', 'unit')


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_task(service, task, *, committing=False):
    need(not (service.path(task['task_id'])/'STOP').exists() and
         task['status'] not in ('stopped','paused','failed') and (task['status']!='completed' or committing) and
         not task.get('pause_requested') and not task.get('requires_reconciliation'), 's0_stopped')


def in_window(scope, now):
    start, end = scope['issued'], scope['expires']
    need(valid_clock(now) and all(now[k] == start[k] == end[k] for k in DOMAINS) and
         start['now_ms'] <= now['now_ms'] < end['now_ms'], 's0_window_expired_or_clock_changed')


def bind(session, device):
    session._check()
    b = session.binding
    need(session.phase == 'connected' and str(b['instance']) == str(device['instance']) and
         str(b['instance_identity'][0]) == str(device['instance']) and
         b['instance_identity'][2] == device['created_timestamp'], 's0_bound_instance_changed')
    return {'owner': deepcopy(session.lease.owner), 'device_session_id': session.session_id,
            'device_binding': deepcopy(b)}


def current(service, task, scope, session, frame, *, committing=False):
    check_task(service, task, committing=committing)
    cap = task['s0_capture']
    need(cap['binding'] == bind(session, task['s0_observation']['device_binding']) and
         session.last_frame == frame and frame['device_session_id'] == session.session_id and
         frame['binding'] == session.binding, 's0_owner_or_frame_changed')
    now = session.clock()
    in_window(scope, now)
    started = frame['capture_started']
    age = now['now_ms'] - started['now_ms']
    need(valid_clock(started) and all(now[k] == started[k] == cap['intent_at'][k] for k in DOMAINS)
         and cap['intent_at']['now_ms'] <= started['now_ms'] and 0 <= age <= 1500,
         's0_frame_expired_or_clock_changed')
    return now, age


def reserve(service, task_id, scope, *, clock=read_clock):
    with service.registry.transaction() as db:
        task = service._row(db, task_id)
        if task.get('s0_capture') or task.get('owner_launch_claimed'):
            return None
        grant = task['s0_observation']
        check_task(service, task)
        now = clock()
        in_window(scope, now)
        need(task['mode'] == 's0_observation' and scope['s0_scope_id'] == grant['scope_id'] and
             scope['user_authorization_ref'] == grant['authorization_ref'] and
             str(scope['device_config']['instance']) == grant['device_binding']['instance'] and
             scope['device_config']['capture_encoding'] == 'mumu_native_rgba_v1' and
             scope['permission'] == 'capture_calibration_only' and scope['max_frames'] == grant['max_frames'] == 1
             and grant['max_frame_age_ms'] == 1500, 's0_owner_scope_mismatch')
        budget = task['frozen_budget']
        need(budget == scope['budget'] == grant['budget'] and 0 < budget['timeout_ms'] <= 60000 and
             all(n == 0 for k,n in budget.items() if k != 'timeout_ms') and
             not task.get('session_reserved_ms') and
             0 < scope['expires']['now_ms']-scope['issued']['now_ms'] <= budget['timeout_ms'],
             's0_owner_budget_mismatch')
        if 's1_effect_review' in grant:
            need('inspect_effect_review' not in grant,'s0_conflicting_effect_reviews')
            need(budget['timeout_ms']<=30000 and grant['s1_effect_review']['request_id']!=task['request_id'],
                 's1_effect_requires_separate_bounded_read')
        if 'inspect_effect_review' in grant:
            ref=grant['inspect_effect_review']
            need(ref['parent_task_id']!=task_id and ref['review_id']!=task['request_id'] and
                 grant['device_binding']['instance']=='1','inspect_post_separate_instance_one_read_required')
        need(not db.execute('SELECT 1 FROM device_tasks LIMIT 1').fetchone(), 's0_device_task_busy')
        cap = dict(status='reserved',scope_id=grant['scope_id'],request_id=task['request_id'],
                   authorization_ref=grant['authorization_ref'],host_reserved_at=now,expires=scope['expires'],
                   input_granted=False,game_inputs=0,game_lifecycle_actions=0,automatic_retry=False)
        if 'inspect_effect_review' in grant:
            cap['source_ref']=deepcopy(grant['inspect_effect_review'])
        task.update(owner_launch_claimed=True,session_reserved_ms=budget['timeout_ms'],s0_capture=cap)
        service._save(db,task)
        return task


def review_issue(report, frame_sha):
    if not isinstance(report,dict) or report.get('source_png_sha256') != frame_sha:
        raise ValueError('s0_support_frame_changed')
    if report.get('scene') != 'support_list':
        return 's0_support_unknown'
    evidence=report.get('evidence')
    for field in ('scene','restore_anchor'):
        anchor=evidence.get(field) if isinstance(evidence,dict) else None
        if not isinstance(anchor,dict) or anchor.get('current_png_sha256') != frame_sha:
            return 's0_anchor_missing:'+field
        roi=anchor.get('roi')
        if (not isinstance(roi,list) or len(roi)!=4 or
                not all(type(v) in (int,float) and math.isfinite(v) for v in roi) or
                roi[2]<=0 or roi[3]<=0):
            return 's0_anchor_missing:'+field
    return None


def review(session, frame, plan, entry, reader, pins, fixture_reader):
    if session.runner is command:
        need(fixture_reader is None, 's0_live_reader_substitution')
        from team_native_projection03_v1 import native_source_evidence
        from execution_player_restore import pixel_report
        source = native_source_evidence(session,frame,session.sealed_png(frame))
        report = pixel_report(reader,frame,plan,entry)
        kind = 'supervised_current_pixels'
    else:
        need(frame['source'] == 'synthetic_test_double' and callable(fixture_reader),
             's0_explicit_synthetic_reader_required')
        need(hashlib.sha256(Path(frame['original_path']).read_bytes()).hexdigest() == frame['sha256'],
             's0_synthetic_bytes_changed')
        source = dict(source='synthetic_test_double', original_sha256=frame['sha256'])
        report = fixture_reader(frame)
        kind = 'synthetic_test_double'
    return dict(scene=report.get('scene'),issue=review_issue(report,frame['sha256']),report=report,reader_pins=pins,
                source_proof=source,evidence_kind=kind)


def original_effect(service, ref):
    from s1_effect_source import original
    return original(service.inspect_s1_support(ref['request_id']),ref)


def capture_consume(service, task, scope, session, plan, entry, reader, pins, fixture_reader, *, effect=None):
    task_id = task['task_id']
    with session.mutex:
        with service.registry.transaction() as db:
            t=service._row(db,task_id)
            check_task(service,t)
            cap=t['s0_capture']
            need(cap['status']=='reserved','s0_capture_claimed')
            binding=bind(session,t['s0_observation']['device_binding'])
            at=session.clock()
            in_window(scope,at)
            cap.update(status='capture_pending',binding=binding,intent_at=at)
            service._save(db,t)
        frame=session.capture()
        readable=session.clock()
        need(Path(frame['original_path']).resolve().parent == session.directory.resolve(), 's0_frame_path')
        need(frame['capture_encoding']=='native_rgba_v1', 's0_native_required')
        with service.registry.transaction() as db:
            t=service._row(db,task_id)
            t['s0_capture'].update(frame=frame,consumer_readable=readable)
            service._save(db,t)
        current(service,t,scope,session,frame)
        if effect is not None:
            if 'inspect_effect_review' in t['s0_observation']:
                from alice_inspect_post01 import review as review_effect
            else:
                from s1_effect_pixels import review as review_effect
            need(effect is not None,'s1_effect_readers_not_prepared')
            source,prepared=effect
            verified=review_effect(prepared,source,session,frame)
            try:
                return consume(service, task_id, scope, session, frame, effect=(source,verified))
            except Exception as exc:
                # A late/unknown read stays available for audit without a consumption time.
                with service.registry.transaction() as db:
                    t=service._row(db,task_id);cap=t['s0_capture']
                    need(cap['status']=='capture_pending' and cap['frame']==frame and not cap.get('consumption'),
                         's1_effect_audit_claim_changed')
                    cap.update(status='review_blocked',review=verified,reason=str(exc))
                    service._save(db,t)
                raise
        verified=review(session,frame,plan,entry,reader,pins,fixture_reader)
        with service.registry.transaction() as db:
            t=service._row(db,task_id)
            checked,_=current(service,t,scope,session,frame)
            cap=t['s0_capture']
            need(cap['status']=='capture_pending' and cap['frame']==frame, 's0_review_claim_changed')
            cap.update(status='review_committed',review=verified,review_committed_at=checked)
            if verified['issue']:
                cap['status']='review_blocked'
            service._save(db,t)
        need(not verified['issue'],verified['issue'])
        return consume(service, task_id, scope, session, frame)


def consume(service, task_id, scope, session, frame, *, effect=None):
    """Apply the current reviewed Support scene to the durable read-only state once."""
    with session.mutex, service.registry.transaction() as db:
        task=service._row(db,task_id)
        cap=task['s0_capture']
        inspect_ref=task['s0_observation'].get('inspect_effect_review')
        ref=inspect_ref or task['s0_observation'].get('s1_effect_review')
        need((ref is None)==(effect is None),'s1_effect_grant_mismatch')
        expected='review_committed' if ref is None else 'capture_pending'
        need(cap['status']==expected and cap['frame']==frame and
             cap['scope_id']==scope['s0_scope_id'] and not cap.get('consumption'), 's0_consume_once')
        if ref is None:
            report=cap['review'];scene='support_list'
        elif inspect_ref is not None:
            from alice_inspect_post_source01 import original
            source,report=effect;scene='battle_cards';detail=report['report']
            need(original(service,ref)==source,'inspect_post_source_changed')
            need(report['issue'] is None and report['scene']==scene,report['issue'] or 'inspect_post_current_page_unknown')
            pixels=detail['current_pixels'];rows=pixels['cards']
            need(detail['source_ref']==ref and detail['attribution']==dict(exclusive_continuity=None,effect_confirmed=None,
                quest_attempt_id=None,card_generation=None) and pixels['battle_context']==dict(wave=1,turn=1) and
                [r['slot'] for r in rows]==[1,2,3,4,5] and all(
                    r['current_slot_ref']==dict(frame_id=frame['frame_id'],frame_sha256=frame['sha256'],slot=r['slot']) and
                    r.get('entity_id') is None and r.get('owner') and r.get('color') in ('A','Q','B') and
                    r.get('selectable') is True for r in rows),'inspect_post_current_fields_or_attribution_changed')
            cap.update(review=report)
        else:
            source,report=effect;scene='team_confirmation'
            need(original_effect(service,ref)==source,'s1_effect_original_changed')
            detail=report['report']
            need(report['issue'] is None and report['scene']==scene,report['issue'] or 's1_effect_current_team_unknown')
            need(detail['source_ref']==ref and detail['attribution']['exclusive_continuity'] is None and
                 detail['attribution']['effect_confirmed'] is None,'s1_effect_source_or_attribution_changed')
            observed=detail['current_pixels']
            need(type(observed.get('slot')) is int and 1<=observed['slot']<=6 and observed.get('is_support') is True
                 and type(observed.get('servant_id')) is int and observed['servant_id']==205400
                 and type(observed.get('craft_essence_id')) is int and observed['craft_essence_id']==9402100
                 and observed.get('mlb') is True,'s1_effect_current_team_fields_unknown')
            cap.update(review=report)
        need(report['issue'] is None and report['scene']==scene and
             report['report']['source_png_sha256']==report['source_proof']['original_sha256']==frame['sha256'],
             's0_support_not_reviewed')
        at,elapsed=current(service,task,scope,session,frame)
        prior=cap['review_committed_at'] if ref is None else cap['consumer_readable']
        need(all(at[k]==prior[k] for k in DOMAINS) and prior['now_ms']<=at['now_ms'],'s0_consumer_clock_reversed')
        result=dict(scene=report['scene'],source=report['evidence_kind'],frame_id=frame['frame_id'],
            original_sha256=frame['sha256'],request_id=cap['request_id'],scope_id=cap['scope_id'],
            owner=deepcopy(session.lease.owner),device_session_id=session.session_id,
            capture_started=frame['capture_started'],consumed_at=at,elapsed_ms=elapsed,
            game_inputs=0,game_lifecycle_actions=0,execution_ready=False)
        if ref is not None:
            result.update(source_ref=deepcopy(ref),current_pixels=deepcopy(detail['current_pixels']),
                          attribution=deepcopy(detail['attribution']))
            if inspect_ref is not None:
                result.update(parent_task_id=ref['parent_task_id'],review_id=ref['review_id'],operation_id=ref['operation_id'],
                              status='current_hand_observed_original_effect_pending')
        cap.update(status='consumed',consumption=result)
        task['status']='completed'
        service._save(db,task)
        # independent_stop writes a file even while this SQLite writer is active.
        # If STOP, lease or TTL changes during persistence, roll back the update.
        if inspect_ref is not None:
            need(original(service,ref)==source,'inspect_post_source_changed')
        elif ref is not None:
            need(original_effect(service,ref)==source,'s1_effect_original_changed')
        persisted,_=current(service,task,scope,session,frame,committing=True)
        need(persisted['now_ms']>=at['now_ms'],'s0_consumer_clock_reversed')
        return result


def run_observation(service, task_id, scope, *, session_factory=None, fixture_reader=None):
    """Public launcher branch for a dedicated S0 grant. No execution runtime is attached."""
    from quest_reentry import contract
    from turn_plan import migrate
    from execution_player_restore import load_reader
    from task_bootstrap import validate_scope
    need(session_factory is not None or fixture_reader is None,'s0_fixture_on_device')
    folder=service.directory/'session-host'
    with Store(folder).owner(), ExitStack() as readers:
        task,_=validate_scope(service,task_id,scope)
        need((task.get('startup') or {}).get('scope_sha256'), 's0_original_owner_request_required')
        if task.get('s0_capture'):
            return dict(status='inspect_only',s0_capture=task['s0_capture'],device_dispatch=False)
        prior=folder/'state.json'
        if prior.is_file():
            h=json.loads(prior.read_bytes())
            need(h.get('phase')=='stopped' and h.get('owner_released') is True and
                 all(h.get(k) is False for k in ('device_connected','owner_attached','lease_held')), 's0_prior_host_busy')
        raw=Path(task['frozen_path']).read_bytes()
        need(hashlib.sha256(raw).hexdigest()==task['s0_observation']['file_sha256'],'s0_frozen_plan_changed')
        plan=migrate(json.loads(raw))
        entry=dict(contract=contract(plan))
        effect=None
        if 'inspect_effect_review' in task['s0_observation']:
            from alice_inspect_post_source01 import original
            from alice_inspect_post01 import Reviewer
            grant=task['s0_observation']
            need('s1_effect_review' not in grant and fixture_reader is None,'inspect_post_separate_native_review_required')
            source=original(service,grant['inspect_effect_review'])
            before=source['before']['binding']
            need(grant['file_sha256']=='ca54cfe5fec1f8ee16a43a3e97162b4d26ebff031900471889e7d4070bd7873c' and
                 str(before['instance'])==grant['device_binding']['instance']=='1' and
                 before['instance_identity'][2]==grant['device_binding']['created_timestamp'],
                 'inspect_post_bound_plan_or_instance_changed')
            effect=(source,readers.enter_context(Reviewer(source)))
            reader,pins=None,None
        elif 's1_effect_review' in task['s0_observation']:
            from s1_effect_pixels import prepare
            source=original_effect(service,task['s0_observation']['s1_effect_review'])
            device=task['s0_observation']['device_binding']
            actual=source['support_frame']['binding']
            need(str(actual['instance'])==device['instance'] and actual['instance_identity'][2]==device['created_timestamp'],
                 's1_effect_original_instance_changed')
            effect=(source,prepare(source))
            reader,pins=None,None
        else:
            reader,pins=load_reader() if fixture_reader is None else (None,{'fixture':'synthetic_test_double'})
        task=reserve(service,task_id,scope)
        need(task is not None,'s0_claim_inspect_only')
        session=None
        try:
            in_window(scope,read_clock())
            check_task(service,task)
            if session_factory is None:
                from launcher import open_device_session
                cfg=scope['device_config']
                session=open_device_session(cfg['install'],cfg['instance'],
                    command_timeout_seconds=cfg.get('command_timeout_seconds',15),capture_encoding=cfg['capture_encoding'],
                    binding_query=cfg['binding_query'],directory=service.path(task_id)/'owner01',
                    deadline=scope['expires'],expected_created_timestamp=task['s0_observation']['device_binding']['created_timestamp'])
            else:
                session=session_factory()
            need(fixture_reader is None or session.runner is not command,'s0_live_reader_substitution')
            # Original manager/ADB/native calls have a deadline. Cross-process STOP also
            # cancels the active session between reads while the SQLite writer is busy.
            done=threading.Event()
            def check_stop():
                while not done.wait(.05):
                    if (service.path(task_id)/'STOP').exists() or session.clock()['now_ms']>=scope['expires']['now_ms']:
                        session.stop()
                        return
            watch=threading.Thread(target=check_stop,daemon=True)
            watch.start()
            try:
                result=capture_consume(service,task,scope,session,plan,entry,reader,pins,fixture_reader,effect=effect)
            finally:
                done.set()
                watch.join()
            return result
        except Exception as exc:
            with service.registry.transaction() as db:
                t=service._row(db,task_id)
                if t['s0_capture']['status']!='consumed':
                    t['s0_capture'].update(status='failed',reason=str(exc))
                    t.update(status='stopped' if (service.path(task_id)/'STOP').exists() else 'failed',
                             requires_reconciliation=True)
                    service._save(db,t)
            raise
        finally:
            if session is not None:
                session.disconnect()
                with service.registry.transaction() as db:
                    t=service._row(db,task_id)
                    t['s0_capture']['owner_released']=not session.lease.held()
                    service._save(db,t)
