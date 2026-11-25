"""Continue a committed battle boundary in the original Store and executor.

Old operations/observations are provenance only. The new owner must observe
the same battle before the original native executor can request another leaf.
"""
from copy import deepcopy
import hashlib,json,uuid
from pathlib import Path
from execution_native import require
from execution_pages import digest,identity,current_cards
from execution_plan import PlanBridge
from execution_timing import CLOCK
from store import Store,encode

KIND='settled_battle'
PROGRESS=('session_id','plan_sha256','quest_attempt_id','cursor','used_actions','retry',
    'party_generation','card_generation','wave','turn','turn_id','turn_index','game_actions','native_v2_dispatches')


def _unissued_first_leaf(store,s,op,journal):
    """Prove an inspect/first card never crossed the native input boundary."""
    steps=op.get('native_steps') or [];trial=s.get('supervised_trial') or {}
    inspect=op['action']==dict(kind='inspect_cards',semantic={}) and op.get('native_route')==['inspect_cards']
    attack=op['action']['kind']=='attack' and op.get('native_route')==['card_1','card_2','card_3'] and not op.get('attack_continuation')
    require(s.get('pending_operation')==op['operation_id'] and op.get('executor')=='owned_adb_v2' and
        (inspect or attack) and op['status']=='uncertain' and len(steps)==1 and
        steps[0].get('role')==op['native_route'][0] and steps[0].get('status')=='uncertain' and
        steps[0].get('dispatched_ms') is None and steps[0].get('returned_ms') is None and
        not steps[0].get('receipt') and isinstance(steps[0].get('error'),str) and not op.get('native_v2_commit'),
        'battle_continuation_unissued_first_leaf_required')
    require(trial.get('used')==0 and not trial.get('leaves') and not trial.get('requests') and
        not any(trial.get('costs_used',{}).values()) and not s.get('t1_lifecycle_trial') and
        not any(e['event'] in ('trial_leaf_reserved','t1_lifecycle_intent','owned_entry_leaf_dispatching',
            'native_v2_dispatched','native_v2_returned') for e in journal),
        'battle_continuation_input_boundary_crossed')
    intents=[e for e in journal if e['event']=='native_v2_step_intent']
    failures=[e for e in journal if e['event']=='native_v2_uncertain']
    expected=deepcopy(steps[0]);expected.pop('error');expected['status']='intent'
    require(len(intents)==len(failures)==1 and intents[0]['operation_id']==failures[0]['operation_id']==op['operation_id'] and
        intents[0]['step']==expected and failures[0]['error']==steps[0]['error'],
        'battle_continuation_unissued_step_journal_changed')
    _readonly_captures(store,s,journal,unissued_step=steps[0] if attack else None)
    return deepcopy(op)


def _unissued_intent(store,s,op,journal,operations):
    """Retain committed earlier leaves; this intent has no native step at all."""
    close=(s.get('battle_continuation_checkpoint') or {}).get('remaining_master_close')
    attack=(s.get('battle_continuation_checkpoint') or {}).get('remaining_attack')
    from execution_attack_continue import ROUTE,card_bindings
    route=(not op.get('native_route') or close and op.get('master_close_continuation')==close and
        op.get('native_route')==['master_menu_close'] or attack and op.get('attack_continuation')==attack and
        op.get('native_route')==ROUTE[len(card_bindings(attack['original_operation'])):])
    require(op.get('executor')=='owned_adb_v2' and op['action']['kind'] in ('skill','attack') and op['status']=='intent' and
        not op.get('native_steps') and route and not op.get('native_v2_commit') and
        op.get('owned_binding')==s['owned_runtime']['owner'] and
        all(op['context'].get(k)==s.get(k) for k in op['context']),
        'battle_continuation_unissued_intent_required')
    entries=[(i,e) for i,e in enumerate(journal) if e.get('operation_id')==op['operation_id']]
    require(len(entries)==1 and entries[0][1]['event']=='native_v2_intent' and entries[0][1]['action']==op['action'],
        'battle_continuation_unissued_intent_journal_changed')
    index,intent=entries[0];stamp=intent['clock']
    require(stamp['now_ms']==op['native_timing']['created_ms'] and
        all(stamp[k]==op['native_timing']['clock'][k] for k in CLOCK),
        'battle_continuation_intent_clock_changed')
    require(not any(e['event'] in ('trial_leaf_reserved','t1_lifecycle_intent','owned_entry_leaf_dispatching',
        'native_v2_step_intent','native_v2_dispatched','native_v2_returned') for e in journal[index:]),
        'battle_continuation_input_boundary_crossed')
    trial=s.get('supervised_trial') or {};requests=trial.get('requests') or {}
    committed_steps={step['step_id']:step for old in operations if old['status']=='effect_confirmed'
        for step in old.get('native_steps',[]) if step['status']=='returned'}
    require(trial.get('used')==len(requests) and not any(trial.get('costs_used',{}).values()) and
        all(key in committed_steps and receipt['frame_id']==committed_steps[key]['frame_id'] and
            receipt['role']==committed_steps[key]['role'] for key,receipt in requests.items()),
        'battle_continuation_uncommitted_reservation')
    _readonly_captures(store,s,journal,after=None if close or attack or op['action']['kind']=='attack' and not requests else stamp)
    return deepcopy(op)


