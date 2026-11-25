"""Reconcile ONE returned selection in the original Store/ReentrySession.

No connection, capture, input, STOP removal, attempt creation or alternate cursor.
The current owner calls a pinned pixel reader; callers cannot submit visual truth.
"""
from contextlib import contextmanager,nullcontext
from contextvars import ContextVar
from copy import deepcopy
from repeat_entry01 import is_entry,is_repeat_select
import hashlib,importlib,json
from pathlib import Path
from execution_native import require
from execution_pages import digest
from execution_timing import CLOCK,valid_clock
from device_session import command
from quest_reentry import ReentrySession

APP=Path(__file__).resolve().parent
SCHEMA='automata-entry-selection-review-1'
DEVICE_KEYS=('instance','serial','instance_identity','android_boot_id','package','app_pids',
             'foreground_package','logical_display_id','physical_display_id')
_READERS={}

_OPEN_DETAIL_READER=ContextVar('open_detail_reader',default=None)


@contextmanager
def open_detail_reader_scope():
    readers=[]
    token=_OPEN_DETAIL_READER.set(readers)
    try:
        yield
    finally:
        readers.clear()
        _OPEN_DETAIL_READER.reset(token)


def _reuse_open_detail_reader(reader):
    # The constructor decoded these exact bytes. Some samples and templates
    # have no individual entry in check_pins(), so recheck their file digests.
    from t1_pixel_evidence03 import sha
    root=reader.path.parent.resolve()
    require(reader.path.resolve().is_relative_to(root) and sha(reader.path)==reader.hash,'calibration_config_changed')
    files={(item['file'],item['sha256']) for item in reader.meta['assets'].values()}
    files.update((item['file'],item['sha256']) for profile in reader.meta['profiles'] for item in profile['samples'])
    for name,expected in files:
        path=(root/name).resolve()
        require(path.is_relative_to(root) and sha(path)==expected,'calibration_source_changed:'+name)
    return reader


