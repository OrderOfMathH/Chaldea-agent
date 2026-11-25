"""Original repeat-to-Support boundary, with selection proven not dispatched."""
from collections import Counter
from copy import deepcopy
import hashlib,json
from pathlib import Path
from execution_native import require
from execution_timing import CLOCK,valid_clock


def eligible(state,entry):
    action=entry.get('pending') or {};repeat=entry.get('repeat_support') or {}
    return (action.get('kind')=='select_support' and action.get('dispatch_state')=='uncertain' and
        action.get('after_scene')=='battle_command' and action.get('next_phase')=='verify_start' and
        repeat.get('scene')=='support_list' and
        action.get('target',{}).get('repeat_action_id')==(repeat.get('action') or {}).get('action_id') and
        state.get('entry_progress',{}).get('reason')=='dispatch_uncertain_no_retry: input_uncertain_reconcile_required')


def audit(state,entry,events,store_events):
    """Keep all reservations; reconstruct only the already-observed Support boundary."""
    require(eligible(state,entry),'support_precommand_ticket_required')
    action=entry['pending'];trial=state['supervised_trial'];owner=state['owned_runtime']['owner']
    require(state['cursor']==0 and state['used_actions']==[] and not state.get('pending_operation') and
        entry['context']==action['context'] and entry['entry_count']==0,'support_precommand_progress_changed')
    log=Path(state['entry_session_path'])/'events.jsonl';raw=log.read_bytes()
    history=[json.loads(x) for x in raw.splitlines()]
    requested=[x['action'] for x in history if x['event']=='action_requested']
    require(requested and requested[-1]['action_id']==action['action_id'] and
        [x['kind'] for x in requested]==['settlement_next']*3+['repeat_quest','select_support'],
        'support_precommand_original_navigation_required')
    inputs=[x for x in events if x['event'].startswith('input_')]
    require(len(inputs)==4*len(requested),'support_precommand_input_sequence_changed')
    sequences=[]
    for i,item in enumerate(requested):
        group=inputs[4*i:4*i+4];last=i==len(requested)-1
        require([x['event'] for x in group]==['input_pre_guard_completed','input_intent','input_dispatch',
            'input_uncertain' if last else 'input_return'] and group[0]['frame_id']==item['frame_id'],
            'support_precommand_input_sequence_changed')
        require(all(valid_clock(x['clock']) and all(x['clock'][k]==owner[k] for k in CLOCK) for x in group) and
            all(a['clock']['now_ms']<=b['clock']['now_ms'] for a,b in zip(group,group[1:])),
            'support_precommand_clock_changed')
        reservation=trial['requests'].get(item['action_id']) or {}
        require(reservation.get('role')==item['kind'] and reservation.get('frame_id')==item['frame_id'] and
            reservation.get('point')==group[1].get('point')==group[2].get('point') and
            group[1].get('gesture') is None and group[2].get('gesture') is None,
            'support_precommand_reservation_changed')
        start=events.index(group[2]);end=events.index(group[3])
        commands=[x for x in events[start:end+1] if x['event']=='command_requested']
        if last:
            ttl=state['handoff']['plan']['execution_scope']['observation_policy']['max_frame_age_ms']
            require(group[-1].get('error')=='frame_expired_at_native_boundary' and
                group[-1]['clock']['now_ms']-action['captured_ms']>ttl and
                not any(x['event']=='command_requested' for x in events[start:]),
                'support_precommand_native_command_may_have_run')
        else:
            require(len(commands)==1,'support_precommand_prior_input_unclosed')
            cmd=commands[0];binding=trial['authorization']['device'];point=group[1]['point']
            expected=['-s',binding['serial'],'shell','input','-d',str(binding['logical_display_id']),
                'tap',str(point[0]),str(point[1])]
            require(cmd['argv'][1:]==expected and any(x['event']=='command_returned' and x['sequence']==cmd['sequence']
                for x in events[start:end+1]),'support_precommand_prior_input_unclosed')
            sequences.append(cmd['sequence'])
            returned=[x for x in history if x['event']=='dispatch_returned_effect_unverified' and x['action_id']==item['action_id']]
            effects=[x for x in history if x['event']=='effect_observed' and x['action_id']==item['action_id']]
            require(len(returned)==len(effects)==1 and returned[0]['receipt'].get('actual_device_dispatch') is True,
                'support_precommand_prior_effect_unverified')
    require(not any(x['event'].startswith('lifecycle_') for x in events),'support_precommand_lifecycle_changed')
    seq=[x['sequence'] for x in events if x['event']=='command_requested']
    replies=[x['sequence'] for x in events if x['event']=='command_returned']
    require(seq==list(range(1,len(seq)+1)) and sorted(replies)==seq,'support_precommand_command_journal_incomplete')
    rows=[x for x in store_events if x['event']=='trial_leaf_reserved']
    dispatch=[x for x in store_events if x['event']=='owned_entry_leaf_dispatching']
    ids=[x['action_id'] for x in requested]
    require([x['request_id'] for x in rows]==[x['action_id'] for x in dispatch]==ids and
        set(trial['requests'])==set(ids) and all(x['receipt']==trial['requests'][x['request_id']] for x in rows) and
        trial['used']==len(ids)==state['game_actions']==state['native_v2_dispatches']==entry['game_dispatch_count']==entry['semantic_dispatch_count'] and
        trial['leaves']==dict(Counter(x['kind'] for x in requested)) and
        all(sum(x.get('costs',{}).get(k,0) for x in rows)==v for k,v in trial['costs_used'].items()) and
        not any(x['event']=='t1_lifecycle_intent' for x in store_events),'support_precommand_accounting_changed')
    repeat=entry['repeat_support'];rid=repeat['action']['action_id'];fid=repeat['frame_id']
    require(any(x['event']=='effect_observed' and x.get('action_id')==rid and x.get('frame_id')==fid and
        x.get('scene')=='support_list' for x in history),'support_precommand_repeat_effect_missing')
    frames=[x['frame'] for x in store_events if x['event']=='entry_navigation_after_input_captured' and
        x['action']==repeat['action'] and x['frame'].get('frame_id')==fid]
    require(len(frames)==1 and any(x['event']=='owned_entry_observed' and x.get('frame_id')==fid and
        x['result'].get('reason')=='same_quest_support_observed' and x['result'].get('phase')=='support'
        for x in store_events),'support_precommand_repeat_checkpoint_missing')
    frame=frames[0]
    require(hashlib.sha256(Path(frame['original_path']).read_bytes()).hexdigest()==frame['sha256'],
        'support_precommand_original_frame_changed')
    restored=deepcopy(entry);restored.update(phase='support',pending=None,last_support=None)
    proof=dict(kind='repeat_support_selection_precommand',reservations=1,total_reservations=len(ids),
        prior_returned_input_sequences=sequences,native_commands=0,reason='frame_expired_at_native_boundary',
        frame_age_ms=inputs[-1]['clock']['now_ms']-action['captured_ms'],budget_refunded=False,
        game_counter_delta=len(ids),native_counter_delta=len(ids),entry_journal_sha256=hashlib.sha256(raw).hexdigest())
    checkpoint=dict(outcome='repeat_support_verified',verified_checkpoint=dict(entry_state=restored),
        evidence=dict(device_binding=deepcopy(frame['binding']),frames=[dict(frame_id=fid,
            frame_sha256=frame['sha256'],verified_at=deepcopy(frame['capture_completed']))],
            basis='original_repeat_effect_before_proven_unissued_selection',current_pixels=False))
    return proof,checkpoint