def _unissued_master_close(store,s,op,journal):
    """A reserved close rejected by the final callback before runner/Popen."""
    steps=op.get('native_steps') or [];trial=s.get('supervised_trial') or {}
    require(op.get('executor')=='owned_adb_v2' and op['status']=='uncertain' and
        op.get('native_route')==['master_menu_close'] and len(steps)==1 and not op.get('native_v2_commit') and
        op.get('owned_binding')==s['owned_runtime']['owner'] and all(op['context'].get(k)==s.get(k) for k in op['context']),
        'master_close_original_uncertain_step_required')
    step=steps[0];pre=op['pre_observation'];request=(trial.get('requests') or {}).get(step['step_id']) or {}
    require(step['role']=='master_menu_close' and step['status']=='uncertain' and
        type(step['dispatched_ms']) in (int,float) and step['returned_ms'] is None and not step.get('receipt') and
        step['error']=='input_uncertain_reconcile_required' and step['frame_id']==pre['frame_id'] and
        step['binding']==dict(mystic_code=dict(id=210,level=10),skill=None) and
        op.get('master_effect_observation')==pre and
        trial.get('used')==1 and set(trial.get('requests',{}))=={step['step_id']} and
        trial.get('leaves')==dict(master_menu_close=1) and not any(trial.get('costs_used',{}).values()) and
        all(request.get(k)==v for k,v in dict(role='master_menu_close',frame_id=step['frame_id'],point=step['point'],
            action_ref='basic-skill-07',status='reserved').items()),'master_close_original_reservation_changed')
    rows=[e for e in journal if e.get('operation_id')==op['operation_id']]
    expected=deepcopy(step);expected.pop('error');expected['status']='dispatched'
    initial=dict(expected,status='intent',dispatched_ms=None)
    require([e['event'] for e in rows]==['native_v2_intent','native_v2_step_intent','native_v2_dispatched','native_v2_uncertain'] and
        rows[0]['action']==op['action'] and rows[1]['step']==initial and rows[2]['step']==expected and
        rows[3]['error']==step['error'] and
        any(e['event']=='trial_leaf_reserved' and e['request_id']==step['step_id'] and e['receipt']==request for e in journal) and
        any(e['event']=='native_verified_projection' and e['frame']==pre for e in journal),
        'master_close_original_dispatch_journal_changed')
    _readonly_captures(store,s,journal,rejected_close=op)
    return deepcopy(op)


def _readonly_captures(store,s,journal,*,after=None,rejected_close=None,unissued_step=None):
    import re
    from device_session import binding_script
    owned=s['owned_runtime']
    requests=owned.get('requests') or {}
    returned={k:r for k,r in requests.items() if r.get('status')=='returned' and r.get('error') is None}
    failed={k:r for k,r in requests.items() if r.get('status')=='failed_readonly' and
        r.get('error')=='capture_probe_deadline_insufficient' and r.get('result') is None}
    require(len(returned)+len(failed)==len(requests) and len(failed)<=1 and
        all(r.get('kind')=='capture' for r in requests.values()),'battle_continuation_capture_only_required')
    reads=[e for e in journal if e['event']=='owned_intent'];receipts=[e for e in journal if e['event']=='owned_receipt']
    require(len(reads)==len(receipts)==len(requests) and
        {e['request_id'] for e in reads}=={e['request_id'] for e in receipts}==set(requests) and
        all(e['kind']=='capture' for e in reads) and all(e.get('error')==requests[e['request_id']].get('error') and
            e['result']==requests[e['request_id']]['result'] for e in receipts),
        'battle_continuation_capture_journal_incomplete')
    events=[json.loads(line) for line in (store.directory/'owner01/events.jsonl').read_bytes().splitlines()]
    allowed={'command_requested','command_returned','host_vm_binding_verified','connected','disconnected','native_capture_leaf_connected',
        'native_capture_leaf_closed','capture_lifecycle_ended','capture_requested','capture_started',
        'native_capture_leaf_requested','native_capture_leaf_returned','capture_published','capture_cost_profile'}
    rejected_sequence=None
    if unissued_step:
        inputs=[e for e in events if e['event'].startswith('input_')]
        if inputs:
            require([e['event'] for e in inputs]==['input_pre_guard_completed','input_intent'] and
                inputs[0]['frame_id']==unissued_step['frame_id'] and
                inputs[1]['point']==[int(x) for x in unissued_step['point']] and inputs[1].get('gesture') is None and
                all(all(e['clock'][k]==owned['owner'][k] for k in CLOCK) for e in inputs),
                'battle_continuation_input_boundary_crossed')
            allowed.update(e['event'] for e in inputs)
    if rejected_close:
        step=rejected_close['native_steps'][0];point=[int(x) for x in step['point']]
        inputs=[e for e in events if e['event'].startswith('input_')]
        errors=[e for e in events if e['event']=='command_error']
        calls=[e for e in events if e['event']=='command_requested']
        binding=rejected_close['pre_observation']['owned_frame']['binding']
        require([e['event'] for e in inputs]==['input_pre_guard_completed','input_intent','input_dispatch','input_uncertain'] and
            inputs[0]['frame_id']==step['frame_id'] and all(e['point']==point and e.get('gesture') is None for e in inputs[1:3]) and
            inputs[-1]['error']=='frame_expired_at_native_boundary' and len(errors)==1 and calls and
            errors[0].get('detail')=='frame_expired_at_native_boundary' and errors[0].get('host_wait_diagnostic')=={} and
            errors[0]['sequence']==calls[-1]['sequence'] and
            calls[-1]['argv'][1:]==['-s',binding['serial'],'shell','input','-d',str(binding['logical_display_id']),
                'tap',str(point[0]),str(point[1])] and
            step['dispatched_ms']<=inputs[2]['clock']['now_ms']<=calls[-1]['clock']['now_ms']<=
                errors[0]['clock']['now_ms']<=inputs[-1]['clock']['now_ms'] and
            all(all(e['clock'][k]==owned['owner'][k] for k in CLOCK) for e in inputs+errors),
            'master_close_runner_not_started_unproven')
        rejected_sequence=errors[0]['sequence']
        allowed.update(e['event'] for e in inputs);allowed.add('command_error')
    if failed:
        from execution_entry_reconcile import failed_capture_tail
        ident=next(iter(failed));a=next(e['clock'] for e in reads if e['request_id']==ident)
        b=next(e['clock'] for e in receipts if e['request_id']==ident)
        tail=[e for e in events if e['clock']['now_ms']>=a['now_ms']]
        require(reads[-1]['request_id']==ident and all(a[k]==b[k]==owned['owner'][k] for k in CLOCK) and
            all(all(e['clock'][k]==a[k] for k in CLOCK) for e in tail) and
            failed_capture_tail(tail)['capture_started'] is False and
            len([e for e in events if e['event']=='fault'])==1 and
            any(e['event']=='fault' and e.get('error')==failed[ident]['error'] and
                a['now_ms']<=e['clock']['now_ms']<=b['now_ms'] for e in tail),
            'battle_continuation_failed_read_tail_changed')
        allowed.add('fault')
    audited=events if after is None else [e for e in events if e['clock']['now_ms']>=after['now_ms']]
    require(events and events[-1]['event']=='disconnected' and
        all(e['event'] in allowed for e in audited) and
        all(e.get('session_id')==owned['owner']['device_session_id'] and
            (after is None or all(e['clock'][k]==after[k] for k in CLOCK)) for e in events) and
        sum(e['event']=='connected' for e in events)==sum(e['event']=='disconnected' for e in events)==1,
        'battle_continuation_readonly_owner_journal_required')
    calls=[e for e in events if e['event']=='command_requested'];returns=[e for e in events if e['event']=='command_returned']
    completed=[e['sequence'] for e in returns]+([rejected_sequence] if rejected_sequence is not None else [])
    require(sorted(e['sequence'] for e in calls)==sorted(completed)==list(range(1,len(calls)+1)) and calls,
        'battle_continuation_command_journal_incomplete')
    binding=next(e['binding'] for e in events if e['event']=='connected')
    serial=binding['serial'];instance=str(binding['instance']);package=binding['package']
    for e in calls:
        if after is not None and e['clock']['now_ms']<after['now_ms']:continue
        if e['sequence']==rejected_sequence:continue  # Exact callback rejection audited above; no runner call.
        tail=e['argv'][1:]
        valid=tail in (['info','-v','all'],['connect',serial],['adb','--vmindex',instance,'--cmd','exec-out cat /proc/sys/kernel/random/boot_id'])
        if tail[:2]==['-s',serial]:
            leaf=tail[2:]
            valid=valid or leaf in (['get-state'],['shell','am','get-current-user'],['shell','pm','list','packages','--user','0',package])
            if len(leaf)==4 and leaf[:3]==['exec-out','sh','-c']:
                nonce=re.search('__AUTOMATA_([0-9a-f]{32})_',leaf[3])
                valid=valid or bool(nonce and leaf[3]==binding_script(nonce[1]))
        require(valid,'battle_continuation_command_not_readonly')
    captures=[e['request'] for e in events if e['event']=='native_capture_leaf_requested']
    replies=[e['reply'] for e in events if e['event']=='native_capture_leaf_returned']
    frames=[e['frame'] for e in events if e['event']=='capture_published']
    require(len(captures)==len(replies)==len(frames)==len(returned) and
        all(a.get('op')=='capture' and all(a.get(k)==b.get(k) and a.get(k) is not None
            for k in ('request_id','raw_path','display')) for a,b in zip(captures,replies)) and
        {f['frame_id']:f['sha256'] for f in frames}=={r['result']['frame_id']:r['result']['sha256'] for r in returned.values()},
        'battle_continuation_native_capture_journal_incomplete')


