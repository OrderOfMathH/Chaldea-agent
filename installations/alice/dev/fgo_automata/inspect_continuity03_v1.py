"""Original enter -> single inspect -> card-page continuity. Never pins/input."""
from copy import deepcopy
from pathlib import Path
import json
import battle_marker03_v1 as marker
from execution_pages import current_cards,digest

APP=Path(__file__).resolve().parent
VERSION='inspect-continuity03-1'
MARKER_PIN='9f1293a41035b17aae3757de36eb241dcadf194127bdf974d850f646854f3e10'
ASSETS_PIN='3eaadcaef192fb85dc1c284e3169abe0b29a284d42e713a885705dce564acb75'
CONTEXT=('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation')
CLOCK=('host_id','boot_id','domain_id','source','unit')
DEVICE=('instance','serial','instance_identity','android_boot_id','package','app_pids','logical_display_id','physical_display_id')

def require(ok,reason):
    if not ok:raise ValueError(reason)

def _journal(runtime,operation_id):
    # Existing Store, read-only SELECTs. No new Store/session/collector.
    with runtime.bridge.store.connect() as db:
        op=runtime.bridge.store.operation(db,operation_id=operation_id)
        rows=db.execute('SELECT seq,body FROM events ORDER BY seq DESC LIMIT 2001').fetchall()
    require(len(rows)<2001,'bounded_original_journal_window_exceeded')
    return op,[dict(seq=seq,body=json.loads(body)) for seq,body in reversed(rows)]

def _original_frame(runtime,frame):
    fid=frame['frame_id'];require(Path(fid).name==fid,'original_frame_id_invalid')
    path=runtime.session.directory/(fid+'.json')
    raw=path.read_bytes();require(json.loads(raw)==frame,'original_same_owner_sidecar_required')
    require(Path(frame['original_path']).resolve()==path.with_suffix('.png').resolve(),'original_frame_path_unbound')
    proof=marker.native_source_evidence(runtime.session,frame)
    return path,raw,proof

