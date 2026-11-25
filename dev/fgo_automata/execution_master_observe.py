"""Candidate: observe MC210 S1 CD on its menu, then close within the same op."""
from copy import deepcopy
from execution_native import require,BIND
from execution_pages import skill_effect


def applies(action):
    semantic=action.get('semantic') or {}
    return (action.get('kind')=='skill' and action.get('source_action_id')=='basic-skill-07' and
        semantic.get('actor_ref')=='master' and semantic.get('skill')==1)


def reopening(op):
    return (applies(op['action']) and len(op.get('native_steps') or [])>=(1 if op.get('master_continuation') else 2) and
        (op.get('native_route') or [])[len(op.get('native_steps') or []):][:1]==['master_menu'])


def prior_party_frame(op):
    if op.get('master_close_continuation'):return prior_party_frame(op['master_close_continuation']['original_operation'])
    if op.get('master_continuation'):return op['master_continuation']['original_operation']['pre_observation']
    return op['pre_observation']


def observe(op,frame):
    """Called on the source-validated current menu before the close input."""
    if op.get('master_close_continuation'):
        from execution_target_continue import master_close_page
        require(applies(op['action']) and op['native_route']==['master_menu_close'] and not op['native_steps'],
            'master_close_only_route_required')
        master_close_page(frame,op['master_close_continuation']['original_operation'])
        op['master_effect_observation']=deepcopy(frame)
        return
    require(applies(op['action']) and op['native_route'][-2:]==['master_menu','master_menu_close'],
        'master_effect_original_action_required')
    steps=op['native_steps'];roles=[s['role'] for s in steps]
    allowed=[['master_menu','skill','master_menu'],['master_menu','skill','skill_confirm','master_menu']]
    if op.get('master_continuation'):allowed=[r[1:] for r in allowed]
    require(roles in allowed and
        all(s['status']=='returned' for s in steps) and frame.get('scene')=='master_menu' and
        frame.get('mystic_code')==op['pre_observation'].get('mystic_code')==dict(id=210,level=10),
        'master_effect_returned_prefix_and_equipment_required')
    require(frame['clock']['captured_ms']>steps[-1]['returned_ms'],'master_effect_menu_after_reopen_required')
    skill_effect(op['action'],prior_party_frame(op),frame)
    op['master_effect_observation']=deepcopy(frame)


def commit(op,frame):
    """CD is the recorded menu fact; this current page proves only menu closure."""
    observed=op.get('master_effect_observation') or {};steps=op.get('native_steps') or []
    route_ok=(op['native_route']==['master_menu_close'] if op.get('master_close_continuation') else
        op['native_route'][-2:]==['master_menu','master_menu_close'])
    require(applies(op['action']) and route_ok and
        [s['role'] for s in steps]==op['native_route'] and all(s['status']=='returned' for s in steps),
        'master_effect_complete_original_route_required')
    close=steps[-1];fid=frame['frame_id']
    scope=('identity_generation' if key=='party_generation' else key for key in BIND)
    require(observed.get('frame_id')==close['frame_id'] and observed.get('operation_id')==op['operation_id'] and
        observed['owned_frame']['device_session_id']==frame['owned_frame']['device_session_id'] and
        all(observed['binding'][key]==frame['binding'][key] for key in scope) and
        observed.get('mystic_code')==frame.get('mystic_code')==op['pre_observation'].get('mystic_code') and
        close['binding']==dict(mystic_code=observed.get('mystic_code'),skill=None),
        'master_effect_recorded_menu_changed')
    require(frame.get('scene')=='battle_attack_marker' and frame['party_slots']==observed.get('party_slots') and
        all(frame.get('field_evidence',{}).get(k)==fid for k in ('scene','party_slots','battle_context')) and
        observed['clock']['captured_ms']<=close['dispatched_ms']<=close['returned_ms']<frame['clock']['captured_ms'],
        'master_effect_current_closed_page_required')
    skill_effect(op['action'],prior_party_frame(op),observed)
    return dict(menu_frame_id=observed['frame_id'],cooldown=observed['cooldowns'][op['action']['source_action_id']],
        closed_frame_id=fid,current_command_cooldown_observed=False,
        basis='original_skill_return_then_menu_positive_CD_then_returned_close_and_current_command')