def inherited_checkpoint(s,operations,journal,*,capture_store=None):
    """An unissued child retains the original, formally reviewed boundary."""
    checkpoint=s.get('battle_continuation_checkpoint') or {};receipt=s.get('battle_continuation_receipt') or {}
    if capture_store is not None:
        trial=s.get('supervised_trial') or {}
        require(trial.get('used')==0 and not trial.get('requests') and not trial.get('leaves') and
            not any(trial.get('costs_used',{}).values()),'battle_continuation_unissued_required')
        _readonly_captures(capture_store,s,journal)
    require(checkpoint.get('kind')==KIND and s.get('continuation_parent',{}).get('kind')==KIND and
        s['continuation_parent'].get('receipt_sha256')==digest(checkpoint) and
        receipt.get('progress')==checkpoint.get('progress')=={k:s.get(k) for k in PROGRESS} and
        (capture_store is not None or (not s.get('owned_runtime') and not s.get('supervised_trial'))) and
        not s.get('t1_lifecycle_trial') and
        not s.get('pending_operation') and not s.get('native_v2_observation') and not s.get('battle_continuation_verified') and
        sorted(operations,key=lambda o:o['operation_id'])==sorted(checkpoint.get('operations',[]),key=lambda o:o['operation_id']) and
        all(o['status']=='effect_confirmed' for o in operations) and
        any(e['event']=='battle_checkpoint_continued' and e['receipt']==receipt for e in journal) and
        not any(e['event'] in ('trial_leaf_reserved','t1_lifecycle_intent','native_v2_intent',
            'native_v2_step_intent','native_v2_dispatched','native_v2_returned','owned_entry_leaf_dispatching') or
            (capture_store is None and e['event']=='owned_runtime_attached') for e in journal),
        'battle_continuation_inherited_checkpoint_changed')
    return deepcopy(checkpoint)