def review_readonly_entry(bridge,task,request,host):
    """Review a released, captured initial Support run without changing history.

    The caller holds the original host lock. This proves no game input in this
    run; it neither validates current pixels nor resumes the stopped owner.
    """
    import re
    from device_session import binding_script
    require(isinstance(request,dict) and set(request)=={'request_id','operator','authorization_ref'} and
        all(isinstance(v,str) and v.strip() for v in request.values()),'explicit_readonly_entry_review_required')
    require(task.get('mode')=='trial' and task.get('owner_launch_claimed') is True and
        task.get('session_reserved_ms',0)>0 and task.get('startup',{}).get('owner_released') is True and
        not task.get('model_invocation'),'readonly_entry_started_released_task_required')
    store=bridge.store
    with store.owner(),store.transaction() as db:
        s=store.state(db);bridge._check_plan(s);owned=s.get('owned_runtime') or {}
        require(host.get('task_id')==task['task_id'] and not host.get('owner_attached') and
            host.get('owner_identity')=={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id')},
            'readonly_entry_owner_identity_changed')
        require(store.stop_file.exists() and s['phase']=='stopped' and s.get('cursor')==0 and
            s.get('used_actions')==[] and not s.get('game_actions') and not s.get('native_v2_dispatches') and
            not s.get('pending_operation') and not owned.get('pending') and
            db.execute('SELECT count(*) FROM operations').fetchone()[0]==0,
            'readonly_entry_progress_or_pending_requires_reconciliation')
        trial=s.get('supervised_trial') or {}
        if s.get('entry_session_path'):
            path=Path(s['entry_session_path']).resolve()
            require(path.is_relative_to(store.directory),'readonly_entry_path_outside_task')
            entry=json.loads((path/'state.json').read_bytes())
            require(entry.get('phase')=='support' and entry.get('initial_entry') is True and
                entry.get('pending') is None and entry.get('last_support') is None and
                all(entry.get(k)==0 for k in ('entry_count','retreat_count','reentry_count')),
                'readonly_entry_not_pristine')
        else:
            require(s.get('player_entry_declaration',{}).get('declaration',{}).get('entry_mode')=='player_selected_initial' and
                trial.get('authorization',{}).get('initial_scene')=='support_list',
                'readonly_entry_not_initial_support')
        require(trial.get('used')==0 and not trial.get('leaves') and not trial.get('requests') and
            not any(trial.get('costs_used',{}).values()) and not s.get('t1_lifecycle_trial'),
            'readonly_entry_input_reservation_or_lifecycle')
        journal=[json.loads(r[0]) for r in db.execute('SELECT body FROM events ORDER BY seq')]
        require(not any(e['event'] in ('trial_leaf_reserved','t1_lifecycle_intent','owned_entry_leaf_dispatching',
            'native_v2_dispatched') for e in journal),'readonly_entry_input_reservation_or_dispatch')
        requests=owned.get('requests') or {}
        require(requests and all(r.get('kind')=='capture' and r.get('status')=='returned' and
            r.get('error') is None and isinstance(r.get('result'),dict) for r in requests.values()),
            'readonly_entry_capture_requests_unresolved')
        intents=[e for e in journal if e['event']=='owned_intent']
        receipts=[e for e in journal if e['event']=='owned_receipt']
        require(len(intents)==len(receipts)==len(requests) and
            {e.get('request_id') for e in intents}=={e.get('request_id') for e in receipts}==set(requests) and
            all(e.get('kind')=='capture' for e in intents) and all(e.get('error') is None and
                e.get('result')==requests[e['request_id']]['result'] for e in receipts),
            'readonly_entry_capture_journal_incomplete')
        events=[json.loads(line) for line in (store.directory/'owner01/events.jsonl').read_bytes().splitlines()]
        allowed={'command_requested','command_returned','connected','disconnected','native_capture_leaf_connected',
            'native_capture_leaf_closed','capture_lifecycle_ended','capture_requested','capture_started',
            'native_capture_leaf_requested','native_capture_leaf_returned','capture_published','capture_cost_profile'}
        require(events and events[-1]['event']=='disconnected' and
            all(e['event'] in allowed and e.get('session_id')==owned['owner']['device_session_id'] for e in events) and
            sum(e['event']=='connected' for e in events)==sum(e['event']=='disconnected' for e in events)==1,
            'readonly_entry_device_journal_not_closed_readonly')
        calls=[e for e in events if e['event']=='command_requested']
        returns=[e for e in events if e['event']=='command_returned']
        require(sorted(e['sequence'] for e in calls)==sorted(e['sequence'] for e in returns)==list(range(1,len(calls)+1)) and calls,
            'readonly_entry_command_journal_incomplete')
        binding=next(e['binding'] for e in events if e['event']=='connected')
        serial=binding['serial'];instance=str(binding['instance']);package=binding['package']
        for e in calls:
            tail=e['argv'][1:]
            valid=tail==['info','-v','all'] or tail==['connect',serial] or tail==[
                'adb','--vmindex',instance,'--cmd','exec-out cat /proc/sys/kernel/random/boot_id']
            if tail[:2]==['-s',serial]:
                leaf=tail[2:]
                valid=valid or leaf in (['get-state'],['shell','am','get-current-user'],
                    ['shell','pm','list','packages','--user','0',package])
                if len(leaf)==4 and leaf[:3]==['exec-out','sh','-c']:
                    nonce=re.search('__AUTOMATA_([0-9a-f]{32})_',leaf[3])
                    valid=valid or bool(nonce and leaf[3]==binding_script(nonce[1]))
            require(valid,'readonly_entry_command_not_readonly')
        frames=[e['frame'] for e in events if e['event']=='capture_published']
        native_calls=[e['request'] for e in events if e['event']=='native_capture_leaf_requested']
        native_replies=[e['reply'] for e in events if e['event']=='native_capture_leaf_returned']
        require(len(frames)==len(native_calls)==len(native_replies)==len(requests) and
            len({r['request_id'] for r in native_calls})==len(native_calls) and
            all(a.get('op')=='capture' and all(a.get(k)==b.get(k) and a.get(k) is not None
                for k in ('request_id','raw_path','display')) for a,b in zip(native_calls,native_replies)) and
            all(sum(e['event']==name for e in events)==len(frames) for name in ('capture_requested','capture_started')),
            'readonly_entry_native_capture_journal_incomplete')
        require(len({f['frame_id'] for f in frames})==len(frames) and
            {f['frame_id']:f['sha256'] for f in frames}=={
                r['result']['frame_id']:r['result']['sha256'] for r in requests.values()} and
            all(f['device_session_id']==owned['owner']['device_session_id'] for f in frames),
            'readonly_entry_capture_frame_mismatch')
        receipt=dict(request,classification='initial_support_readonly_run_reviewed',capture_count=len(frames),
            command_count=len(calls),frame_ids=[f['frame_id'] for f in frames],
            session_reserved_ms=task['session_reserved_ms'],game_effect_verified=False,input_granted=False,
            old_STOP_preserved=True,old_reconciliation_flag_preserved=True,budget_refunded=False,
            new_run_required=True,automatic_resume=False)
        reviews=s.setdefault('readonly_entry_reviews',{});old=reviews.get(request['request_id'])
        if old:
            require(old==receipt,'readonly_entry_review_request_conflict')
            return deepcopy(old)
        reviews[request['request_id']]=receipt
        store.save(db,s);store.event(db,'readonly_entry_reviewed',receipt=receipt)
        return deepcopy(receipt)


def failed_capture_tail(tail,expected_error='capture_probe_deadline_insufficient'):
    """Audit the ended read, including an unpublished native post-guard failure."""
    require(not any(e['event'].startswith(('input_','lifecycle_')) for e in tail) and
        not any(e['event']=='capture_published' for e in tail),
        'failed_read_has_input_lifecycle_or_capture_output')
    starts=[e for e in tail if e['event']=='capture_started']
    calls=[e for e in tail if e['event']=='native_capture_leaf_requested']
    replies=[e for e in tail if e['event']=='native_capture_leaf_returned']
    if not starts:
        require(not calls and not replies,'failed_read_native_call_without_start')
        return dict(capture_started=False,unpublished_raw=None)
    if expected_error=='stopped' and len(starts)==1 and not calls and not replies:
        require(any(e['event']=='fault' and e.get('error')=='stopped' and
            e['clock']['now_ms']>=starts[0]['clock']['now_ms'] for e in tail),
            'failed_read_stop_before_native_call_unproven')
        return dict(capture_started=True,native_capture_started=False,unpublished_raw=None,frame_valid=False)
    require(len(starts)==len(calls)==len(replies)==1,'failed_read_native_sequence_ambiguous')
    call=calls[0]['request'];reply=replies[0]['reply']
    require(call.get('op')=='capture' and all(call.get(k)==reply.get(k) and call.get(k) is not None
        for k in ('request_id','raw_path','display')) and
        starts[0]['clock']['now_ms']<=calls[0]['clock']['now_ms']<=replies[0]['clock']['now_ms'] and
        any(e['event']=='fault' and e.get('error')==expected_error and
            e['clock']['now_ms']>=replies[0]['clock']['now_ms'] for e in tail),
        'failed_read_unpublished_native_receipt_mismatch')
    return dict(capture_started=True,unpublished_raw=deepcopy(reply),frame_valid=False)


def reconcile_stopped_capture(bridge,db,s,request_id,operator,authorization_ref):
    """Audit an ended stopped read, published or stopped before publication."""
    from device_session import binding_script
    import re
    r=s['owned_runtime'];request=deepcopy(r['requests'][request_id])
    require(request.get('kind')=='capture' and request.get('status')=='uncertain' and
        request.get('error')=='stopped' and request.get('result') is None,
        'stopped_capture_original_request_required')
    journal=[json.loads(row[0]) for row in db.execute('SELECT body FROM events ORDER BY seq')]
    intents=[e for e in journal if e.get('event')=='owned_intent' and e.get('request_id')==request_id]
    receipts=[e for e in journal if e.get('event')=='owned_receipt' and e.get('request_id')==request_id]
    published_return=(len(receipts)==2 and receipts[0].get('error') is None and
        isinstance(receipts[0].get('result'),dict) and receipts[1].get('error')=='stopped' and
        receipts[1].get('result') is None)
    unpublished_stop=(len(receipts)==1 and receipts[0].get('error')=='stopped' and
        receipts[0].get('result') is None)
    require(len(intents)==1 and intents[0].get('kind')=='capture' and
        (published_return or unpublished_stop),'stopped_capture_return_then_stop_required')
    clocks=[intents[0]['clock']]+[e['clock'] for e in receipts]
    require(all(valid_clock(c) and all(c[k]==r['owner'][k] for k in CLOCK) for c in clocks) and
        all(a['now_ms']<=b['now_ms'] for a,b in zip(clocks,clocks[1:])),'stopped_capture_clock_changed')
    raw=(bridge.store.directory/'owner01/events.jsonl').read_bytes()
    events=[json.loads(line) for line in raw.splitlines()]
    require(events and events[-1]['event']=='disconnected' and
        all(e.get('session_id')==r['owner']['device_session_id'] for e in events),
        'stopped_capture_owner_not_released')
    tail=[e for e in events if e['clock']['now_ms']>=clocks[0]['now_ms']]
    allowed={'capture_requested','command_requested','command_returned','host_vm_binding_verified',
        'capture_started','native_capture_leaf_requested','native_capture_leaf_returned','capture_published',
        'capture_cost_profile','native_capture_leaf_closed','capture_lifecycle_ended','disconnected'}
    if unpublished_stop:allowed.add('fault')
    require(all(e['event'] in allowed and all(e['clock'][k]==r['owner'][k] for k in CLOCK) for e in tail),
        'stopped_capture_tail_not_readonly')
    published=[e for e in tail if e['event']=='capture_published']
    calls=[e['request'] for e in tail if e['event']=='native_capture_leaf_requested']
    replies=[e['reply'] for e in tail if e['event']=='native_capture_leaf_returned']
    require(len(published)==int(published_return),'stopped_capture_publication_mismatch')
    if published_return:
        require(len(calls)==len(replies)==1 and calls[0].get('op')=='capture' and
            all(calls[0].get(k)==replies[0].get(k) and calls[0].get(k) is not None
                for k in ('request_id','raw_path','display')),'stopped_capture_native_return_required')
    if published_return:
        frame=published[0]['frame']
        require(receipts[0]['result']==dict(frame_id=frame['frame_id'],sha256=frame['sha256']) and
            frame['device_session_id']==r['owner']['device_session_id'] and
            clocks[0]['now_ms']<=frame['capture_started']['now_ms']<=published[0]['clock']['now_ms']<=clocks[1]['now_ms'] and
            hashlib.sha256(Path(frame['original_path']).read_bytes()).hexdigest()==frame['sha256'],
            'stopped_capture_published_frame_changed')
        binding=frame['binding']
        read_audit=dict(capture_returned_before_stop=True,historical_frame=frame,current_frame_valid=False)
    else:
        read_audit=failed_capture_tail(tail,expected_error='stopped')
        faults=[e for e in tail if e['event']=='fault']
        require(len(faults)==1 and faults[0].get('error')=='stopped' and
            faults[0]['clock']['now_ms']<=clocks[-1]['now_ms'],
            'stopped_capture_exact_unpublished_fault_required')
        connected=[e for e in events if e['event']=='connected']
        require(len(connected)==1,'stopped_capture_original_connection_required')
        binding=connected[0]['binding']
        read_audit.update(capture_returned_before_stop=False,native_read_returned_before_stop=bool(replies),
            published=False,current_frame_valid=False)
    commands=[e for e in tail if e['event']=='command_requested'];returns=[e for e in tail if e['event']=='command_returned']
    require(sorted(e['sequence'] for e in commands)==sorted(e['sequence'] for e in returns) and
        len({e['sequence'] for e in commands})==len(commands),'stopped_capture_commands_unresolved')
    for e in commands:
        argv=e['argv'][1:];valid=argv==['info','-v','all']
        if argv[:2]==['-s',binding['serial']]:
            leaf=argv[2:];valid=valid or leaf==['get-state']
            if len(leaf)==4 and leaf[:3]==['exec-out','sh','-c']:
                nonce=re.search('__AUTOMATA_([0-9a-f]{32})_',leaf[3])
                valid=valid or bool(nonce and leaf[3]==binding_script(nonce[1]))
        require(valid,'stopped_capture_command_not_readonly')
    row=dict(status='reconciled_failed_readonly',request_id=request_id,original_request=request,
        intent=intents[0],receipts=receipts,owner_log_sha256=hashlib.sha256(raw).hexdigest(),
        read_audit=read_audit,
        STOP_mtime_ns=bridge.store.stop_file.stat().st_mtime_ns,operator=operator,authorization_ref=authorization_ref,
        game_effect_verified=False,input_granted=False,automatic_retry=False,budget_refunded=False)
    rows=s.setdefault('entry_capture_reconciliations',{});prior=rows.get(request_id)
    if prior:
        require(prior==row and r.get('pending') is None,'stopped_capture_reconciliation_changed')
        return deepcopy(prior)
    require(r.get('pending')==request_id,'different_owned_operation_pending')
    rows[request_id]=row;r['pending']=None
    bridge.store.save(db,s);bridge.store.event(db,'entry_failed_capture_reconciled',receipt=row)
    return deepcopy(row)


def reconcile_failed_capture(bridge,request_id,operator,authorization_ref):
    """Discharge only an already-ended read failure; preserve the game ticket.

    Original uncertain request/error, STOP and budgets remain. This operation
    produces neither a frame nor permission to repeat the failed capture.
    """
    require(all(isinstance(v,str) and v.strip() for v in (request_id,operator,authorization_ref)),
        'explicit_failed_capture_reconciliation_required')
    with bridge.store.owner(),bridge.store.transaction() as db:
        s=bridge.store.state(db);bridge._check_plan(s);r=s.get('owned_runtime') or {}
        require(bridge.store.stop_file.exists() and s['phase']=='stopped',
            'failed_capture_requires_stopped_original_task')
        request=deepcopy(r.get('requests',{}).get(request_id))
        if request and request.get('error')=='stopped':
            return reconcile_stopped_capture(bridge,db,s,request_id,operator,authorization_ref)
        require(not s.get('pending_operation'),'failed_capture_requires_stopped_original_task')
        require(request and request.get('kind')=='capture' and request.get('status')=='uncertain' and
            request.get('error') in ('capture_probe_deadline_insufficient','device_command_timeout') and request.get('result') is None,
            'only_original_failed_read_can_reconcile')
        binding_timeout=request['error']=='device_command_timeout'
        path=bridge.store.directory/'owner01/events.jsonl';raw=path.read_bytes()
        events=[json.loads(line) for line in raw.splitlines()]
        require(events and events[-1]['event']=='disconnected' and
            all(e.get('session_id')==r['owner']['device_session_id'] for e in events),
            'failed_capture_owner_log_not_closed_or_changed')
        journal=[json.loads(row[0]) for row in db.execute('SELECT body FROM events')]
        intents=[e for e in journal if e.get('event')=='owned_intent' and e.get('request_id')==request_id]
        receipts=[e for e in journal if e.get('event')=='owned_receipt' and e.get('request_id')==request_id]
        require(len(intents)==len(receipts)==1 and intents[0].get('kind')=='capture' and
            receipts[0].get('error')==request['error'] and receipts[0].get('result') is None,
            'failed_capture_exact_original_intent_receipt_required')
        a=intents[0]['clock'];b=receipts[0]['clock']
        require(valid_clock(a) and valid_clock(b) and all(a[k]==b[k]==r['owner'][k] for k in CLOCK) and
            a['now_ms']<=b['now_ms'],'failed_capture_clock_changed')
        tail=[e for e in events if e['clock']['now_ms']>=a['now_ms']]
        require(all(all(e['clock'][k]==a[k] for k in CLOCK) for e in tail),'failed_read_clock_changed')
        read_audit=failed_capture_tail(tail)
        if binding_timeout:
            require(read_audit['capture_started'] is False,'binding_timeout_must_precede_native_capture')
        from device_session import binding_script
        import re
        if binding_timeout:
            published=[e['frame'] for e in events if e['event']=='capture_published' and e['clock']['now_ms']<a['now_ms']]
            require(published,'failed_binding_read_requires_prior_published_frame')
            historical_frame=published[-1]
            binding=historical_frame['binding']
        else:binding=s['local_execution_receipt']['frame']['binding']
        serial=binding['serial']
        calls=[e for e in tail if e['event']=='command_requested']
        instance=binding['instance']
        manager_boot=['adb','--vmindex',str(instance),'--cmd','exec-out cat /proc/sys/kernel/random/boot_id']
        for e in calls:
            argv=e['argv'][1:];allowed=argv==['info','-v','all']
            if binding_timeout and argv==manager_boot:allowed=True
            if len(argv)>=3 and argv[:1]==['-s'] and argv[1]==serial:
                leaf=argv[2:];allowed=allowed or leaf==['get-state']
                if len(leaf)==4 and leaf[:3]==['exec-out','sh','-c']:
                    nonce=re.search('__AUTOMATA_([0-9a-f]{32})_',leaf[3])
                    allowed=allowed or bool(nonce and leaf[3]==binding_script(nonce[1]))
            require(allowed,'failed_capture_contains_non_guard_command')
        requested=[e['sequence'] for e in calls]
        returned=[e['sequence'] for e in tail if e['event']=='command_returned']
        timeouts=[e for e in tail if e['event']=='command_timeout']
        if binding_timeout:
            require(len(calls)==4 and len(timeouts)==1,'exact_parallel_binding_timeout_required')
            timeout=timeouts[0];timed=[e for e in calls if e['sequence']==timeout['sequence']]
            require(len(timed)==1 and timed[0]['argv'][1:]==manager_boot and
                timeout.get('requested')==timed[0]['clock'] and timeout.get('partial_is_success') is False and
                type(timeout.get('host_wait_diagnostic',{}).get('exit_code_after_termination')) is int and
                any(e['event']=='fault' and e.get('error')==request['error'] and
                    timeout['clock']['now_ms']<=e['clock']['now_ms']<=b['now_ms'] for e in tail),
                'original_manager_boot_timeout_not_closed')
            returned+=[timeout['sequence']]
            read_audit['binding_command_timeout']=deepcopy(timeout)
        require(sorted(requested)==sorted(returned) and len(set(requested))==len(requested) and
            len(set(returned))==len(returned),
            'failed_capture_commands_unresolved')
        entry_raw=(Path(s['entry_session_path'])/'state.json').read_bytes();entry=json.loads(entry_raw)
        if binding_timeout:
            # Only the audited failed read is discharged in this transaction.
            # Completed scroll receipts must independently prove the idle page.
            old=s.get('entry_capture_reconciliations',{}).get(request_id)
            require(r.get('pending')==request_id or (old and r.get('pending') is None),'different_owned_operation_pending')
            r['pending']=None
            pending=entry.get('pending') or {}
            if pending.get('kind')=='enter_quest' and pending.get('dispatch_state')=='awaiting_effect':
                posts=[event for event in journal if event['event']=='entry_navigation_after_input_captured'
                    and event.get('action')==pending and event.get('frame',{}).get('frame_id')==historical_frame['frame_id']]
                require(len(posts)==1 and posts[0]['frame']['sha256']==historical_frame['sha256'],
                    'failed_read_original_enter_poststate_required')
                read_audit['awaiting_enter_effect']=pending['action_id']
            else:
                read_audit['support_search_boundary']=support_search_boundary(bridge,s,entry)
                require(historical_frame['frame_id']==entry['seen_frames'][-1],
                    'failed_read_prior_frame_must_be_reacquired_page')
            read_audit['historical_frame']=deepcopy(historical_frame)
        else:
            require((entry.get('pending') or {}).get('dispatch_state')=='awaiting_effect',
                'failed_read_cannot_resolve_unreturned_game_action')
        row=dict(status='reconciled_failed_readonly',request_id=request_id,original_request=request,
            read_audit=read_audit,
            intent=intents[0],receipt=receipts[0],owner_log_sha256=hashlib.sha256(raw).hexdigest(),
            entry_sha256=hashlib.sha256(entry_raw).hexdigest(),STOP_mtime_ns=bridge.store.stop_file.stat().st_mtime_ns,
            operator=operator,authorization_ref=authorization_ref,game_effect_verified=False,input_granted=False,
            automatic_retry=False,budget_refunded=False)
        rows=s.setdefault('entry_capture_reconciliations',{});old=rows.get(request_id)
        if old:
            require(old==row and r.get('pending') is None,'failed_capture_reconciliation_changed')
            return deepcopy(old)
        require(binding_timeout or r.get('pending')==request_id,'different_owned_operation_pending')
        rows[request_id]=row;r['pending']=None
        # reconciliation_required and invalid frames persist until a subsequent
        # original entry-effect review; no automatic resume in this owner.
        bridge.store.save(db,s);bridge.store.event(db,'entry_failed_capture_reconciled',receipt=row)
        return deepcopy(row)


def support_search_reference(state,entry):
    """Historical device reference only; never restore an invalidated live frame."""
    runtime=state['owned_runtime']
    if runtime['last_frame'] is not None:return runtime['last_frame']
    rows=[r for r in state.get('entry_capture_reconciliations',{}).values()
        if r.get('read_audit',{}).get('binding_command_timeout')]
    require(len(rows)==1 and runtime.get('pending') is None,'audited_failed_binding_read_reference_required')
    row=rows[0];audit=row['read_audit']
    require(row['status']=='reconciled_failed_readonly' and audit['capture_started'] is False and
        runtime['requests'].get(row['request_id'])==row['original_request'] and
        audit['historical_frame']['frame_id']==entry['seen_frames'][-1],
        'failed_binding_read_historical_reference_changed')
    return audit['historical_frame']


def support_search_boundary(bridge,state,entry):
    """Original completed scroll journal, not a synthetic pending operation."""
    require(entry.get('phase')=='support' and entry.get('pending') is None and entry.get('last_support') is None and
        entry.get('initial_entry') is True and entry.get('entry_count')==entry.get('retreat_count')==entry.get('reentry_count')==0 and
        state['cursor']==0 and state['used_actions']==[] and not state.get('pending_operation') and
        not state.get('owned_runtime',{}).get('pending'),'idle_support_search_boundary_required')
    rows=[json.loads(line) for line in (Path(state['entry_session_path'])/'events.jsonl').read_bytes().splitlines()]
    intents=[r['action'] for r in rows if r['event']=='dispatch_intent']
    returned=[r['action_id'] for r in rows if r['event']=='dispatch_returned_effect_unverified']
    reacquired=[r for r in rows if r['event']=='support_page_reacquired']
    ids=[a['action_id'] for a in intents];trial=state.get('supervised_trial') or {}
    require(ids and len(set(ids))==len(ids) and returned==ids==[r['action_id'] for r in reacquired] and
        all(a.get('kind')=='support_scroll' and a.get('context')==entry['context'] and
            a.get('after_scene')=='support_list' and a.get('next_phase')=='support' for a in intents) and
        all(r.get('scene')=='support_list' and r.get('movement_verified') is False for r in reacquired) and
        reacquired[-1]['list_generation']==entry.get('vision_list_generation') and
        reacquired[-1]['frame_id']==entry.get('seen_frames',[])[-1] and
        trial.get('used')==len(ids) and trial.get('leaves')=={'support_scroll':len(ids)} and
        set(trial.get('requests',{}))==set(ids) and not any(trial.get('costs_used',{}).values()),
        'returned_scrolls_and_reacquired_pages_required')
    with bridge.store.connect() as db:
        events=[json.loads(r[0]) for r in db.execute('SELECT body FROM events')]
    reserved=[r for r in events if r.get('event')=='trial_leaf_reserved']
    observed=[r for r in events if r.get('event')=='owned_entry_observed']
    require([r['request_id'] for r in reserved]==ids and
        all(r['receipt']['role']=='support_scroll' and not any(r['costs'].values()) for r in reserved) and
        [r['frame_id'] for r in observed]==[r['frame_id'] for r in reacquired] and
        all(r.get('result',{}).get('reason')=='support_page_reacquired' for r in observed),
        'original_scroll_reservations_and_page_receipts_required')
    return deepcopy(intents[-1])


def checkpoint_context_matches(state, original, reconciliation):
    """Only a committed formation confirmation may advance party/card once."""
    expected=reconciliation['verified_checkpoint']['entry_state']['context']
    action=reconciliation.get('original_pending') or {}
    if reconciliation.get('outcome')=='player_support_restored':
        from execution_player_restore import context_matches
        return context_matches(state,original,reconciliation)
    if reconciliation.get('outcome')=='support_expired_title_verified':
        target=reconciliation['verified_checkpoint']['entry_state'];proof=target.get('support_expiry_closed') or {}
        return (expected==original['context'] and target.get('last_support') is None and
            target.get('rejected_entry')==original.get('rejected_entry') and
            target.get('observed_mystic_code')==original.get('observed_mystic_code') and
            proof.get('action')==action and proof.get('old_last_support')==original.get('last_support') and
            proof.get('scene')=='title_screen' and proof.get('review_sha256')==reconciliation['evidence']['review_sha256'])
    if reconciliation.get('outcome')=='title_support_observed':
        target=reconciliation['verified_checkpoint']['entry_state'];proof=target.get('current_support_after_title') or {}
        return (expected==original['context'] and target.get('last_support') is None and
            all(target.get(k)==original.get(k) for k in ('observed_mystic_code','rejected_entry','support_expiry_closed','recovery_started_ms')) and
            proof.get('action')==action and proof.get('intermediate_navigation_observed') is False and
            proof.get('title_action_effect_verified') is False and proof.get('review_sha256')==reconciliation['evidence']['review_sha256'])
    from home_navigation01 import NAV_REVIEWS,verified_page_checkpoint
    nav=next((v for v in NAV_REVIEWS.values() if v['status']==reconciliation.get('outcome')),None)
    if nav:
        target=reconciliation['verified_checkpoint']['entry_state'];proof=target.get('navigation_checkpoint',{})
        return (expected==original['context'] and target.get('interrupted_pending')==original.get('interrupted_pending') and
            target.get('home_checkpoint')==original.get('home_checkpoint') and verified_page_checkpoint(target,nav['after']) and
            target.get('vision_list_generation')==original.get('vision_list_generation') and
            proof.get('action')==action and proof.get('review_sha256')==reconciliation['evidence']['review_sha256'] and
            action.get('kind')==nav['role'] and action.get('dispatch_state')=='awaiting_effect' and
            action.get('target',{}).get('list_generation')!=target.get('vision_list_generation'))
    if reconciliation.get('outcome')=='home_scroll_verified':
        from home_navigation01 import verified_home_checkpoint
        target=reconciliation['verified_checkpoint']['entry_state'];proof=target.get('last_home_navigation',{})
        return (expected==original['context'] and target.get('interrupted_pending')==original.get('interrupted_pending') and
            target.get('home_checkpoint')==original.get('home_checkpoint') and verified_home_checkpoint(target) and
            target.get('vision_list_generation')==original.get('vision_list_generation') and
            proof.get('action')==action and proof.get('review_sha256')==reconciliation['evidence']['review_sha256'] and
            action.get('kind')=='home_list_scroll' and action.get('dispatch_state')=='awaiting_effect' and
            action.get('target',{}).get('list_generation')!=target.get('vision_list_generation'))
    if reconciliation.get('outcome')=='login_notice_home_verified':
        from home_navigation01 import verified_home_checkpoint
        target=reconciliation['verified_checkpoint']['entry_state'];proof=target.get('home_checkpoint',{})
        return (expected==original['context'] and target.get('interrupted_pending')==original.get('interrupted_pending') and
            verified_home_checkpoint(target) and proof.get('action')==action and
            proof.get('review_sha256')==reconciliation['evidence']['review_sha256'])
    if reconciliation.get('outcome')=='login_notice_transition_verified':
        from notice_contract01 import next_kind,verified_transition,verified_interruption
        target=reconciliation['verified_checkpoint']['entry_state'];transition=target.get('last_notice_transition',{})
        return (expected==original['context'] and target.get('interrupted_pending')==original.get('interrupted_pending') and
            verified_interruption(target) and
            next_kind(action.get('target',{}).get('popup_kind'),original)==target.get('current_notice_kind') and
            verified_transition(target) and transition.get('action')==action and
            transition.get('review_sha256')==reconciliation['evidence']['review_sha256'])
    if reconciliation.get('outcome')=='login_interruption_verified':
        target=reconciliation['verified_checkpoint']['entry_state']
        return (expected==original['context'] and target.get('interrupted_pending')==action and
            target.get('interruption',{}).get('review_sha256')==reconciliation['evidence']['review_sha256'])
    if action.get('kind')!='team_confirm_formation':return expected==original['context']
    row=state.get('team_formation_commits',{}).get(action.get('action_id')) or {}
    before=row.get('generations_before') or {};after=row.get('generations_after') or {}
    return (row.get('action')==action and row.get('review_sha256')==reconciliation['evidence']['review_sha256'] and
        before.get('party_generation')==original['context']['identity_generation'] and
        all(type(before.get(k)) is int and after.get(k)==before[k]+1==state[k] for k in ('party_generation','card_generation')) and
        expected==dict(original['context'],identity_generation=after.get('party_generation')))


def load_reader(kind='select_support'):
    if kind in ('settlement_next','decline_friend_request','repeat_quest'):
        from settlement_navigation01 import load_review_reader
        return load_review_reader(kind)
    if kind=='refresh_support':
        from support_refresh_pixels03 import SupportRefreshPixels03
        reader=SupportRefreshPixels03()
        return reader,dict(module='support_refresh_pixels03',assets_sha256=reader.assets_sha256)
    if kind=='dismiss_support_expired':
        from title_pixels03 import TitlePixels03
        reader=TitlePixels03()
        return reader,dict(module='title_pixels03',assets_sha256=reader.assets_sha256)
    if kind=='support_expired':
        from support_expired_pixels03 import SupportExpiredPixels03
        reader=SupportExpiredPixels03()
        return reader,dict(module='support_expired_pixels03',assets_sha256=reader.assets_sha256)
    if kind=='enter_quest':
        from owned_task_loop import load_native_battle_marker
        _,reader,pins=load_native_battle_marker()
        return reader,pins
    if kind in ('team_open_master_equipment','team_return_master_equipment'):
        from current_t1_fields03 import check_pins
        from t1_pixel_evidence03 import PixelEvidence03
        manifest=check_pins()
        prepared=_OPEN_DETAIL_READER.get() if kind=='team_open_master_equipment' else None
        if prepared:
            require(prepared[0][1]==manifest,'open_detail_reader_release_changed')
            reader=_reuse_open_detail_reader(prepared[0][0])
        else:
            reader=PixelEvidence03()
            if prepared is not None:prepared.append((reader,manifest))
        return reader,dict(module='t1_pixel_evidence03',assets_sha256=reader.hash,
            stage='master_detail' if kind=='team_open_master_equipment' else 'team')
    require(kind in ('select_support','team_change_formation','team_swap_slots','team_confirm_formation'),'entry_effect_kind_unsupported')
    path=APP/('entry_team_reader01.json' if kind=='select_support' else 'entry_formation_reader01.json')
    require(path.is_file(),'current_team_reader_contract_not_delivered')
    pins=json.loads(path.read_text(encoding='utf8'))
    if kind!='select_support':
        require(pins.get('module')=='team_formation03_v3' and pins.get('class')=='FormationNavigation03' and
            pins.get('code_sha256')=='ca8c355ef004a1520bd094ea7fb91f22de10acf799bd4c7b7c7195d6021cd591' and
            pins.get('assets_path')=='recognition/team_formation03_v3/manifest.json' and
            pins.get('assets_sha256')=='011b5a4b8e200ed2be81b7eb253bb48f87665523928011aeae7406fca20321d5',
            'formation03_v3_exact_pin_required')
    require(set(pins)=={'module','code_sha256','assets_path','assets_sha256','class'},'team_reader_pin_shape')
    require(pins['module'].isidentifier(),'team_reader_module_invalid')
    source=APP/(pins['module']+'.py');assets=(APP/pins['assets_path']).resolve()
    require(assets.is_relative_to(APP),'team_reader_asset_path_invalid')
    require(hashlib.sha256(source.read_bytes()).hexdigest()==pins['code_sha256'] and
        hashlib.sha256(assets.read_bytes()).hexdigest()==pins['assets_sha256'],'team_reader_pin_changed')
    module=importlib.import_module(pins['module'])
    key=digest(pins)
    if key not in _READERS:_READERS[key]=getattr(module,pins['class'])()
    return _READERS[key],pins


def original_request(bridge,request_id):
    from task_service import TaskService
    service=TaskService(bridge.store.directory.parent.parent)
    return service.entry_reconciliation_request(bridge.store.directory.name,request_id)


def entry_poststate_reference(db,state,action):
    """Resolve the known AP diagnostic overwrite from its adjacent real event."""
    prior=state.get('local_execution_receipt') or {}
    if prior.get('event')!='apple_pixels_observed':return prior
    diagnostic=None
    for seq,body in db.execute('SELECT seq,body FROM events ORDER BY seq DESC'):
        row=json.loads(body)
        if row.get('event')=='apple_pixels_observed':
            diagnostic=(seq,row);break
    require(diagnostic is not None and diagnostic[1].get('frame_id')==prior.get('frame_id') and
        diagnostic[1].get('report')==prior.get('report'),'apple_diagnostic_receipt_changed')
    row=db.execute('SELECT body FROM events WHERE seq<? ORDER BY seq DESC LIMIT 1',(diagnostic[0],)).fetchone()
    source=json.loads(row[0]) if row else {}
    frame=source.get('frame') or {};report=prior.get('report') or {}
    require(source.get('event')=='entry_navigation_after_input_captured' and
        source.get('effect_verified') is False and source.get('action')==action and
        frame.get('frame_id')==prior.get('frame_id')==report.get('frame_id') and
        frame.get('sha256')==report.get('frame_sha256') and frame.get('sha256') and
        frame['capture_started']['now_ms']>action['dispatch_ms'],
        'apple_diagnostic_original_poststate_unbound')
    return source


def selection_source(prior,action):
    """Read the original sidecar named by the durable dispatched ticket."""
    name=action['frame_id'];require(isinstance(name,str) and Path(name).name==name,'selection_frame_id_invalid')
    folder=Path(prior['frame']['original_path']).parent
    frame=json.loads((folder/(name+'.json')).read_text(encoding='utf8'))
    require(frame['frame_id']==name and frame['capture_started']['now_ms']==action['captured_ms'],
        'selection_source_ticket_changed')
    require(Path(frame['original_path']).resolve()==(folder/(name+'.png')).resolve() and
        hashlib.sha256(Path(frame['original_path']).read_bytes()).hexdigest()==frame['sha256'],'selection_original_pixels_changed')
    return frame


def selection_capture_reference(bridge,state,entry):
    """Original capture after returned selection, before failed Team projection."""
    action=entry.get('pending') or {};prior=state.get('local_execution_receipt') or {}
    frame=state.get('owned_runtime',{}).get('last_frame')
    require(action.get('kind')=='select_support' and action.get('dispatch_state')=='awaiting_effect' and
        prior.get('event')=='local_frame_consumed' and frame and prior.get('frame_id')==frame['frame_id'] and
        prior.get('capture_started')==frame['capture_started'] and
        frame['capture_started']['now_ms']>action['dispatch_ms'],'returned_selection_current_capture_required')
    rows=[json.loads(x) for x in (Path(state['entry_session_path'])/'events.jsonl').read_bytes().splitlines()]
    intents=[r['action'] for r in rows if r['event']=='dispatch_intent' and r['action']['action_id']==action['action_id']]
    returned=[r for r in rows if r['event']=='dispatch_returned_effect_unverified' and r['action_id']==action['action_id']]
    require(intents==[dict(action,dispatch_state='uncertain')] and len(returned)==1 and
        returned[0]['receipt'].get('kind')=='native_call_returned' and
        returned[0]['receipt'].get('actual_device_dispatch') is True,'original_selection_return_receipt_required')
    with bridge.store.connect() as db:events=[json.loads(r[0]) for r in db.execute('SELECT body FROM events')]
    receipts=[r for r in events if r.get('event')=='owned_receipt' and r.get('error') is None and
        r.get('result')==dict(frame_id=frame['frame_id'],sha256=frame['sha256'])]
    require(len(receipts)==1 and any(r.get('event')=='owned_intent' and r.get('kind')=='capture' and
        r.get('request_id')==receipts[0]['request_id'] for r in events),'original_postselection_capture_receipt_required')
    return frame


def pixel_report(reader,frame,entry):
    if type(reader).__module__=='team_navigation03_v2':
        # The fixed loader/pins select this version; it adds the original-row
        # portrait link. Never mix its ink reader with v1's weaker continuity.
        from team_navigation03_v2 import pixel_report as current_report
        return current_report(reader,frame,entry)
    from team_navigation03_v1 import selection_continuity
    report=reader.analyze(frame['original_path'])
    continuity=selection_continuity(report,entry)
    rows=[r for r in report.get('slots',[]) if r.get('support') is True]
    row=rows[0] if len(rows)==1 else {}
    selected=continuity.get('selected_support') or {}
    # A single recorded selection plus a unique current SUPPORT identity proves
    # this transition only. It does not prove friend name, CE, NP or skill values.
    return dict(source_png_sha256=report['frame_sha256'],scene=report['scene'],
        selected_support=dict(servant_id=row.get('atlas_id'),is_support=row.get('support'),slot=row.get('slot')),
        selection_link=dict(candidate_id=selected.get('candidate_id'),action_id=continuity.get('action_id'),
            result='match' if selected else 'unknown',same_friend_name_proven=None),
        evidence=dict(scene=dict(current_png_sha256=report['frame_sha256'],roi=report['page'].get('box'),method='page_and_start_pixels'),
            selected_support=dict(current_png_sha256=report['frame_sha256'],roi=row.get('roi'),method=row.get('method')),
            selection_link=dict(current_png_sha256=report['frame_sha256'],roi=row.get('roi'),
                method='unique_current_SUPPORT_plus_single_original_selection_return',events_sha256=continuity.get('events_sha256'))),
        team_report=report,selection_continuity=continuity)


def prepare_selection_reference(entry):
    """Warm only a sealed historical input reference, before a current capture.

    Current poststate pixels/time/owner and all original review gates remain
    mandatory. This returns no current fields and cannot commit an effect.
    """
    reader,pins=load_reader('select_support')
    if pins['module']=='team_navigation03_v2':
        from team_navigation03_v2 import prepare_selection_reference as prepare
        prepare(entry)
        return dict(reference_prepared=True,current_frame=False,effect_verified=False,reader_pins=pins)
    return dict(reference_prepared=False,current_frame=False,effect_verified=False,reader_pins=pins)


def female_210_team_icon(frame):
    """Compare the original team button to Atlas JP Items/masterequip00212.png."""
    import cv2,numpy as np
    from PIL import Image
    from io import BytesIO
    asset=APP/'recognition/team_master_surface03_v1/atlas210-female.png'
    data=asset.read_bytes()
    expected='e26a7c9d50ff94c6d97333a3c28cb1245ec5332fcd4776437660395b051b10b8'
    require(hashlib.sha256(data).hexdigest()==expected,'team_female_210_reference_changed')
    with Image.open(BytesIO(data)) as art:
        ref=cv2.resize(np.asarray(art.convert('RGBA')),(113,113),interpolation=cv2.INTER_AREA)
    with Image.open(frame['original_path']) as image:
        if image.size!=(2560,1440):return None
        roi=[56,1301,169,1414]
        patch=np.asarray(image.crop(tuple(roi)).convert('RGB'))
    mask=ref[:,:,3]>246
    actual=patch[mask].astype(float);expected_pixels=ref[:,:,:3][mask].astype(float)
    if actual.std()<1:return None
    correlation=float(np.corrcoef(actual.ravel(),expected_pixels.ravel())[0,1])
    mae=float(np.abs(actual-expected_pixels).mean())
    if correlation<.975 or mae>12:return None
    return dict(roi=roi,score=correlation,mae=mae,asset_sha256=expected,
        method='current_native_team_button_atlas_female_210_opaque_pixels')


def preparation_report(reader,frame,kind,source=None,action=None):
    if kind=='team_return_master_equipment':
        # The surrounding review verifies this original input source, returned
        # ticket and current device. Re-read both actual pages; no plan values.
        from current_t1_fields03 import check_pins
        from t1_event_evidence03 import get
        detail=reader.read(source['original_path'],stage='master_detail',frame_id=source['frame_id'],context={})
        team=reader.read(frame['original_path'],stage='team',frame_id=frame['frame_id'],context={})
        check_pins();identity=get(detail,'master.id');level=get(detail,'master.level')
        value=dict(id=identity,level=level)
        team_id=get(team,'master.id')
        icon=None
        if team_id is None and identity==210 and get(team,'scene')=='team_confirmation':
            icon=female_210_team_icon(frame)
            if icon is not None:team_id=210
        known=(get(detail,'scene')=='team_master_equipment_details' and type(identity)is int and
            type(level)is int and 1<=level<=10 and get(detail,'master.equipped')is True and
            get(team,'scene')=='team_confirmation' and team_id==identity and
            value==action['target'].get('mystic_code'))
        proof={key:dict(current_png_sha256=team['frame_sha256'],
            roi=team['evidence'].get(field,{}).get('roi_original_xyxy'),
            method='original_return_ticket_detail_and_current_team_pixels')
            for key,field in (('scene','scene'),('mystic_code','master.id'))}
        if icon is not None:proof['mystic_code'].update(icon)
        return dict(source_png_sha256=team['frame_sha256'],scene=get(team,'scene'),
            mystic_code=value if known else None,master_detail_report=detail,team_master_report=team,evidence=proof)
    if kind=='team_open_master_equipment':
        from current_t1_fields03 import check_pins
        report=reader.read(frame['original_path'],stage='master_detail',frame_id=frame['frame_id'],context={})
        check_pins();evidence=report['evidence'].get('scene') or {}
        return dict(source_png_sha256=report['frame_sha256'],scene=report['values'].get('scene'),
            master_detail_report=report,evidence=dict(scene=dict(current_png_sha256=report['frame_sha256'],
                roi=evidence.get('roi_original_xyxy'),method='original_native_master_detail_page_pixels')))
    report=reader.analyze_returned_team(frame['original_path']) if kind=='team_confirm_formation' else reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
    return dict(source_png_sha256=report['frame_sha256'],scene=report['scene'],formation_report=report,
        team_slots=[dict(slot=r.get('slot'),svt_id=r.get('atlas_id'),is_support=r.get('support')) for r in report.get('slots',[])],
        evidence=dict(scene=dict(current_png_sha256=report['frame_sha256'],roi=report['page'].get('box'),method='fixed03_configuration_title_and_controls'),
            team_slots=dict(current_png_sha256=report['frame_sha256'],roi=[r.get('roi') for r in report.get('slots',[])],method='fixed03_six_actual_slot_identities')))


def completed_enter_proof(state,entry=None):
    """An already committed enter effect; never a dispatchable pending ticket."""
    cp=state.get('continuation_checkpoint') or {}
    if cp.get('outcome')!='quest_entered_start_verified':return None
    target=cp['verified_checkpoint']['entry_state'];proof=target.get('completed_enter_effect') or {}
    require(state.get('continuation_parent') and target.get('phase')=='verify_start' and not target.get('pending') and
        proof.get('action')==cp['original_pending'] and proof.get('review_sha256')==cp['evidence']['review_sha256'],
        'completed_enter_checkpoint_changed')
    if entry is not None:
        require(entry.get('phase')=='verify_start' and not entry.get('pending') and
            all(entry.get(k)==target.get(k) for k in ('context','contract','last_support','completed_enter_effect')),
            'completed_enter_entry_changed')
    return proof


def same_review_binding(previous,current,restoration=None):
    if restoration is None:return all(previous[k]==current[k] for k in DEVICE_KEYS)
    return (previous['app_pids']==[restoration['previous_pid']] and current['app_pids']==[restoration['current_pid']] and
        all(previous[k]==current[k] for k in DEVICE_KEYS if k!='app_pids'))


def battle_start_report(bridge,session,frame,reader,entry,source,restoration=None):
    from types import SimpleNamespace
    from battle_marker03_v1 import original_team_continuity
    report=reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
    require(report['frame_sha256']==frame['sha256'],'battle_review_current_pixels_changed')
    continuity=None
    if report.get('scene')=='battle_attack_marker' and report.get('battle_context')==dict(wave=1,turn=1):
        with bridge.store.connect() as db:state=bridge.store.state(db)
        runtime=SimpleNamespace(bridge=bridge,session=session,entry_session=entry,_check=lambda:state)
        continuity=original_team_continuity(runtime,frame,report,source_directory=Path(source['original_path']).parent,
            restored_process=restoration)
    return dict(source_png_sha256=report['frame_sha256'],scene=report['scene'],
        battle_context=report['battle_context'],battle_report=report,party_continuity=continuity,
        evidence={k:dict(current_png_sha256=frame['sha256'],roi=report['viewport_xyxy'],
            method='fixed_native_battle_marker_HUD_and_current_three_front_appearances')
            for k in ('scene','battle_context','party_slots')})


def current_support_reference(session,prior,request):
    """An explicit player-restored page is a new observation, not old effect proof.

    A host/emulator restart may change PID, boot, display and monotonic epoch.
    Retain the named installation/instance and geometry; validate every current
    dynamic binding through the original owner and its source proof instead.
    This is never used for ordinary pending-effect/confirm reconciliation.
    """
    from execution_player_restore import committed_request
    from execution_player_restore import notice_action
    require((committed_request(request) or (request.get('review_kind')=='player_support_restore' and
        notice_action(request.get('original_pending')))) and request['declaration']['event']['declaration'].get('visual_verified') is False,
            'current_support_explicit_restoration_required')
    old=prior['binding'];new=session.binding
    require(new['instance']==old['instance'] and new['package']==old['package'] and
        len(new['instance_identity'])==len(old['instance_identity'])==3 and
        new['instance_identity'][0]==old['instance_identity'][0] and
        new['instance_identity'][2]==old['instance_identity'][2],
        'current_support_stable_instance_changed')
    expected=deepcopy(prior)
    expected['binding']=deepcopy(new);expected['capture_started']=session.clock()
    return expected


def current_frame(session,frame,expected,*,max_age_ms=1500,restoration=None):
    session._check()
    require(session.runtime_holder is None and session.phase=='connected','review_only_owner_required')
    require(session.last_frame==frame,'review_current_owner_frame_required')
    require(same_review_binding(expected['binding'],frame['binding'],restoration) and
        all(frame['binding'][k]==session.binding[k] for k in DEVICE_KEYS),'review_device_binding_changed')
    require(frame['resolution']==expected['resolution']==session.resolution,'review_display_geometry_changed')
    now=session.clock();stamps=[frame[k] for k in ('capture_requested','capture_started','capture_completed','published')]+[now]
    require(all(valid_clock(c) and all(c[k]==now[k]==expected['capture_started'][k] for k in CLOCK) for c in stamps),'review_clock_changed')
    require(all(a['now_ms']<=b['now_ms'] for a,b in zip(stamps,stamps[1:])) and
        0<=now['now_ms']-frame['capture_started']['now_ms']<=max_age_ms,'review_frame_expired_or_reordered')
    sealed=session.sealed_png(frame)
    require(sealed is not None or hashlib.sha256(Path(frame['original_path']).read_bytes()).hexdigest()==frame['sha256'],'review_png_changed')
    provenance=frame.get('capture_provenance')
    if provenance and sealed is None:
        require(hashlib.sha256(Path(provenance['raw_original_path']).read_bytes()).hexdigest()==provenance['raw_sha256'],'review_raw_changed')
        if provenance.get('transport_original_path'):
            require(hashlib.sha256(Path(provenance['transport_original_path']).read_bytes()).hexdigest()==provenance['transport_sha256'],'review_transport_changed')
    live=session.runner is command
    require(frame['source'] in ('mumu_adb_original','mumu_adb_raw_lossless_png','mumu_native_raw_lossless_png') if live else frame['source']=='synthetic_test_double','review_source_domain_changed')
    if live and frame['source']=='mumu_native_raw_lossless_png':
        from owned_team_loop import native_projection
        projection,_=native_projection()
        projection.native_source_evidence(session,frame,sealed)
    # Source validation itself costs time. Do not report its starting timestamp
    # as completed review time, or let an expensive verifier cross freshness.
    finished=session.clock();session._check()
    require(all(finished[k]==now[k] for k in CLOCK) and
        now['now_ms']<=finished['now_ms'] and finished['now_ms']-frame['capture_started']['now_ms']<=max_age_ms,
        'review_frame_expired_during_source_validation')
    now=finished
    return now,live


def capture_current_support_review(bridge,session,scope):
    """One original review-only capture, bound BEFORE capture to formal06 request.

    No owner construction, scope creation, input, STOP change or budget reset.
    The caller must already hold its newly authorized read-only owner/window.
    """
    from execution_player_restore import committed_request,validate_committed_request
    with session.mutex,bridge.store.owner():
        session._check()
        require(session.runtime_holder is None and session.phase=='connected','review_only_owner_required')
        with bridge.store.connect() as db:s=bridge.store.state(db)
        require(bridge.store.stop_file.exists() and s['phase']=='stopped','stopped_selection_review_required')
        request=original_request(bridge,scope['review_id'])
        entry=json.loads((Path(s['entry_session_path'])/'state.json').read_bytes())
        require(committed_request(request),'current_support_formal_request_required')
        validate_committed_request(bridge,s,entry,request)
        if session.runner is command:
            from task_service import TaskService
            from support_review_window06 import inspect as inspect_window
            window=inspect_window(TaskService(bridge.store.directory.parent.parent),request['parent_task_id'],request['request_id'])
            require(window['status']=='claimed' and
                window['claim']['claim_id']==getattr(session,'support_review_claim_id',None) and
                window['basis']['scope']['expires']==scope['expires'],
                'current_support_charged_owner_window_required')
        expected=current_support_reference(session,s['local_execution_receipt']['frame'],request)
        require(set(scope)=={'schema','review_id','task_binding','scope','action_id','entry_sha256','operator','authorization_ref','expires'} and
            scope['schema']==SCHEMA and scope['task_binding']==request['task_binding'] and
            scope['action_id']==request['action_id'] and scope['entry_sha256']==request['entry_sha256'] and
            scope['operator']==request['operator'] and scope['authorization_ref']==request['authorization_ref'] and
            scope['scope']==s['owned_runtime']['scope'],'current_support_review_scope_changed')
        now=session.clock()
        require(all(scope['expires'][k]==now[k] for k in CLOCK) and
            now['now_ms']<scope['expires']['now_ms']<=now['now_ms']+60000,'review_scope_expired')
        path=session.directory/'events.jsonl'
        rows=[json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []
        prior=[r for r in rows if r.get('review_request_sha256')==digest(request)]
        if prior:
            returned=[r for r in prior if r['event']=='current_support_review_capture_returned']
            require(len(returned)==1,'current_support_capture_uncertain_no_retry')
            frame=returned[0]['frame'];current_frame(session,frame,expected)
            return deepcopy(frame)
        context=dict(event_id='review:'+request['request_id'],kind='entry_navigation',scene='support_list',
            entities={},action_refs=[],turn_id=None,layout_id='alice-t1-jp-16x9-v1',
            party_generation=s['party_generation'],identity_generation=s['party_generation'],card_generation=s['card_generation'])
        session._log('current_support_review_capture_intent',review_request_sha256=digest(request),
            task_binding=request['task_binding'],runtime_event=context,visual_verified=False)
        frame=session.capture()
        frame.update(task_binding=deepcopy(request['task_binding']),runtime_event=context,
            owner=deepcopy(session.lease.owner),consumer_readable=session.clock())
        session.last_frame=deepcopy(frame) # original raw bytes/sidecar/times unchanged
        current_frame(session,frame,expected)
        # The full historical/budget audit ran before capture and runs again
        # after current pixel verification below, before any review is saved.
        # Re-reading every historical task here would age a fresh raw frame.
        session._log('current_support_review_capture_returned',review_request_sha256=digest(request),frame=frame)
        return frame


def review_selection(bridge,session,frame,scope,*,fixture_reader=None):
    with session.mutex,bridge.store.transaction() as db:
        s=bridge.store.state(db);bridge._check_plan(s)
        bridge._sync_stop(db,s)
        require(bridge.store.stop_file.exists() and s['phase']=='stopped','stopped_selection_review_required')
        require(not s.get('pending_operation') and not s['owned_runtime'].get('pending'),'other_operation_requires_reconciliation')
        keys={'schema','review_id','task_binding','scope','action_id','entry_sha256','operator','authorization_ref','expires'}
        require(set(scope)==keys and scope['schema']==SCHEMA and all(isinstance(scope[k],str) and scope[k] for k in ('review_id','operator','authorization_ref')),'selection_review_scope_invalid')
        require(scope['task_binding']=={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id')} and scope['scope']==s['owned_runtime']['scope'],'selection_review_task_changed')
        request=original_request(bridge,scope['review_id'])
        require(request['task_binding']==scope['task_binding'] and request['action_id']==scope['action_id'] and
            request['operator']==scope['operator'] and request['authorization_ref']==scope['authorization_ref'],
            'original_effect_request_changed')
        require(bridge.store.stop_file.stat().st_mtime_ns==request['stop_mtime_ns'],'new_STOP_invalidates_selection_review')
        entry_path=Path(s['entry_session_path'])/'state.json';raw=entry_path.read_bytes();entry=json.loads(raw);action=entry.get('pending')
        from apple_entry_review01 import REVIEW_KINDS as APPLE_REVIEWS
        apple_review=request.get('review_kind') in APPLE_REVIEWS
        search_boundary=request.get('review_kind')=='support_search_boundary'
        if search_boundary:
            action=support_search_boundary(bridge,s,entry)
            require(action==request.get('historical_action'),'support_search_historical_action_changed')
        from execution_player_restore import committed_request,validate_committed_request,validate_committed_frame
        committed_support=committed_request(request)
        if committed_support:
            validate_committed_frame(s,request,frame)
            action=request['historical_action']  # historical correlation, never a pending ticket
            require(frame.get('owner')==session.lease.owner and
                frame.get('device_session_id')==session.session_id,'current_support_owner_changed')
        require(hashlib.sha256(raw).hexdigest()==scope['entry_sha256'] and action and action['action_id']==scope['action_id'] and
            (search_boundary or apple_review or action['kind'] in ('select_support','settlement_next','decline_friend_request','repeat_quest','refresh_support','confirm_support_refresh','enter_quest','dismiss_support_expired','title_touch','team_change_formation','team_open_master_equipment','team_return_master_equipment','team_swap_slots','team_confirm_formation','dismiss_login_bonus','home_list_scroll','home_open_main_interlude','main_interlude_list_scroll','home_open_crown')) and
            (search_boundary or action['dispatch_state']=='awaiting_effect'),'exact_returned_selection_required')
        support_expired=request.get('review_kind')=='support_expired'
        support_closed=request.get('review_kind')=='support_expired_closed'
        title_support=request.get('review_kind')=='title_support'
        settlement_review=request.get('review_kind')=='settlement_page_changed'
        repeat_support=request.get('review_kind')=='repeat_support'
        refresh_opened=request.get('review_kind')=='support_refresh_opened'
        refresh_confirmed=request.get('review_kind')=='support_refresh_confirmed'
        kind=action['kind'];preparation=kind!='select_support' or is_repeat_select(action);master_detail=kind=='team_open_master_equipment';battle_start=is_entry(action) and not support_expired
        master_return=kind=='team_return_master_equipment'
        interruption=request.get('review_kind','effect')=='login_interruption'
        player_restore=request.get('review_kind')=='player_support_restore'
        from execution_player_restore import notice_action
        restored_notice=player_restore and notice_action(action)
        notice=request.get('review_kind','effect')=='notice_transition'
        home=request.get('review_kind','effect')=='notice_home'
        scroll=request.get('review_kind','effect')=='home_scroll'
        from home_navigation01 import NAV_REVIEWS
        navigation=NAV_REVIEWS.get(request.get('review_kind'))
        from notice_contract01 import next_kind,interruption_kind
        after_notice_kind=next_kind(action.get('target',{}).get('popup_kind'),entry) if notice else interruption_kind(action) if interruption else None
        require((entry.get('pending') is None and request['original_pending'] is None and request['pending_sha256']==digest(None)) if committed_support or search_boundary else
            (action==request['original_pending'] and digest(action)==request['pending_sha256']),'original_pending_changed')
        player_declaration=None
        if player_restore:
            from execution_player_restore import declaration
            player_declaration=declaration(db,s,entry,request)
        prior=entry_poststate_reference(db,s,action)
        selection_capture=kind=='select_support' and prior.get('event')=='local_frame_consumed'
        if selection_capture:expected=selection_capture_reference(bridge,s,entry)
        elif not search_boundary:
            require(prior['event']==('team_formation_effect_verified' if committed_support else 'entry_notice_after_input_captured' if restored_notice else 'entry_navigation_after_input_captured' if is_entry(action) or (interruption and kind=='repeat_quest') or apple_review or settlement_review or repeat_support or support_closed or title_support or refresh_opened or refresh_confirmed or scroll or navigation or player_restore else ('entry_notice_after_input_captured' if notice or home else ('team_after_input_captured' if preparation else 'support_after_input_captured'))) and
                prior['action']['action_id']==action['action_id'],'original_selection_poststate_required')
        if not selection_capture:
            expected=support_search_reference(s,entry) if search_boundary else current_support_reference(session,prior['frame'],request) if committed_support or restored_notice else prior['frame']
        from plan_semantics import frame_max_age_ms
        frame_limit=frame_max_age_ms(s['handoff']['plan'])
        restoration=request.get('restored_process')
        now,live=current_frame(session,frame,expected,max_age_ms=frame_limit,restoration=restoration)
        require((s['mode']=='supervised_trial') if live else s['mode']=='offline_fake_only','selection_evidence_mode_mismatch')
        require(all(scope['expires'][k]==now[k] for k in CLOCK) and now['now_ms']<scope['expires']['now_ms']<=now['now_ms']+60000,'review_scope_expired')
        if committed_support or restored_notice:
            # A restart changes the clock epoch. The fresh owner/window proves
            # ordering; never compare unrelated GetTickCount values.
            if all(frame['capture_started'][k]==prior['clock'][k] for k in CLOCK):
                require(frame['capture_started']['now_ms']>prior['clock']['now_ms'],'review_must_follow_dispatch')
            if committed_support and session.runner is command:
                from support_review_window06 import _row as window_row
                from task_service import TaskService
                window=window_row(TaskService(bridge.store.directory.parent.parent),request['request_id'])
                require(window is not None and window['basis_sha256']==digest(window['basis']) and
                    window['basis']['request_sha256']==digest(request),'current_support_window_reference_changed')
                issued=window['basis']['scope']['issued'];claim=window.get('claim') or {}
                require(window['status']=='claimed' and claim.get('claim_id')==getattr(session,'support_review_claim_id',None) and
                    all(issued[k]==frame['capture_started'][k] for k in CLOCK) and
                    issued['now_ms']<=claim['started']['now_ms']<=frame['capture_started']['now_ms'] and
                    scope['expires']==window['basis']['scope']['expires'],'current_support_current_window_required')
        else:require(frame['capture_started']['now_ms']>action['dispatch_ms'],'review_must_follow_dispatch')
        if live:
            require(fixture_reader is None,'fixture_reader_forbidden_on_device')
            if apple_review:
                from apple_entry_review01 import load_reader as load_apple_reader
                reader,pins=load_apple_reader(request['review_kind'])
            elif support_expired:reader,pins=load_reader('support_expired')
            elif player_restore or title_support or search_boundary or refresh_confirmed or repeat_support:
                from execution_player_restore import load_reader as restore_reader
                reader,pins=restore_reader()
            elif navigation:
                from home_navigation01 import load_reader as load_home_reader,LIST_ROLE
                reader,pins=load_home_reader(LIST_ROLE)
            elif home or scroll:
                from home_navigation01 import load_reader as load_home_reader
                reader,pins=load_home_reader()
            elif interruption or notice:
                from login_interruption01 import load_reader as load_login_reader
                reader,pins=load_login_reader(after_notice_kind)
            else:reader,pins=load_reader('enter_quest' if is_repeat_select(action) else kind)
        else:
            require(callable(fixture_reader),'explicit_offline_reader_required');reader=fixture_reader;pins=dict(source='synthetic_test_double')
        # Immutable selection reference supplied separately from the current image.
        # A reader must prove any cross-page link; an old ID is not pixel evidence.
        source=deepcopy(expected) if search_boundary else deepcopy(prior['frame']) if committed_support or restored_notice else selection_source(dict(frame=expected),action)
        if not committed_support and not restored_notice:
            require(same_review_binding(source['binding'],frame['binding'],restoration),'selection_source_device_changed')
        reference=dict(action=deepcopy(action),candidate=deepcopy(entry['last_support']),
            prior_frame=deepcopy(expected if search_boundary or selection_capture else prior['frame']),selection_frame=source,support_snapshot=deepcopy(entry['contract']['support_snapshot']))
        if apple_review and live:
            from apple_entry_review01 import pixel_report as apple_report
            report=apple_report(reader,frame,request['review_kind'],s['handoff']['plan'],entry)
        elif settlement_review and live:
            from settlement_navigation01 import review_report
            report=review_report(reader,frame,s['handoff']['plan'],entry,request['review_kind'])
        elif refresh_opened and live:
            report=reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
            report=dict(report,source_png_sha256=report['frame_sha256'])
            raw_proof=report['evidence'];title=raw_proof['modal_title'];yes=raw_proof['confirm_yes']
            report['evidence']=dict(raw_proof,
                scene=dict(raw_proof['scene'],current_png_sha256=report['frame_sha256'],roi=title.get('rect')),
                confirm_control=dict(yes,current_png_sha256=report['frame_sha256'],roi=yes.get('rect')))
        elif (support_expired or support_closed) and live:
            report=reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
            report=dict(report,source_png_sha256=report['frame_sha256'])
            report['evidence']={name:dict(value,current_png_sha256=value['frame_sha256'],roi=value['roi_original_xyxy'])
                for name,value in report['evidence'].items()}
        elif battle_start and live:
            report=battle_start_report(bridge,session,frame,reader,ReentrySession(entry_path.parent,entry),source,restoration)
        elif (player_restore or title_support or search_boundary or refresh_confirmed or repeat_support) and live:
            from execution_player_restore import pixel_report as restore_report
            report=restore_report(reader,frame,s['handoff']['plan'],entry)
        elif navigation and live:
            from home_navigation01 import navigation_report
            report,pins=navigation_report(source,frame,request['review_kind'])
        elif scroll and live:
            from home_navigation01 import scroll_report
            report,pins=scroll_report(source,frame)
        elif home and live:
            from home_navigation01 import transition_report
            report,pins=transition_report(source,frame,kind=action['target']['popup_kind'])
        elif (interruption or notice) and live:
            from login_interruption01 import pixel_report as login_report,load_reader as load_login_reader
            report=login_report(reader,frame)
            if notice:
                before_reader,before_pins=load_login_reader(action['target']['popup_kind'])
                before_report=login_report(before_reader,source)
                from login_interruption01 import transition_candidate
                report['transition']=transition_candidate(before_report['raw_report'],report['raw_report'],pins)
                report['before_report']=before_report;report['before_reader_pins']=before_pins
        else:
            report=(preparation_report(reader,frame,kind,source,action) if preparation else pixel_report(reader,frame,ReentrySession(entry_path.parent,entry))) if live else reader(frame['original_path'],s['handoff']['plan'],reference)
        checked,_=current_frame(session,frame,expected,max_age_ms=frame_limit,restoration=restoration)
        if committed_support:
            # No action is dispatched here. Complete the unchanged full audit
            # before persisting a review, keeping visual time distinct from
            # ledger/archival processing. Commit independently audits again.
            validate_committed_request(bridge,s,entry,request)
            session._check()
            require(session.clock()['now_ms']<scope['expires']['now_ms'],'review_scope_expired')
        require(bridge.store.stop_file.stat().st_mtime_ns==request['stop_mtime_ns'],'new_STOP_invalidates_selection_review')
        support=report.get('selected_support') or {};link=report.get('selection_link') or {};proof=report.get('evidence') or {}
        selected_id=(entry.get('last_support') or {}).get('values',{}).get('servant_id')
        reasons=[]
        if report.get('source_png_sha256')!=frame['sha256']:reasons.append('reader_current_png_unbound')
        if apple_review:
            from apple_entry_review01 import blockers as apple_blockers
            reasons.extend(apple_blockers(action,request['review_kind'],entry,report))
        elif settlement_review or repeat_support:
            from settlement_navigation01 import PAGES,review_contract
            review_contract(action,request['review_kind'])
            if not entry.get('previous_settlement'):reasons.append('original_previous_settlement_required')
            if settlement_review and (report.get('scene')!='battle_result' or report.get('settlement_page') not in PAGES or
                    report.get('settlement_page')==action['target']['page']):reasons.append('current_different_settlement_page_required')
            if repeat_support and report.get('scene')!='support_list':reasons.append('current_repeat_support_required')
        elif search_boundary:
            if report.get('scene')!='support_list':reasons.append('current_support_search_page_unproven')
        elif refresh_opened:
            if (report.get('scene')!='support_refresh_confirmation' or
                    (report.get('confirm_control') or {}).get('value') is not True):
                reasons.append('current_support_refresh_modal_unproven')
        elif refresh_confirmed:
            opened=entry.get('refresh_opened') or {}
            if (report.get('scene')!='support_list' or opened.get('scene')!='support_refresh_confirmation' or
                    action.get('target',{}).get('refresh_action_id')!=opened.get('action',{}).get('action_id')):
                reasons.append('original_refresh_confirmation_to_current_support_unproven')
        elif support_expired:
            if (report.get('scene')!='support_selection_expired' or
                    report.get('rejection_reason')!='support_selection_expired' or
                    (report.get('close_control') or {}).get('value') is not True):
                reasons.append('specific_support_expiry_rejection_not_observed')
        elif support_closed:
            rejected=entry.get('rejected_entry') or {}
            if (report.get('scene')!='title_screen' or rejected.get('reason')!='support_selection_expired' or
                    rejected.get('entered_battle') is not False or
                    action.get('target',{}).get('rejected_action_id')!=rejected.get('action',{}).get('action_id')):
                reasons.append('original_support_expiry_close_to_current_title_unproven')
        elif title_support:
            closed=entry.get('support_expiry_closed') or {}
            if (report.get('scene')!='support_list' or closed.get('scene')!='title_screen' or
                    action.get('target',{}).get('closed_action_id')!=closed.get('action',{}).get('action_id')):
                reasons.append('current_support_after_original_title_unproven')
        elif battle_start:
            continuity=report.get('party_continuity') or {}
            if (report.get('scene')!='battle_attack_marker' or report.get('battle_context')!=dict(wave=1,turn=1) or
                    not continuity.get('party_slots') or continuity.get('enter_action',{}).get('action_id')!=action['action_id']):
                reasons.append('current_initial_battle_and_original_party_unproven')
        elif player_restore:
            if report.get('scene')!='support_list':reasons.append('player_restore_current_support_page_unknown')
        elif navigation:
            from home_navigation01 import verified_page_checkpoint
            transition=report.get('transition') or {}
            if (not verified_page_checkpoint(entry,navigation['before']) or report.get('scene')!=navigation['after'] or
                transition.get('status')!='candidate' or transition.get('before_frame_sha256')!=source['sha256'] or
                transition.get('after_frame_sha256')!=frame['sha256'] or
                action.get('target',{}).get('list_generation')==entry.get('vision_list_generation')):
                reasons.append('original_main_interlude_navigation_unproven')
        elif scroll:
            from home_navigation01 import verified_home_checkpoint
            transition=report.get('transition') or {}
            if (not verified_home_checkpoint(entry) or report.get('scene')!='home' or
                transition.get('status')!='candidate' or transition.get('before_frame_sha256')!=source['sha256'] or
                transition.get('after_frame_sha256')!=frame['sha256'] or
                action.get('target',{}).get('list_generation')==entry.get('vision_list_generation')):
                reasons.append('original_home_scroll_effect_unproven')
        elif home:
            from notice_contract01 import home_notice_pair
            transition=report.get('transition') or {}
            if (report.get('scene')!='home' or transition.get('status')!='candidate' or
                transition.get('before_frame_sha256')!=source['sha256'] or transition.get('after_frame_sha256')!=frame['sha256'] or
                not home_notice_pair(entry,action)):
                reasons.append('specific_notice_to_current_home_unproven')
        elif interruption or notice:
            from notice_contract01 import verified_interruption
            expected_kind=after_notice_kind
            if report.get('scene')!='login_bonus_popup' or report.get('popup_kind')!=expected_kind:reasons.append('current_specific_login_popup_unknown')
            if notice and (report.get('transition',{}).get('status')!='candidate' or
                report['transition'].get('before_frame_sha256')!=source['sha256'] or report['transition'].get('after_frame_sha256')!=frame['sha256'] or
                not verified_interruption(entry)):
                reasons.append('original_specific_notice_transition_unproven')
        elif report.get('scene')!=('team_master_equipment_details' if master_detail else 'team_formation_configuration' if kind in ('team_change_formation','team_swap_slots') else 'team_confirmation'):reasons.append('current_team_scene_unknown')
        if master_detail and live and entry.get('confirmed_current_team') and not _confirmed_outfit(report,frame,s['handoff']['plan']):
            reasons.append('current_equipped_frozen_outfit_unproven')
        if master_return:
            if report.get('mystic_code')!=action['target'].get('mystic_code') or not report.get('mystic_code'):
                reasons.append('original_detail_and_returned_equipment_unproven')
        elif preparation and not apple_review and not settlement_review and not repeat_support and not search_boundary and not refresh_opened and not refresh_confirmed and not support_expired and not support_closed and not title_support and not master_detail and not battle_start and not interruption and not notice and not home and not scroll and not navigation and not player_restore:
            from reentry_native import formation_slots
            try:formation_slots(report,after=kind!='team_change_formation')
            except ValueError:reasons.append('current_actual_six_slots_unknown_or_changed')
        elif not preparation and not interruption and not notice and not home and not scroll and not navigation and not player_restore and (type(selected_id) is not int or support.get('servant_id')!=selected_id or support.get('is_support') is not True or type(support.get('slot')) is not int or not 1<=support['slot']<=6):
            reasons.append('current_borrowed_support_identity_unknown')
        if not interruption and not notice and not home and not scroll and not navigation and not preparation and (link.get('candidate_id')!=entry['last_support']['candidate_id'] or link.get('action_id')!=action['action_id'] or link.get('result')!='match'):
            reasons.append('selection_candidate_continuity_unknown')
        from apple_entry_review01 import fields as apple_fields
        for field in (apple_fields(request['review_kind']) if apple_review else ('scene','settlement_page') if settlement_review else ('scene','restore_anchor') if repeat_support else ('scene','confirm_control') if refresh_opened else ('scene',) if support_closed else ('scene','rejection','close_control') if support_expired else ('scene','mystic_code') if master_return else ('scene','battle_context','party_slots') if battle_start else ('scene',) if master_detail else ('scene','restore_anchor') if player_restore or title_support or search_boundary or refresh_confirmed or repeat_support else ('scene','navigation_list') if navigation else (('scene','home_list') if home or scroll else (('scene','close_control') if interruption or notice else (('scene','team_slots') if preparation else ('scene','selected_support','selection_link'))))):
            evidence=proof.get(field) or {}
            if evidence.get('current_png_sha256')!=frame['sha256'] or not evidence.get('roi') or not evidence.get('method'):
                reasons.append(field+'_pixel_evidence_missing')
        row=dict(schema=SCHEMA,review_id=scope['review_id'],task_binding=deepcopy(scope['task_binding']),scope=deepcopy(scope['scope']),
            action=deepcopy(action),entry_sha256=scope['entry_sha256'],frame=deepcopy(frame),owner=deepcopy(session.lease.owner),
            report=report,reader_pins=pins,selection_frame=source,request=request,consumer_readable=now,
            original_entry=deepcopy(entry),original_entry_text=raw.decode('utf8'),
            original_generations={k:s[k] for k in ('party_generation','card_generation')},
            checked=checked,status='blocked' if reasons else 'support_search_verified' if search_boundary else 'title_support_verified' if title_support else 'entry_rejected_verified' if support_expired else 'player_support_restore_verified' if player_restore else navigation['status'] if navigation else ('home_scroll_verified' if scroll else ('home_verified' if home else ('notice_transition_verified' if notice else ('interruption_verified' if interruption else 'effect_verified')))),blockers=reasons,
            evidence_kind='supervised_current_pixels' if live else 'synthetic_test_double',input_granted=False,STOP_preserved=True)
        if player_restore:row['player_restore_declaration']=player_declaration
        row['sha256']=digest(row)
        rows=s.setdefault('entry_selection_reviews',{});old=rows.get(scope['review_id'])
        require(old is None or old==row,'selection_review_id_conflict')
        rows[scope['review_id']]=row;bridge.store.save(db,s);bridge.store.event(db,'entry_selection_reviewed',review=row)
        return deepcopy(row)



def _confirmed_outfit(report,frame,plan):
    from t1_event_evidence03 import get
    pixel=report.get('master_detail_report') or {}
    if (pixel.get('frame_id')!=frame['frame_id'] or pixel.get('frame_sha256')!=frame['sha256']
            or get(pixel,'scene')!='team_master_equipment_details' or get(pixel,'master.equipped') is not True):
        return False
    return all(type(get(pixel,'master.'+key)) is int and get(pixel,'master.'+key)==plan['mystic_code'][key]
        for key in ('id','level'))


def _open_detail_write_clock(session,store,review,plan,earliest,*,publication=False):
    from device_session import DeviceSession
    from plan_semantics import frame_max_age_ms
    require(type(session) is DeviceSession and session.runner is command,'open_detail_current_review_owner_required')
    now=session.clock()
    session._check()
    frame=review['frame']
    require(session.phase=='connected' and session.runtime_holder is None and session.lease.owner==review['owner']
        and session.session_id==frame['device_session_id'] and session.last_frame==frame
        and same_review_binding(frame['binding'],session.binding),'open_detail_owner_or_frame_changed')
    require(store.stop_file.exists() and store.stop_file.stat().st_mtime_ns==review['request']['stop_mtime_ns'],
        'new_STOP_before_selection_commit')
    start=frame['capture_started'];expires=session._capture_probe_deadline
    require(all(valid_clock(c) and all(c.get(k)==now.get(k) for k in CLOCK+('source','unit'))
        for c in (start,earliest,now,expires)),'open_detail_commit_clock_changed')
    require(start['now_ms']<=earliest['now_ms']<=now['now_ms']<expires['now_ms'] and
        (publication or now['now_ms']-start['now_ms']<=frame_max_age_ms(plan)),'open_detail_commit_expired')
    return now


def commit_selection(bridge,review_id,*,session=None):
    """Append a verified checkpoint in SQLite, preserving parent entry bytes.

    Older already-committed receipts are returned intact for explicit 06
    compatibility review. Never silently revert a historical applied commit.
    """
    with (session.mutex if session is not None else nullcontext()),bridge.store.owner():
        return _commit_selection(bridge,review_id,session)


def _commit_selection(bridge,review_id,session):
    store=bridge.store
    with store.transaction() as db:
        s=store.state(db);bridge._check_plan(s);review=s.get('entry_selection_reviews',{}).get(review_id)
        if review and review.get('status')=='player_support_restore_verified':
            from execution_player_restore import commit_locked
            return commit_locked(bridge,db,s,review)
        require(review and review['status'] in ('effect_verified','support_search_verified','title_support_verified','entry_rejected_verified','interruption_verified','notice_transition_verified','home_verified','home_scroll_verified','main_interlude_open_verified','main_interlude_scroll_verified','crown_open_verified') and digest({k:v for k,v in review.items() if k!='sha256'})==review['sha256'],'verified_selection_review_required')
        require(review['task_binding']=={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id')},'selection_commit_attempt_changed')
        require(store.stop_file.exists() and s['phase']=='stopped','selection_commit_requires_stopped_task')
        request=original_request(bridge,review_id)
        support_expired=request.get('review_kind')=='support_expired'
        support_closed=request.get('review_kind')=='support_expired_closed'
        title_support=request.get('review_kind')=='title_support'
        settlement_review=request.get('review_kind')=='settlement_page_changed'
        repeat_support=request.get('review_kind')=='repeat_support'
        from apple_entry_review01 import REVIEW_KINDS as APPLE_REVIEWS
        apple_review=request.get('review_kind') in APPLE_REVIEWS
        search_boundary=request.get('review_kind')=='support_search_boundary'
        refresh_opened=request.get('review_kind')=='support_refresh_opened'
        refresh_confirmed=request.get('review_kind')=='support_refresh_confirmed'
        interruption=request.get('review_kind','effect')=='login_interruption'
        notice=request.get('review_kind','effect')=='notice_transition'
        home=request.get('review_kind','effect')=='notice_home'
        scroll=request.get('review_kind','effect')=='home_scroll'
        from home_navigation01 import NAV_REVIEWS
        navigation=NAV_REVIEWS.get(request.get('review_kind'))
        require(review['status']==('support_search_verified' if search_boundary else 'title_support_verified' if title_support else 'entry_rejected_verified' if support_expired else navigation['status'] if navigation else ('home_scroll_verified' if scroll else ('home_verified' if home else ('notice_transition_verified' if notice else ('interruption_verified' if interruption else 'effect_verified'))))),'review_kind_outcome_changed')
        require(review['request']==request and store.stop_file.stat().st_mtime_ns==request['stop_mtime_ns'],'selection_commit_new_STOP_or_request')
        require(review['evidence_kind']==('synthetic_test_double' if s['mode']=='offline_fake_only' else 'supervised_current_pixels'),
            'selection_commit_evidence_domain_mismatch')
        intents=s.setdefault('entry_selection_commits',{});prior=intents.get(review_id)
        if prior and prior['status']=='committed':return deepcopy(prior)
        require(review_id not in s.get('entry_open_detail_material',{}),'open_detail_commit_acknowledgement_missing')
        entry=Path(s['entry_session_path']);raw=(entry/'state.json').read_bytes();data=json.loads(raw)
        require(prior is None,'legacy_incomplete_commit_requires_explicit_reconciliation')
        require(hashlib.sha256(raw).hexdigest()==review['entry_sha256'] and
            (support_search_boundary(bridge,s,data)==review['action'] if search_boundary else data['pending']==review['action']),
            'selection_commit_pending_changed')
        kind=review['action']['kind'];preparation=kind!='select_support' or is_repeat_select(review['action'])
        target=deepcopy(data);target['pending']=None;target['phase']='team_preparation' if kind in ('team_change_formation','team_open_master_equipment','team_swap_slots') else 'team'
        if kind=='team_open_master_equipment':target['preparation_scene']='team_master_equipment_details'
        if kind=='team_return_master_equipment':
            target['preparation_scene']='team_confirmation'
            target['observed_mystic_code']=deepcopy(review['report']['mystic_code'])
        if apple_review:
            from apple_entry_review01 import checkpoint as apple_checkpoint
            target=apple_checkpoint(data,review,request['review_kind'])
        elif settlement_review or repeat_support:
            target['phase']='support' if repeat_support else 'settlement'
            if repeat_support:target['repeat_support']=dict(action=deepcopy(review['action']),frame_id=review['frame']['frame_id'],scene='support_list',review_sha256=review['sha256'])
            target.setdefault('settlement_navigation_effects',{})[review_id]=dict(action=deepcopy(review['action']),
                review_sha256=review['sha256'],frame=deepcopy(review['frame']),report=deepcopy(review['report']),
                evidence_kind=review['evidence_kind'])
        elif refresh_opened or refresh_confirmed:
            target['phase']='support_refresh_confirmation' if refresh_opened else 'support'
            target['refresh_opened' if refresh_opened else 'refresh_confirmed']=dict(
                action=deepcopy(review['action']),review_sha256=review['sha256'],
                frame=deepcopy(review['frame']),report=deepcopy(review['report']),evidence_kind=review['evidence_kind'],
                scene='support_refresh_confirmation' if refresh_opened else 'support_list')
            if refresh_confirmed:
                target['last_support']=None
                for key in ('vision_panels','support_preview','selected_support','local_search_requires_poststate'):
                    target.pop(key,None)
        elif search_boundary:
            target['phase']='support'
            target['current_support_after_search']=dict(action=deepcopy(review['action']),review_sha256=review['sha256'],
                frame=deepcopy(review['frame']),report=deepcopy(review['report']),evidence_kind=review['evidence_kind'],
                scene='support_list',movement_verified=False,old_inputs_preserved=True)
        elif support_expired:
            target['phase']='support_expired'
            target['rejected_entry']=dict(action=deepcopy(review['action']),review_sha256=review['sha256'],
                frame=deepcopy(review['frame']),report=deepcopy(review['report']),evidence_kind=review['evidence_kind'],
                reason='support_selection_expired',entered_battle=False,budget_refunded=False)
        elif support_closed:
            target['phase']='title'
            target['support_expiry_closed']=dict(action=deepcopy(review['action']),review_sha256=review['sha256'],
                frame=deepcopy(review['frame']),report=deepcopy(review['report']),evidence_kind=review['evidence_kind'],
                scene='title_screen',old_last_support=deepcopy(data.get('last_support')),old_support_valid=False)
            target['last_support']=None
            for key in ('vision_panels','support_preview','selected_support','local_search_requires_poststate'):
                target.pop(key,None)
        elif title_support:
            target['phase']='support';target['last_support']=None;target['current_notice_kind']=None
            target['current_support_after_title']=dict(action=deepcopy(review['action']),review_sha256=review['sha256'],
                frame=deepcopy(review['frame']),report=deepcopy(review['report']),evidence_kind=review['evidence_kind'],
                scene='support_list',title_action_effect_verified=False,intermediate_navigation_observed=False,
                old_last_support=deepcopy(data.get('last_support')))
            target['vision_list_revision']=data.get('vision_list_revision',0)+1
            target['vision_list_generation']='entry:'+digest(dict(context=data['context'],review_sha256=review['sha256'],kind='title_support'))
            target['vision_list_event']='title_support'
            for key in ('vision_panels','support_preview','selected_support','local_search_requires_poststate'):
                target.pop(key,None)
        elif is_entry(review['action']):
            target['phase']='verify_start'
            target['completed_enter_effect']=dict(action=deepcopy(review['action']),review_sha256=review['sha256'],
                frame=deepcopy(review['frame']),report=deepcopy(review['report']),evidence_kind=review['evidence_kind'],
                source_task_id=store.directory.name,source_entry_name=entry.name,selection_frame=deepcopy(review['selection_frame']))
        if navigation:
            target['phase']='entry_interrupted'
            target['navigation_checkpoint']=dict(action=deepcopy(review['action']),review_sha256=review['sha256'],
                frame_id=review['frame']['frame_id'],scene=navigation['after'],team_confirm_verified=False,old_support_valid=False)
        if scroll:
            target['phase']='entry_interrupted'
            target['last_home_navigation']=dict(action=deepcopy(review['action']),review_sha256=review['sha256'],
                frame_id=review['frame']['frame_id'],scene='home',team_confirm_verified=False)
        if home:
            target['phase']='entry_interrupted';target['current_notice_kind']=None
            target['home_checkpoint']=dict(action=deepcopy(review['action']),review_sha256=review['sha256'],
                frame_id=review['frame']['frame_id'],scene='home',team_confirm_verified=False,old_support_valid=False)
        if notice:
            from notice_contract01 import next_kind
            before_kind=review['action']['target']['popup_kind'];after_kind=next_kind(before_kind,review['original_entry'])
            target['phase']='entry_interrupted';target['current_notice_kind']=after_kind
            target['last_notice_transition']=dict(action=deepcopy(review['action']),review_sha256=review['sha256'],
                from_kind=before_kind,to_kind=after_kind,team_confirm_verified=False)
        if interruption:
            target['phase']='entry_interrupted'
            from notice_contract01 import interruption_kind
            popup_kind=interruption_kind(review['action'])
            target['current_notice_kind']=popup_kind
            target['interrupted_pending']=deepcopy(review['action'])
            target['interruption']=dict(kind=popup_kind,review_sha256=review['sha256'],
                frame_id=review['frame']['frame_id'],formation_effect_verified=False,old_support_requires_revalidation=True,
                input_retry_allowed=False)
            if kind=='repeat_quest':target['interruption']['repeat_effect_verified']=False
            target.pop('observed_formation_slots',None)
        if kind=='team_swap_slots' and not interruption:
            from reentry_native import formation_slots
            target['observed_formation_slots']=deepcopy(formation_slots(review['report'],after=True))
        if kind=='team_confirm_formation' and not interruption:
            from reentry_native import formation_slots
            rows=formation_slots(review['report'],after=True);before=review['original_generations']
            require(all(s[k]==before[k] for k in before) and data['context']['identity_generation']==before['party_generation'],
                'confirmation_generation_changed_before_commit')
            applied=s.setdefault('team_formation_commits',{})
            require(review['action']['action_id'] not in applied,'confirmation_already_committed_requires_original_receipt')
            after={k:before[k]+1 for k in before};s.update(after)
            target['context']['identity_generation']=after['party_generation']
            target['observed_formation_slots']=deepcopy(rows)
            applied[review['action']['action_id']]=dict(action=deepcopy(review['action']),review_sha256=review['sha256'],
                frame_id=review['frame']['frame_id'],slots=deepcopy(rows),generations_before=before,generations_after=after,
                party_generation=after['party_generation'],card_generation=after['card_generation'])
            for key in ('native_v2_snapshot','card_snapshot','native_v2_observation','entity_bindings','collector_watermark'):
                s[key]=None
        if not apple_review and not settlement_review and not repeat_support and not title_support and not search_boundary and not refresh_opened and not refresh_confirmed:
            target.setdefault('completed_home_navigation_effects' if scroll or navigation else ('completed_entry_notice_effects' if notice or home else ('observed_entry_interruptions' if interruption else ('completed_team_preparation_effects' if preparation else 'completed_selection_effects'))), {})[review_id]=dict(action=review['action'],review_sha256=review['sha256'],frame_id=review['frame']['frame_id'])
        if kind=='select_support' and not is_repeat_select(review['action']) and not (interruption or notice or home or scroll or navigation):
            target['completed_selection_effects'][review_id]['selection_proof']=dict(
                frame=deepcopy(review['frame']),report=deepcopy(review['report']),
                evidence_kind=review['evidence_kind'])
        target['last_frame_ms']=review['frame']['capture_started']['now_ms'];target['last_ms']=review['checked']['now_ms']
        target['seen_frames']=(target['seen_frames']+[review['frame']['frame_id']])[-1000:]
        receipt=dict(status='committed',contract='parent_immutable_checkpoint_v2',review_sha256=review['sha256'],
            before_sha256=review['entry_sha256'],after_state=target,after_digest=digest(target))
        intents[review_id]=receipt
        s['entry_effect_reconciliation']=dict(review_id=review_id,receipt_sha256=digest(receipt),action_id=review['action']['action_id'],
            status='entry_interruption_recorded_continuation_required' if interruption else 'selection_effect_committed_continuation_required',input_granted=False)
        frame=review['frame']
        reconciled=dict(schema='automata-entry-effect-reconciliation01-1',
            **{k:deepcopy(request[k]) for k in ('request_id','action_id','pending_sha256','task_binding','original_pending')},
            outcome=request['review_kind']+'_verified' if apple_review else 'settlement_page_changed_verified' if settlement_review else 'repeat_support_verified' if repeat_support else 'support_refresh_opened_verified' if refresh_opened else 'support_refresh_confirmed_verified' if refresh_confirmed else 'support_search_observed' if search_boundary else 'title_support_observed' if title_support else 'support_expired_title_verified' if support_closed else 'quest_entry_support_expired_verified' if support_expired else 'quest_entered_start_verified' if is_entry(review['action']) else navigation['status'] if navigation else 'home_scroll_verified' if scroll else ('login_notice_home_verified' if home else ('login_notice_transition_verified' if notice else ('login_interruption_verified' if interruption else ('team_preparation_verified' if preparation else 'support_selected_team_verified')))),verified_checkpoint=dict(entry_state=deepcopy(receipt['after_state'])),
            evidence=dict(schema='automata-entry-effect-evidence01-1',source='owned_verified_'+request['review_kind'] if apple_review else 'owned_verified_settlement_page_changed' if settlement_review else 'owned_verified_repeat_support' if repeat_support else 'owned_verified_support_refresh_opened' if refresh_opened else 'owned_verified_support_refresh_confirmed' if refresh_confirmed else 'owned_current_support_after_search' if search_boundary else 'owned_current_support_after_title' if title_support else 'owned_verified_support_expiry_title' if support_closed else 'owned_verified_support_expiry_rejection' if support_expired else 'owned_verified_battle_start' if is_entry(review['action']) else navigation['source'] if navigation else 'owned_verified_home_scroll' if scroll else ('owned_verified_login_notice_home' if home else ('owned_verified_login_notice_transition' if notice else ('owned_verified_login_interruption' if interruption else ('owned_verified_team_preparation' if preparation else 'owned_verified_team')))),evidence_kind=review['evidence_kind'],
                owner=review['owner'],verifier=review['reader_pins'],review_sha256=review['sha256'],device_binding=frame['binding'],
                selection_frame=review['selection_frame'],frames=[dict(original_path=frame['original_path'],sha256=frame['sha256'],
                    frame_id=frame['frame_id'],capture_started=frame['capture_started'],consumer_readable=review['consumer_readable'],verified_at=review['checked'])]))
        s.setdefault('entry_effect_reconciliations',{})[review_id]=reconciled
        require(store.stop_file.stat().st_mtime_ns==request['stop_mtime_ns'],'new_STOP_before_selection_commit')
        current_detail=(kind=='team_open_master_equipment' and data.get('confirmed_current_team')
            and s['mode']=='supervised_trial' and request.get('review_kind','effect')=='effect')
        audit={}
        if current_detail:
            plan=s['handoff']['plan']
            require(_confirmed_outfit(review['report'],frame,plan),'current_equipped_frozen_outfit_unproven')
            before=_open_detail_write_clock(session,store,review,plan,review['checked'])
            # Fully persist this observation and its bound checkpoint before
            # publishing anything that an entry continuation can consume.
            staged=store.state(db)
            material=dict(review=review,receipt=receipt,effect=reconciled,summary=s['entry_effect_reconciliation'])
            staged.setdefault('entry_open_detail_material',{})[review_id]=material
            store.save(db,staged)
            written=_open_detail_write_clock(session,store,review,plan,before)
            store.event(db,'entry_open_detail_material_staged',review_id=review_id,frame_id=frame['frame_id'])
            started=_open_detail_write_clock(session,store,review,plan,written)
            db.commit()
            returned=_open_detail_write_clock(session,store,review,plan,started)

            # Certify only this call's observed FULL COMMIT return. A later
            # caller can inspect an orphaned record, but cannot certify it.
            db.execute('BEGIN IMMEDIATE')
            s=store.state(db)
            require(s==staged and original_request(bridge,review_id)==request and
                hashlib.sha256((entry/'state.json').read_bytes()).hexdigest()==review['entry_sha256'],
                'open_detail_publication_source_changed')
            material=s['entry_open_detail_material'][review_id]
            s.setdefault('entry_selection_commits',{})[review_id]=material['receipt']
            s.setdefault('entry_effect_reconciliations',{})[review_id]=material['effect']
            s['entry_effect_reconciliation']=material['summary']
            publishing=_open_detail_write_clock(session,store,review,plan,returned,publication=True)
            audit=dict(frame_id=frame['frame_id'],checkpoint_written_at=written,
                capture_to_checkpoint_write_ms=written['now_ms']-frame['capture_started']['now_ms'],
                checkpoint_commit_started=started,checkpoint_commit_returned=returned,
                capture_to_checkpoint_commit_ms=returned['now_ms']-frame['capture_started']['now_ms'])
        store.save(db,s)
        store.event(db,'entry_selection_effect_committed',review_id=review_id,action_id=review['action']['action_id'],**audit)
        if current_detail:_open_detail_write_clock(session,store,review,plan,publishing,publication=True)
        return deepcopy(receipt)