def inspect_card_continuity(runtime,frame,reader,*,inspect_operation_id,expected_code_sha256,stage='inspect_effect'):
    """Candidate evidence only. stage=back requires the original committed effect.

    No caller party/cards dict. Does not certify current five-card semantics;
    that separate producer is required before effect commit or a Back input.
    """
    require(stage in ('inspect_effect','back'),'exact_inspect_continuity_stage_required')
    with runtime.session.mutex:
        runtime.validate_frame(frame);state=deepcopy(runtime._check());event=deepcopy(runtime.event)
        require(runtime.mode=='production' and type(reader) is marker.BattleMarker03,'original_native_marker_required')
        require(marker.sha(__file__)==expected_code_sha256 and marker.sha(marker.__file__)==MARKER_PIN and
            reader.assets_sha256==ASSETS_PIN,'fixed_inspect_continuity_producer_required')
        marker.check_bases()
        require(state.get('cursor')==0 and not state.get('used_actions') and state['wave']==state['turn']==1,
            'initial_inspect_only_no_skill_swap_attack_or_later_turn')
        require(event is not None and event.get('kind')!='entry_navigation','original_battle_event_required')
        op,journal=_journal(runtime,inspect_operation_id)
        require(op is not None and op['action']['kind']=='inspect_cards' and op['operation_id']==inspect_operation_id,
            'original_inspect_operation_required')
        require(all(op['context'].get(k)==state[k] for k in CONTEXT),'inspect_context_generation_changed')
        require(op.get('owned_binding')==runtime.session.lease.owner and op.get('owned_scope')==runtime.scope,
            'inspect_owner_or_scope_changed')
        require(op['status'] in ('returned','effect_confirmed'),'inspect_return_required')
        steps=op.get('native_steps',[])
        require(op.get('native_route')==['inspect_cards'] and len(steps)==1,'exact_single_inspect_route_required')
        step=steps[0]
        require(step.get('role')=='inspect_cards' and step.get('binding')=={'purpose':'card_gate'} and step.get('status')=='returned'
            and step.get('receipt',{}).get('actual_device_dispatch') is True and step['receipt'].get('command_kind')=='tap',
            'inspect_real_returned_leaf_required')
        pre=op['pre_observation'];before=pre['owned_frame']
        require(pre['frame_id']==before['frame_id']==step['frame_id'],'inspect_preframe_unbound')
        p_before,raw_before,source_before=_original_frame(runtime,before)
        p_current,raw_current,source_current=_original_frame(runtime,frame)
        require(all(before['binding'].get(k)==frame['binding'].get(k) for k in DEVICE),'inspect_device_lifecycle_changed')
        require(before.get('device_session_id')==frame.get('device_session_id')==runtime.session.session_id,
            'inspect_same_device_session_required')
        require(all(before['capture_started'][k]==frame['capture_started'][k] for k in CLOCK),'inspect_clock_domain_changed')
        t0=before['capture_started']['now_ms'];t1=frame['capture_started']['now_ms']
        require(t0<=step['dispatched_ms']<=step['returned_ms']<t1,'inspect_frame_order_invalid')
        pre_report=reader.analyze(before['original_path'],frame_id=before['frame_id'])
        require(pre_report['frame_sha256']==before['sha256'] and pre_report['scene']=='battle_attack_marker',
            'original_preinspect_marker_unknown')
        original=marker.original_team_continuity(runtime,before,pre_report)
        require(pre.get('party_slots')==original['party_slots'] and pre.get('front')==original['front'],
            'inspect_preparty_not_original_six_continuity')
        controls=[c for c in pre_report['controls'] if c['role']=='inspect_cards' and c['enabled'] is True]
        require(len(controls)==1,'original_inspect_control_unknown')
        x,y,x2,y2=controls[0]['rect'];point=step['point']
        require(x<=point[0]<x2 and y<=point[1]<y2,'inspect_point_outside_current_control')
        owner_path=runtime.session.directory/'events.jsonl';owner_raw=owner_path.read_bytes()
        require(len(owner_raw)<=8*1024*1024,'owner_journal_oversized')
        owner=[json.loads(s) for s in owner_raw.decode('utf-8').splitlines() if s]
        interval=[e for e in owner if t0<=e.get('clock',{}).get('now_ms',-1)<t1]
        dispatch=[e for e in interval if e['event']=='input_dispatch'];returned=[e for e in interval if e['event']=='input_return']
        require(len(dispatch)==len(returned)==1 and not any(e['event']=='input_uncertain' for e in interval),
            'only_one_inspect_input_no_intervening_action')
        require(dispatch[0].get('actual_device_dispatch') is True and dispatch[0].get('gesture') is None and
            dispatch[0]['point']==[int(v) for v in point],'owner_inspect_command_mismatch')
        require(all(e['clock'].get(k)==frame['capture_started'][k] for e in dispatch+returned for k in CLOCK),
            'inspect_receipt_clock_changed')
        require(all(e.get('session_id')==runtime.session.session_id for e in dispatch+returned),'inspect_owner_log_session_changed')
        require(step['dispatched_ms']<=dispatch[0]['clock']['now_ms']<=returned[0]['clock']['now_ms']<=step['returned_ms'],
            'inspect_return_receipt_order_invalid')
        related=[r for r in journal if r['body'].get('operation_id',r['body'].get('receipt',{}).get('operation_id'))==inspect_operation_id]
        sent=[r for r in related if r['body']['event']=='native_v2_dispatched']
        got=[r for r in related if r['body']['event']=='native_v2_returned']
        require(len(sent)==len(got)==1 and sent[0]['seq']<got[0]['seq'] and got[0]['body']['step']==step,
            'original_append_only_inspect_receipts_required')
        require(sent[0]['body']['step'].get('step_id')==step['step_id'] and
            sent[0]['body']['step'].get('dispatched_ms')==step['dispatched_ms'],'inspect_dispatch_record_changed')
        report=reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
        require(report['frame_sha256']==frame['sha256'] and report['scene']=='battle_cards','current_card_page_unknown')
        commit_evidence=None
        if stage=='back':
            commit=op.get('native_v2_commit');snapshot=state.get('native_v2_snapshot')
            require(op['status']=='effect_confirmed' and commit and snapshot,'inspect_effect_not_committed')
            observed=snapshot['frame'];receipt=commit['receipt']
            require(commit['frame_sha']==digest(observed) and receipt.get('effect_confirmed') is True and
                receipt.get('semantic_effect_verified') is True and receipt['frame_id']==observed['frame_id'],
                'inspect_snapshot_not_committed_evidence')
            require(snapshot['used_actions_sha256']==digest([]) and all(snapshot[k]==state[k] for k in
                ('party_generation','card_generation','quest_attempt_id')),'inspect_snapshot_generation_changed')
            require(observed['party_slots']==original['party_slots'] and observed['front']==original['front'],
                'inspect_committed_party_conflict')
            current_cards(observed)  # Structural requirement only; do not reuse as current pixels.
            require(not observed.get('selected_entities'),'inspect_hand_already_selected')
            effect_owned=observed['owned_frame'];_original_frame(runtime,effect_owned)
            require(observed['frame_id']==effect_owned['frame_id'] and
                effect_owned.get('device_session_id')==runtime.session.session_id and
                all(effect_owned['binding'].get(k)==frame['binding'].get(k) for k in DEVICE),
                'inspect_effect_original_device_changed')
            require(all(effect_owned['capture_started'][k]==frame['capture_started'][k] for k in CLOCK) and
                step['returned_ms']<effect_owned['capture_started']['now_ms']<=t1,'inspect_effect_frame_order_invalid')
            require(all(observed.get('binding',{}).get(k)==op['context'][k] for k in CONTEXT),
                'inspect_effect_context_changed')
            committed=[r for r in related if r['body']['event']=='native_v2_effect_committed']
            require(len(committed)==1 and got[0]['seq']<committed[0]['seq'] and committed[0]['body']['receipt']==receipt,
                'original_inspect_commit_journal_required')
            commit_evidence=dict(receipt=receipt,event_seq=committed[0]['seq'],snapshot_sha256=digest(snapshot),
                source_frame_id=observed['frame_id'],card_fields_reused_as_current=False)
        runtime.validate_frame(frame)
        latest_op,latest_journal=_journal(runtime,inspect_operation_id)
        require(state==runtime._check() and event==runtime.event and latest_op==op and latest_journal==journal,
            'inspect_state_or_journal_changed')
        require(p_before.read_bytes()==raw_before and p_current.read_bytes()==raw_current and owner_path.read_bytes()==owner_raw,
            'inspect_original_files_changed')
        return dict(version=VERSION,status='candidate',stage=stage,frame_id=frame['frame_id'],frame_sha256=frame['sha256'],
            party_slots=original['party_slots'],front=original['front'],initial_party_proof=original,
            party_basis='original_six_team_and_current_preinspect_fronts_plus_only_inspect_no_combat_or_swap',
            current_front_pixels_claimed=False,current_cards=None,card_owner_selectability='separate_current_producer_required',
            source_proofs=dict(preinspect=source_before,current=source_current),preinspect_marker=pre_report,current_marker=report,
            inspect_operation_id=inspect_operation_id,inspect_step=step,inspect_effect=commit_evidence,
            journal_links=dict(dispatched_seq=sent[0]['seq'],returned_seq=got[0]['seq'],journal_sha256=digest(journal),
                owner_journal_sha256=digest(owner)),context={k:state[k] for k in CONTEXT},
            candidate_controls=[c for c in report['controls'] if c['role']=='back_from_cards'] if stage=='back' else [],
            pinned=False,accepted=False,production_accepted=False,device_dispatch=False,
            missing_for_execution=['independently_accepted_current_five_card_fields','01_bounded_producer_integration'])