def review(bridge):
    """Read the original stopped journal; a returned input is never completed."""
    with bridge.store.connect() as db:
        s=bridge.store.state(db);bridge._check_plan(s)
        require(bridge.store.stop_file.exists() and s['phase']=='stopped','battle_continuation_stopped_parent_required')
        from execution_plan import _turn
        turn=_turn(s);scope=s['handoff']['requested_scope']
        require(len(s['handoff']['plan']['party'])==3 and scope['first_turn']==scope['last_turn']==1 and
            s['turn_index']==0 and not turn['sl_actions'] and all(a['kind']=='skill' for a in turn['regular_actions']) and
            turn['result_requirements'].get('require_settlement') is True and not s.get('t1_recovery'),
            'battle_continuation_three_member_basic_scope_only')
        require(not s.get('owned_runtime',{}).get('pending'),
            'battle_continuation_pending_effect_required')
        operations=[json.loads(r[0]) for r in db.execute('SELECT body FROM operations ORDER BY id')]
        events=[json.loads(r[0]) for r in db.execute('SELECT body FROM events ORDER BY seq')]
    if s.get('attack_prefix_review'):
        from execution_attack_continue import checkpoint
        return checkpoint(bridge,s,operations)
    if s.get('target_skill_review'):
        from execution_target_continue import checkpoint
        return checkpoint(bridge,s,operations)
    if s.get('option_skill_review'):
        from execution_option_continue import checkpoint
        return checkpoint(bridge,s,operations)
    if s.get('master_close_skill_review'):
        from execution_master_close_continue import checkpoint
        return checkpoint(bridge,s,operations)
    if s.get('master_skill_review'):
        from execution_master_menu_continue import checkpoint
        return checkpoint(bridge,s,operations)
    prior=s.get('battle_continuation_checkpoint') or {}
    if (prior and s.get('owned_runtime') and
            not s.get('pending_operation') and not s.get('native_v2_observation')):
        checkpoint=inherited_checkpoint(s,operations,events,capture_store=bridge.store)
        checkpoint['stop_mtime_ns']=bridge.store.stop_file.stat().st_mtime_ns
        return checkpoint
    retirement=s.get('readonly_failure_retirement') or {}
    if retirement.get('inherited_battle_checkpoint') is True:
        checkpoint=inherited_checkpoint(s,operations,events)
        require(retirement['raw_commands_sha256']==hashlib.sha256((bridge.store.directory/'owner01/events.jsonl').read_bytes()).hexdigest() and
            retirement['classification']=='readonly_failure_retired_not_success',
            'battle_continuation_readonly_retirement_changed')
        checkpoint['stop_mtime_ns']=bridge.store.stop_file.stat().st_mtime_ns
        return checkpoint
    committed=[];retired=[];unissued=None
    for op in operations:
        if op['status']=='effect_confirmed':
            require(op['action']['kind'] in ('skill','inspect_cards','back_from_cards'),
                'battle_continuation_basic_operation_only')
            require(op.get('native_v2_commit',{}).get('receipt',{}).get('effect_confirmed') is True,
                'battle_continuation_native_commit_required')
            committed.append(op)
        elif op['operation_id']==s.get('pending_operation'):
            unissued=(_unissued_master_close(bridge.store,s,op,events) if op['status']=='uncertain' and
                prior.get('remaining_master_close') else _unissued_intent(bridge.store,s,op,events,operations)
                if op['status']=='intent' else _unissued_first_leaf(bridge.store,s,op,events))
            retired.append(op['operation_id'])
        else:
            # The existing fake executor emits this only while still intent,
            # before its dispatch boundary. No new retirement or refund occurs.
            cancelled=(op['status']=='cancelled' and op.get('reason')=='stop_or_model_deadline' and
                not op.get('native_steps') and not op.get('native_timing') and
                any(e.get('event')=='cancelled' and e.get('operation_id')==op['operation_id'] and
                    e.get('reason')==op['reason'] for e in events))
            require(cancelled,'battle_continuation_unsettled_operation:'+op['operation_id'])
            retired.append(op['operation_id'])
    require(not s.get('pending_operation') or unissued is not None,'battle_continuation_pending_effect_required')
    if unissued and prior.get('remaining_attack'):
        proof=prior['remaining_attack'];origin=unissued.get('attack_origin_observation') or {}
        verified=s.get('battle_continuation_verified') or {};trial=s.get('supervised_trial') or {}
        require(unissued.get('attack_continuation')==proof and unissued['status']=='intent' and
            not unissued.get('native_steps') and unissued['action']==proof['original_operation']['action'] and
            s.get('continuation_parent',{}).get('receipt_sha256')==digest(prior) and
            prior['progress']=={k:s.get(k) for k in PROGRESS} and
            sorted(committed,key=lambda o:o['operation_id'])==sorted(prior['operations'],key=lambda o:o['operation_id']) and
            trial.get('used')==0 and not trial.get('requests') and not trial.get('leaves') and
            not any(trial.get('costs_used',{}).values()) and not s.get('t1_lifecycle_trial'),
            'attack_unissued_checkpoint_changed')
        require(digest(dict(frame=origin,purpose='resume_attack'))==unissued['request_sha256'] and
            verified.get('frame_id')==origin.get('frame_id') and verified.get('owner')==origin['owned_frame']['owner'] and
            verified.get('event')==origin['owned_frame']['runtime_event'] and
            any(e['event']=='native_verified_projection' and e['frame']==origin for e in events) and
            any(e['event']=='battle_continuation_observed' and e['receipt']==verified for e in events),
            'attack_unissued_original_frame_changed')
        from execution_attack_continue import page
        page(origin,proof['original_operation'])
        checkpoint=deepcopy(prior);checkpoint.update(stop_mtime_ns=bridge.store.stop_file.stat().st_mtime_ns,
            retired_unissued=prior.get('retired_unissued',[])+retired,unissued_operation=unissued)
        return checkpoint
    if unissued and prior.get('remaining_master_close'):
        receipt=s.get('battle_continuation_receipt') or {};verified=s.get('battle_continuation_verified') or {}
        frame=s.get('native_v2_observation') or {};trial=s.get('supervised_trial') or {}
        proof=prior['remaining_master_close']
        reserved=1 if unissued.get('native_steps') else 0
        progress=deepcopy(prior['progress'])
        for k in ('game_actions','native_v2_dispatches'):progress[k]+=reserved
        require(unissued.get('master_close_continuation')==proof and unissued['native_route']==['master_menu_close'] and
            unissued['action']==proof['original_operation']['action'] and
            s.get('continuation_parent',{}).get('receipt_sha256')==digest(prior) and
            receipt.get('progress')==prior.get('progress') and progress=={k:s.get(k) for k in PROGRESS} and
            sorted(committed,key=lambda o:o['operation_id'])==sorted(prior['operations'],key=lambda o:o['operation_id']) and
            trial.get('used')==reserved and (reserved or not trial.get('requests') and not trial.get('leaves')) and
            not any(trial.get('costs_used',{}).values()) and not s.get('t1_lifecycle_trial'),
            'master_close_unissued_checkpoint_changed')
        require(not frame.get('operation_id') and digest(dict(frame=frame,purpose='resume_master_close'))==unissued['request_sha256'] and
            verified.get('frame_id')==frame.get('frame_id') and verified.get('owner')==frame['owned_frame']['owner'] and
            verified.get('event')==frame['owned_frame']['runtime_event'] and
            any(e['event']=='native_verified_projection' and e['frame']==frame for e in events) and
            any(e['event']=='battle_continuation_observed' and e['receipt']==verified for e in events) and
            any(e['event']=='battle_checkpoint_continued' and e['receipt']==receipt for e in events),
            'master_close_unissued_original_frame_changed')
        from execution_master_close_continue import current_page
        current_page(s,frame)
        checkpoint=deepcopy(prior);checkpoint.update(stop_mtime_ns=bridge.store.stop_file.stat().st_mtime_ns,
            progress=progress,retired_unissued=prior.get('retired_unissued',[])+retired,unissued_operation=unissued)
        return checkpoint
    old=s.get('native_v2_observation') or {};current=None;current_attack_page=None;by_id={op['operation_id']:op for op in committed}
    if (old and not old.get('operation_id') and unissued and unissued['status']=='intent' and
        (unissued['action']['kind']=='skill' or unissued['action']['kind']=='attack' and
            any(e['event']=='native_v2_effect_committed' for e in events))):
        require(digest(dict(frame=old,purpose='next'))==unissued['request_sha256'] and
            any(e['event']=='native_verified_projection' and e['frame']==old for e in events),
            'battle_continuation_original_intent_frame_changed')
        effects=[e for e in events if e['event']=='native_v2_effect_committed']
        receipts=[e['receipt'] for e in effects]
        require(receipts and receipts[-1]['operation_id'] in by_id,'battle_continuation_previous_effect_required')
        last=by_id[receipts[-1]['operation_id']];require(last['native_v2_commit']['receipt']==receipts[-1],
            'battle_continuation_last_effect_mismatch')
        frames=[e['frame'] for e in events if e['event']=='native_verified_projection' and
            e['frame'].get('frame_id')==receipts[-1]['frame_id']]
        require(len(frames)==1,'battle_continuation_original_effect_frame_missing')
        current=old;old=frames[0]
        if unissued['action']['kind']=='attack':
            require(last['action']['kind']=='inspect_cards' and
                unissued.get('attack_inspection_id')==last['operation_id'],
                'battle_continuation_original_inspection_required')
            view=dict(s,retry=deepcopy(effects[-1]['retry']),observation=deepcopy(current))
            action,match=bridge._choose_from_view(view,view,from_card_page=True)
            require(unissued.get('attack_origin_observation')==current and unissued['action']==action and
                current.get('selected_entities')==[] and effects[-1]['used_actions']==s['used_actions'] and
                bridge._retry(view,match).__dict__==s['retry'],
                'battle_continuation_unissued_attack_origin_changed')
            current_attack_page=current
    elif old and not old.get('operation_id'):
        prior=s.get('battle_continuation_checkpoint') or {};verified=s.get('battle_continuation_verified') or {}
        progress=deepcopy(prior.get('progress'))
        if unissued and unissued['action']['kind']=='attack':
            # The original intent initializes RetryCursor before any card is
            # dispatched. Preserve that initialization without counting an attack.
            view=dict(s,retry=progress['retry'],observation=old)
            action,match=bridge._choose_from_view(view,view,from_card_page=True)
            progress['retry']=deepcopy(bridge._retry(view,match).__dict__)
            require(unissued.get('attack_origin_observation')==old and unissued['action']==action and
                digest(dict(frame=old,purpose='next'))==unissued['request_sha256'] and
                old.get('selected_entities')==[] and (not unissued.get('native_steps') or
                    unissued['pre_observation'].get('selected_entities')==[]) and
                any(e['event']=='native_v2_intent' and e['operation_id']==unissued['operation_id'] and
                    e['action']==action for e in events) and
                any(e['event']=='battle_continuation_observed' and e['receipt']==verified for e in events),
                'battle_continuation_unissued_attack_origin_changed')
        require(verified.get('frame_id')==old['frame_id'] and verified.get('owner')==old['owned_frame']['owner'] and
            verified.get('event')==old['owned_frame']['runtime_event'] and
            progress=={k:s.get(k) for k in PROGRESS},'battle_continuation_current_boundary_uncommitted')
        current=old;old=prior['historical_observation']
    if old:
        last=by_id.get(old.get('operation_id'));commit=(last or {}).get('native_v2_commit') or {}
        require(last and commit.get('frame_sha')==digest(old) and
            commit['receipt']['frame_id']==old['frame_id'] and commit['receipt']['cursor']==s['cursor'],
            'battle_continuation_last_effect_mismatch')
        phase=commit['receipt']['phase']
        stop=(s.get('supervised_trial') or {}).get('authorization',{}).get('stop_at')
        if phase=='paused' and stop==dict(kind='after_effect',action_ref=last['action'].get('source_action_id')):
            phase='regular'  # New explicit owner; the parent's effect stop remains unchanged.
        require(phase in ('regular','retry','awaiting_observation'), 'battle_continuation_player_or_result_stop')
        require(last['action']['kind'] in ('skill','inspect_cards','back_from_cards'),
            'battle_continuation_not_settled_command_boundary')
        identity(old);party=old['party_slots'];scene=old['scene'];raw=old['owned_frame']
        event=raw['runtime_event'];stamp=raw['capture_started'];device=raw['binding']
        require(old['battle_context']==dict(wave=s['wave'],turn=s['turn']), 'battle_continuation_historical_context_changed')
    else:
        handoff=s.get('battle_entry_handoff') or {};rebound=s.get('battle_entry_rebound') or {}
        require(not committed and s['cursor']==0 and not s['used_actions'] and handoff.get('status')=='prepared' and
            handoff.get('entry_effect',{}).get('effect_verified') is True and
            handoff.get('after_context')=={k:s[k] for k in handoff.get('after_context',{})},
            'battle_continuation_initial_entry_commit_required')
        party=handoff['party_slots'];scene='battle_attack_marker'
        if rebound:
            require(rebound.get('handoff_sha256')==digest(handoff),'battle_continuation_entry_rebind_changed')
            event=rebound['event']
        else:
            # Original entry handoff already committed the observed party. A
            # stopped owner need not bind another event before it can release.
            from execution_plan import _turn
            turn=_turn(s)
            event=dict(event_id='entry-battle-'+digest(handoff),kind='t1',turn_id=s['turn_id'],scene=scene,
                action_refs=[a['action_id'] for a in turn['regular_actions']+turn['sl_actions']]+[g['group_id'] for g in turn['groups']],
                layout_id=handoff['layout_id'],entities={m:m for m in party},identity_generation=s['party_generation'],
                party_generation=s['party_generation'],card_generation=s['card_generation'],collector_generation=handoff['collector_generation'])
        stamp=handoff['captured'];device=handoff['device'];phase='awaiting_observation'
    require(scene in ('battle_attack_marker','battle_cards') and event.get('kind')=='t1',
        'battle_continuation_visible_boundary_required')
    if current:
        require(current['scene']==scene and current['party_slots']==party and
            current['battle_context']==dict(wave=s['wave'],turn=s['turn']),'battle_continuation_current_boundary_changed')
        raw=current['owned_frame'];stamp=raw['capture_started'];device=raw['binding'];event=raw['runtime_event']
    snapshot=s.get('native_v2_snapshot')
    if scene=='battle_cards':
        inspected=(snapshot or {}).get('frame') or {};op=by_id.get(inspected.get('operation_id'))
        require(op and op['action']['kind']=='inspect_cards' and
            op['native_v2_commit']['frame_sha']==digest(inspected) and
            snapshot['used_actions_sha256']==digest(s['used_actions']) and
            all(snapshot[k]==s[k] for k in ('quest_attempt_id','party_generation','card_generation')),
            'battle_continuation_original_inspection_required')
        page=current_attack_page or old
        current_cards(page,inspected)
        # Inspect may commit a visible five-card hand while the NPs are still
        # animating. The child must independently read an empty selection on
        # its current frame before it can prepare any card input.
        inspect_only=(page==inspected and page.get('selected_entities') is None and
            not unissued and not s.get('pending_operation') and
            op.get('native_route')==['inspect_cards'] and
            old.get('operation_id')==op['operation_id'])
        require(page.get('selected_entities')==[] or inspect_only,'battle_continuation_selected_cards')
    checkpoint=dict(kind=KIND,stop_mtime_ns=bridge.store.stop_file.stat().st_mtime_ns,
        progress={k:deepcopy(s.get(k)) for k in PROGRESS},resume_phase=phase,
        scene=scene,party_slots=deepcopy(party),event=deepcopy(event),device=deepcopy(device),clock=deepcopy(stamp),
        historical_observation=deepcopy(old),historical_snapshot=deepcopy(snapshot) if scene=='battle_cards' else None,
        operations=committed,retired_unissued=retired,input_granted=False)
    if unissued is not None:checkpoint['unissued_operation']=unissued
    return checkpoint


