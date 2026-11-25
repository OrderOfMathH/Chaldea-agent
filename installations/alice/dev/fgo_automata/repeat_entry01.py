"""The verified same-quest repeat selects support and enters in one input."""
from copy import deepcopy
from execution_native import require


def is_repeat_select(action):
    return bool(action and action.get('kind')=='select_support' and
        action.get('target',{}).get('repeat_action_id') and
        action.get('after_scene')=='battle_command' and action.get('next_phase')=='verify_start')


def is_entry(action):
    return bool(action and (action.get('kind')=='enter_quest' or is_repeat_select(action)))


def repeat_source(entry):
    proof=entry.get('repeat_support')
    if not proof:
        # The in-flight episode may already have the existing formal receipt.
        rows=[r for r in entry.get('settlement_navigation_effects',{}).values()
            if r.get('action',{}).get('kind')=='repeat_quest' and r.get('report',{}).get('scene')=='support_list']
        if rows:
            require(len(rows)==1,'repeat_support_receipt_ambiguous')
            row=rows[0];proof=dict(action=row['action'],frame_id=row['frame']['frame_id'],scene='support_list')
    if not proof:return None
    action=proof['action']
    require(entry.get('previous_settlement') and action.get('kind')=='repeat_quest' and
        action.get('dispatch_state')=='awaiting_effect' and proof.get('scene')=='support_list' and
        proof.get('frame_id'),'verified_repeat_support_required')
    return proof


def previous_party(bridge,entry):
    """Use the completed episode's admitted party, not a newly invented Team page."""
    repeat_source(entry)
    from task_service import TaskService
    service=TaskService(bridge.store.directory.parent.parent)
    source=entry['previous_settlement'];old_bridge=service._bridge(source['task_id'])
    with old_bridge.store.connect() as db:old=old_bridge.store.state(db)
    op=old_bridge.get_operation(source['operation_id'])
    receipt=(op.get('native_v2_commit') or {}).get('receipt',{})
    observed=old.get('native_v2_observation') or {}
    require(op['status']=='effect_confirmed' and receipt.get('phase')=='succeeded' and
        receipt.get('outcome')=='passed' and observed.get('operation_id')==op['operation_id'] and
        observed.get('frame_id')==source['frame_id'] and
        observed.get('attack_result',{}).get('settlement_observed') is True,
        'repeat_previous_committed_settlement_required')
    h=old.get('battle_entry_handoff') or {};members=old['handoff']['plan']['party']
    require(h.get('status')=='prepared' and h.get('entry_effect',{}).get('effect_verified') is True and
        h.get('source_frame_id') and h.get('source_frame_sha256') and len(members)==3 and
        h.get('party_slots')=={m['party_member_id']:m['initial_slot'] for m in members},
        'repeat_previous_verified_three_party_required')
    party=[dict(party_member_id=m['party_member_id'],slot=h['party_slots'][m['party_member_id']],
        svt_id=m['data_ref']['svt_id']) for m in members]
    current=entry['plan']['party']
    require(party==[dict(party_member_id=m['party_member_id'],slot=m['initial_slot'],
        svt_id=m['data_ref']['svt_id']) for m in current],'repeat_previous_party_changed')
    code=(h.get('master_equipment') or {}).get('value')
    require(code=={k:entry['plan']['mystic_code'][k] for k in ('id','level')},
        'repeat_previous_master_equipment_changed')
    return dict(previous_settlement=deepcopy(source),source_frame_id=h['source_frame_id'],
        source_frame_sha256=h['source_frame_sha256'],party=party,mystic_code=deepcopy(code),
        device=deepcopy(h['device']),basis='previous_completed_episode_verified_entry',
        current_team_pixels=False,current_master_equipment_pixels=False)


def current_party(facts,report,plan):
    require(report.get('battle_context')=={'wave':1,'turn':1},'repeat_current_initial_battle_required')
    rows=report.get('front_appearances') or []
    expected={m['slot']:m['svt_id'] for m in facts['party']}
    require(len(rows)==3 and {r['front_slot']:r.get('appearance_atlas_id') for r in rows}==expected,
        'repeat_current_three_fronts_changed_or_unknown')
    require(facts['party']==[dict(party_member_id=m['party_member_id'],slot=m['initial_slot'],
        svt_id=m['data_ref']['svt_id']) for m in plan['party']],'repeat_plan_party_changed')
    return {m['party_member_id']:m['slot'] for m in facts['party']}