def assert_unissued_parent(service,parent_id,child_id):
    """Only the durable child of this exact reviewed pending ticket."""
    checkpoint=review(service._bridge(parent_id))
    require(any(checkpoint.get(k) is not None for k in ('unissued_operation','remaining_target','remaining_option','remaining_master','remaining_master_close','remaining_attack')),
        'battle_continuation_reviewed_pending_required')
    with service._bridge(child_id).store.connect() as db:child=service._bridge(child_id).store.state(db)
    require(child.get('battle_continuation_checkpoint')==checkpoint and child.get('continuation_parent')==
        dict(task_id=parent_id,kind=KIND,receipt_sha256=digest(checkpoint)),
        'battle_continuation_parent_changed')
    with service.registry.connect() as db:
        row=db.execute('SELECT body FROM entry_continuations WHERE parent=?',(parent_id,)).fetchone()
    intent=json.loads(row[0]) if row else {}
    require(intent.get('kind')==KIND and intent.get('target_task_id')==child_id and
        intent.get('status')=='continuation_created' and intent.get('checkpoint')==checkpoint,
        'battle_continuation_formal_child_required')


def start(service,parent_id,target_id,checkpoint):
    parent=service._bridge(parent_id)
    require(target_id!=parent_id and len(target_id)==32 and all(c in '0123456789abcdef' for c in target_id),
        'continuation_target_invalid')
    with parent.store.owner():
        require(review(parent)==checkpoint,'battle_continuation_parent_changed')
        with parent.store.connect() as db:state=parent.store.state(db)
        target=PlanBridge(service.path(target_id),clock=service.clock)
        provenance=dict(task_id=parent_id,kind=KIND,receipt_sha256=digest(checkpoint))
        with target.store.transaction() as db:
            old=db.execute('SELECT body FROM state WHERE id=1').fetchone()
            if old:
                prior=json.loads(old[0]);require(prior.get('continuation_parent')==provenance,'continuation_target_already_exists')
                return prior['battle_continuation_receipt']
            require(not target.store.stop_file.exists(),'continuation_target_STOP')
            child=deepcopy(state)
            for key in ('owned_runtime','supervised_trial','t1_lifecycle_trial','t1_recovery','native_v2_active','native_v2_registry',
                'completed_trial','completed_lifecycle_trial','completed_t1_recovery',
                'entry_selection_reviews','entry_selection_commits','entry_effect_reconciliations','entry_effect_reconciliation',
                'entry_readonly_poststates','local_execution_receipt','entry_trial_envelope06','entry_trial_transfer06',
                'inspect_effect_requests','inspect_effect_reviews','inspect_readonly_poststates',
                'skill_effect_requests','skill_effect_reviews','skill_readonly_poststates',
                'target_skill_requests','target_readonly_poststates','option_skill_requests','option_readonly_poststates',
                'master_skill_requests','master_readonly_poststates','master_close_skill_requests','master_close_readonly_poststates',
                'attack_prefix_requests','attack_prefix_readonly_poststates','attack_effect_requests','attack_effect_reviews','attack_readonly_poststates',
                'temporary_support_policy','support_policy06','run_support_binding01','player_entry_declaration','unissued_entry_review',
                'entry_session_path','entry_progress','entry_continuation_receipt','continuation_checkpoint',
                'swap_event_rebound','success_observation_rebound',
                'recovery_post_enter06','battle_continuation_verified','readonly_failure_retirement','target_skill_review','option_skill_review','master_skill_review','master_close_skill_review','attack_prefix_review'):
                child.pop(key,None)
            for key in ('observation','native_v2_observation','card_snapshot','native_v2_snapshot','collector_binding',
                'collector_watermark','frame_id','captured_at','pending_operation','entity_bindings'):
                child[key]=None
            receipt=dict(kind=KIND,task_id=target_id,parent_task_id=parent_id,progress=deepcopy(checkpoint['progress']),
                input_granted=False,requires_current_owner_revalidation=True,cost_events_copied=False)
            child.update(task_id=target_id,continuation_parent=provenance,battle_continuation_receipt=receipt,
                battle_continuation_checkpoint=deepcopy(checkpoint),phase=checkpoint['resume_phase'],
                reason='battle_continuation_requires_current_pixels',pause_requested=False,state_version=state['state_version']+1)
            for op in checkpoint['operations']:target.store.save_operation(db,op)
            target.store.save(db,child)
            target.store.event(db,'battle_checkpoint_continued',receipt=receipt,parent_STOP_preserved=True)
            return deepcopy(receipt)


def create(service,parent_id,request_id,authorization_ref):
    require(all(isinstance(v,str) and v.strip() for v in (request_id,authorization_ref)), 'explicit_battle_continuation_reference_required')
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(parent_id)
        checkpoint=review(service._bridge(parent_id))
        with service.registry.transaction() as db:
            parent=service._row(db,parent_id)
            db.execute('CREATE TABLE IF NOT EXISTS entry_continuations(id TEXT PRIMARY KEY,parent TEXT UNIQUE NOT NULL,body TEXT NOT NULL)')
            prior=db.execute('SELECT body FROM entry_continuations WHERE id=? OR parent=?',(request_id,parent_id)).fetchone()
            if prior:
                intent=json.loads(prior[0])
                require(intent.get('kind')==KIND and intent['parent_task_id']==parent_id and
                    intent['checkpoint']==checkpoint and intent['authorization_ref']==authorization_ref,'continuation_request_conflict')
                return dict(intent,retry_allowed=False)
            intent=dict(kind=KIND,request_id=request_id,parent_task_id=parent_id,target_task_id=uuid.uuid4().hex,
                authorization_ref=authorization_ref,checkpoint=checkpoint,status='uncertain',task_created=False,device_dispatch=False)
            db.execute('INSERT INTO entry_continuations VALUES(?,?,?)',(request_id,parent_id,encode(intent)))
        try:
            start(service,parent_id,intent['target_task_id'],checkpoint)
            return _finish(service,intent,parent)
        except Exception as exc:
            intent['last_error']=type(exc).__name__+':'+str(exc)
            with service.registry.transaction() as db:db.execute('UPDATE entry_continuations SET body=? WHERE id=?',(encode(intent),request_id))
            raise


def inspect(service,request_id):
    with Store(service.directory/'session-host').owner():
        with service.registry.connect() as db:
            row=db.execute('SELECT body FROM entry_continuations WHERE id=?',(request_id,)).fetchone()
            require(row is not None,'continuation_request_missing');intent=json.loads(row[0])
            require(intent.get('kind')==KIND,'battle_continuation_kind_required')
            parent=service._row(db,intent['parent_task_id'])
        service._require_released_entry_owner(intent['parent_task_id'])
        require(review(service._bridge(intent['parent_task_id']))==intent['checkpoint'],'battle_continuation_parent_changed')
        if not (service.path(intent['target_task_id'])/'bridge.sqlite3').exists():return dict(intent,retry_allowed=False)
        return _finish(service,intent,parent)


def _finish(service,intent,parent):
    target=intent['target_task_id'];bridge=service._bridge(target);checkpoint=intent['checkpoint']
    with bridge.store.connect() as db:
        child=bridge.store.state(db);bridge._check_plan(child)
        require(child['battle_continuation_checkpoint']==checkpoint and
            {k:child.get(k) for k in PROGRESS}==checkpoint['progress'],'battle_continuation_child_progress_changed')
        require(not bridge.store.stop_file.exists() and not child.get('owned_runtime') and not child.get('supervised_trial') and
            not child.get('native_v2_observation') and not child.get('pending_operation'),'battle_continuation_child_already_active')
        require(not any(json.loads(r[0]).get('event') in ('trial_leaf_reserved','t1_lifecycle_intent')
            for r in db.execute('SELECT body FROM events')),'continuation_must_not_copy_budget_events')
    raw=(service.path(parent['task_id'])/'frozen-plan.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest()==parent['binding']['file_sha256'],'continuation_frozen_plan_changed')
    (service.path(target)/'frozen-plan.json').write_bytes(raw)
    (service.path(target)/'task-marker.json').write_text(encode(dict(task_id=target,plan_sha256=parent['binding']['plan_sha256'])),encoding='utf8')
    metadata=dict(parent,task_id=target,request_id=intent['request_id'],run_generation=parent.get('run_generation',0)+1,
        previous_task_id=parent['task_id'],continuation_parent=child['continuation_parent'],continuation_kind=KIND,
        status='trial_waiting_owner',pause_requested=False,requires_reconciliation=False,checkpoint=None,model_invocation=None,
        session_reserved_ms=0,frozen_path=str(service.path(target)/'frozen-plan.json'),
        created_at=service.clock(),updated_at=service.clock())
    for key in ('startup','owner_launch_claimed','execution_budget','launch_diagnostic','error','host_error','entry_poststate_scopes'):metadata.pop(key,None)
    with service.registry.transaction() as db:
        old=db.execute('SELECT body FROM tasks WHERE id=?',(target,)).fetchone()
        if old:require(json.loads(old[0]).get('continuation_parent')==child['continuation_parent'],'continuation_target_registry_conflict')
        else:db.execute('INSERT INTO tasks VALUES(?,?,?)',(target,digest(child['continuation_parent']),encode(metadata)))
        intent=dict(intent,status='continuation_created',task_created=True,requires_current_owner_revalidation=True)
        db.execute('UPDATE entry_continuations SET body=? WHERE id=?',(encode(intent),intent['request_id']))
    return dict(intent,retry_allowed=False)


def attach(runtime,state):
    from execution_entry_reconcile import DEVICE_KEYS
    checkpoint=state['battle_continuation_checkpoint'];session=runtime.session
    require(all(session.binding[k]==checkpoint['device'][k] for k in DEVICE_KEYS),'battle_continuation_device_changed')
    now=session.clock();require(all(now[k]==checkpoint['clock'][k] for k in CLOCK),'battle_continuation_clock_changed')
    runtime.entry_session=None


def bind_context(runtime):
    s=runtime._check();checkpoint=s['battle_continuation_checkpoint']
    event=deepcopy(checkpoint['event']);event['collector_generation']=runtime.generation
    runtime.bind_event(event)  # Semantic correlation only, as in the original binder.
    return dict(status='awaiting_current_battle',visual_verified=False,device_dispatch=False)


def activate(runtime,frame):
    """Validate the current owner frame before permitting the original next step."""
    s=runtime._check();checkpoint=s.get('battle_continuation_checkpoint')
    if checkpoint is None or s.get('battle_continuation_verified'):return
    from execution_native_v2 import validate_observation
    validate_observation(runtime,s,frame)
    require({k:s.get(k) for k in PROGRESS}==checkpoint['progress'],'battle_continuation_progress_changed')
    fid=frame['frame_id']
    if checkpoint.get('remaining_option'):
        from execution_option_continue import current_page
        current_page(s,frame)
    elif checkpoint.get('remaining_master_close'):
        from execution_master_close_continue import current_page
        current_page(s,frame)
    elif checkpoint.get('remaining_master'):
        from execution_master_menu_continue import current_page
        current_page(s,frame)
    else:
        require(all(frame.get('field_evidence',{}).get(k)==fid for k in ('scene','battle_context','party_slots')),
            'battle_continuation_current_fields_required')
        require(frame['scene']==checkpoint['scene'] and frame['party_slots']==checkpoint['party_slots'] and
            frame['battle_context']==dict(wave=s['wave'],turn=s['turn']),'battle_continuation_current_battle_changed')
    if checkpoint.get('remaining_attack'):
        from execution_attack_continue import page
        page(frame,checkpoint['remaining_attack']['original_operation'])
    elif checkpoint['scene']=='battle_cards':
        require(frame.get('field_evidence',{}).get('cards')==fid,'battle_continuation_current_cards_required')
        current_cards(frame)
        old=checkpoint['historical_snapshot']['frame']
        require([(c['slot'],c['owner'],c['color']) for c in frame['cards']]==
            [(c['slot'],c['owner'],c['color']) for c in old['cards']], 'battle_continuation_current_hand_changed')
        require(frame.get('selected_entities')==[],'battle_continuation_selected_cards')
    with runtime.bridge.store.transaction() as db:
        state=runtime.bridge.store.state(db)
        require(not state['pending_operation'] and state['battle_continuation_checkpoint']==checkpoint,
            'battle_continuation_changed_during_observation')
        receipt=dict(frame_id=fid,owner=deepcopy(runtime.session.lease.owner),event=deepcopy(runtime.event),
            party_slots=deepcopy(frame.get('party_slots')),clock=runtime.session.clock(),current_pixels_verified=True)
        if checkpoint.get('remaining_option') or checkpoint.get('remaining_master') or checkpoint.get('remaining_master_close'):receipt['party_basis']=checkpoint['party_basis']
        state['battle_continuation_verified']=receipt
        state['native_v2_observation']=deepcopy(frame)
        state['native_v2_snapshot']=deepcopy(checkpoint['historical_snapshot'])
        runtime.bridge.store.save(db,state);runtime.bridge.store.event(db,'battle_continuation_observed',receipt=receipt)


def require_active(runtime,state):
    if state.get('battle_continuation_checkpoint'):
        receipt=state.get('battle_continuation_verified') or {}
        require(receipt.get('owner')==runtime.session.lease.owner and receipt.get('event')==runtime.event,
            'battle_continuation_current_observation_required')


def same_event(runtime,state,original):
    if original==runtime.event:return True
    checkpoint=state.get('battle_continuation_checkpoint')
    if not checkpoint:return False
    require_active(runtime,state)
    return (isinstance(original,dict) and
        {k:v for k,v in original.items() if k!='collector_generation'}==
        {k:v for k,v in checkpoint['event'].items() if k!='collector_generation'} and
        dict(checkpoint['event'],collector_generation=runtime.generation)==runtime.event)


def current_inspected_cards(runtime,state,frame,original):
    checkpoint=state.get('battle_continuation_checkpoint')
    if checkpoint and (checkpoint.get('historical_snapshot') or {}).get('frame')==original:
        require_active(runtime,state)
        current_cards(frame)
        require(frame['party_slots']==original['party_slots'] and
            all(frame['binding'].get(k)==original['binding'].get(k) for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','identity_generation','card_generation')) and
            [(c['slot'],c['owner'],c['color']) for c in frame['cards']]==
            [(c['slot'],c['owner'],c['color']) for c in original['cards']], 'battle_continuation_current_hand_changed')
        return
    current_cards(frame,original)
