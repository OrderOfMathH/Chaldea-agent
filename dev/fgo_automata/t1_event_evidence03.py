"""Pure temporal candidates from pixel evidence and ORIGINAL receipt records.

Never sends input, changes cursors or grants trust. These functions check
consistency, not the authenticity of caller dictionaries; the original owner's
source verifier and independent acceptance remain mandatory.
"""
from copy import deepcopy
import hashlib,json

SCOPE=('session_id','plan_sha256','quest_attempt_id','wave','turn','identity_generation','card_generation')
CLOCK=('host_id','boot_id','domain_id','source','unit')
OWNER=('collector_id','capture_session_id','generation','device_session_id')

def candidate(**kw):return dict(accepted=False,device_dispatch=False,source_authenticity_verified=False,**kw)
def get(frame,key):
    value=frame.get('values',{}).get(key);e=frame.get('evidence',{}).get(key,{})
    if value is None or e.get('frame_id')!=frame.get('frame_id') or e.get('frame_sha256')!=frame.get('frame_sha256'):return None
    return value
def scope(frame):return {k:frame.get('context',{}).get(k) for k in SCOPE}
def known(value):
    if value is None:return False
    if isinstance(value,dict):return all(known(v) for v in value.values())
    if isinstance(value,list):return all(known(v) for v in value)
    return True
def timeline(frames,*,max_gap_ms,recovery_transition=None):
    if len(frames)<2:return ['continuous_window_missing']
    errors=[];first=frames[0];ids=[]
    if not all(known(v) for v in scope(first).values()):errors.append('context_incomplete')
    previous=None
    for f in frames:
        ids.append(f.get('frame_id'));clock=f.get('clock',{});t=clock.get('captured_ms')
        expected=scope(first)
        if recovery_transition is not None and f is frames[-1]:
            expected=dict(expected,**{k:expected[k]+1 for k in ('identity_generation','card_generation') if type(expected[k])is int})
        if scope(f)!=expected:errors.append('attempt_or_identity_card_context_changed')
        if f.get('domain')!=first.get('domain') or f.get('size')!=first.get('size'):errors.append('pixel_domain_changed')
        if any(clock.get(k) is None or clock.get(k)!=first.get('clock',{}).get(k) for k in CLOCK):errors.append('clock_domain_missing_or_changed')
        life=f.get('lifecycle',{})
        expected_life=first.get('lifecycle',{})
        if recovery_transition is not None:
            expected_life=recovery_transition.get('after' if f is frames[-1] else 'before') or {}
            if len(frames)!=2 or len(recovery_transition.get('request_ids',[]))!=2:errors.append('original_lifecycle_receipts_required')
        if any(life.get(k) is None or life.get(k)!=expected_life.get(k) for k in OWNER):errors.append('original_owner_lifecycle_missing_or_changed')
        if life.get('status')!='running' or life.get('ended_ms') is not None:errors.append('original_collector_not_running')
        if type(t) not in (int,float) or t<0:errors.append('capture_time_missing')
        elif previous is not None and not 0<t-previous<=max_gap_ms:errors.append('frame_gap_or_order_invalid')
        previous=t
    if len(set(ids))!=len(ids):errors.append('duplicate_frame')
    return sorted(set(errors))

def operation_link(before,after,operation,roles,*,max_gap_ms=30000):
    errors=timeline([before,after],max_gap_ms=max_gap_ms)
    steps=operation.get('native_steps',[])
    if [s.get('role') for s in steps]!=roles:errors.append('original_leaf_sequence_missing')
    if not operation.get('operation_id'):errors.append('original_operation_missing')
    a=before.get('clock',{}).get('captured_ms');b=after.get('clock',{}).get('captured_ms');last=a
    for i,s in enumerate(steps):
        receipt=s.get('receipt',{});t=s.get('dispatched_ms');u=s.get('returned_ms')
        if s.get('status')!='returned' or receipt.get('actual_device_dispatch') is not True:errors.append('returned_original_leaf_missing')
        if i==0 and s.get('frame_id')!=before.get('frame_id'):errors.append('input_frame_changed')
        if not all(type(x) in (int,float) for x in (last,t,u,b)) or not last<=t<=u<b:errors.append('original_leaf_clock_invalid')
        last=u
    op_scope=operation.get('context',{})
    for k,v in scope(before).items():
        key='party_generation' if k=='identity_generation' else k
        if op_scope.get(key,op_scope.get(k))!=v:errors.append('operation_context_mismatch:'+k)
    return sorted(set(errors))

def master_equipment(detail,returned,operation,*,returned_team=None):
    # Reuse the original operation's declared leaf; do not invent a new native
    # close-master command. 01 must supply its original returned navigation op.
    roles=operation.get('native_route',[])
    errors=operation_link(detail,returned,operation,roles)
    if len(roles)!=1:errors.append('original_single_return_navigation_leaf_required')
    identity=get(detail,'master.id');level=get(detail,'master.level');equipped=get(detail,'master.equipped')
    current_id=get(returned,'master.id')
    same_equipment=current_id==identity
    if returned_team is not None:
        same_equipment=(roles==['team_return_master_equipment'] and current_id in (None,identity) and
            returned_team.get('basis')=='same_owner_readonly_equipment_return' and
            returned_team.get('action_id')==operation.get('operation_id') and
            (returned_team.get('detail_frame'),returned_team.get('detail_sha256'))==(detail['frame_id'],detail['frame_sha256']) and
            (returned_team.get('current_frame'),returned_team.get('current_sha256'))==(returned['frame_id'],returned['frame_sha256']))
    if not all((type(identity)is int,type(level)is int and 1<=level<=10,equipped is True,same_equipment,
                get(returned,'scene')=='team_confirmation')):errors.append('detail_and_return_equipment_not_jointly_proven')
    proof=candidate(value=dict(id=identity,level=level,order_change_ready=None) if not errors else None,
        reasons=errors,evidence_frames=[detail.get('frame_id'),returned.get('frame_id')])
    if returned_team is not None:
        proof['return_evidence']=dict(deepcopy(returned_team),current_equipment_identity_visible=current_id is not None,
            current_equipment_pixels={key:get(returned,key) for key in ('master.id','master.level','master.equipped')})
    return proof

def semantic_fact(frame,name,basis):
    """Event view only: keep operation/entry facts outside optical values."""
    fact=frame.get('semantic_facts',{}).get(name) or {};evidence=fact.get('evidence') or []
    if (fact.get('basis')!=basis or not evidence or any(e.get('frame_id')!=frame.get('frame_id') or
            e.get('frame_sha256')!=frame.get('frame_sha256') for e in evidence)):return None
    if name=='mystic_code':
        source=fact.get('source') or {};context=source.get('entry_context') or {}
        value=fact.get('value') or {}
        if (source.get('basis')!=basis or source.get('current_pixels') is not False or
                source.get('value')!={k:value.get(k) for k in ('id','level')} or context.get('run_id')!=scope(frame)['session_id'] or
                context.get('quest_attempt_id')!=scope(frame)['quest_attempt_id']):return None
    return fact.get('value')


def selected_control(window,step,role):
    controls=semantic_fact(window,'controls','current_observed_controls') or []
    matches=[c for c in controls if c.get('role')==role and c.get('binding')==step.get('binding') and
        c.get('frame_id')==window.get('frame_id')==step.get('frame_id') and c.get('enabled') is True and c.get('evidence_id')]
    return matches[0] if len(matches)==1 else None


def master_identity(frame):
    visible=get(frame,'master.id');held=semantic_fact(frame,'mystic_code','current_original_entry')
    values=[v for v in (visible,(held or {}).get('id')) if v is not None]
    return values[0] if values and all(v==values[0] for v in values) else None


def skill_effect(before,window,after,operation,action):
    """Targetless skills do not require/create a target leaf or window."""
    target=action.get('target_ref');roles=operation.get('native_route',[])
    option=action.get('editor_special_option');master=action.get('actor_ref')=='master'
    prefix=['master_menu'] if master else []
    suffix=(['target'] if target else [])+(['special_option'] if option else [])
    allowed=[prefix+['skill']+suffix,prefix+['skill','skill_confirm']+suffix]
    master_observed=master and op_master_observation(operation)
    if master_observed:allowed=[r+['master_menu','master_menu_close'] for r in allowed]
    if operation.get('target_continuation'):
        from execution_target_continue import effect_source
        effect_source(operation,before);allowed.append(['target'])
    option_party=None
    if operation.get('option_continuation'):
        from execution_option_continue import effect_source
        option_party=effect_source(operation,before);allowed.append(['special_option'])
    if operation.get('master_continuation'):
        from execution_master_menu_continue import effect_source
        option_party=effect_source(operation,before);allowed=[r[1:] for r in allowed]
    if operation.get('master_close_continuation'):
        from execution_master_close_continue import effect_source
        option_party=effect_source(operation,before);allowed=[['master_menu_close']]
    errors=operation_link(before,after,operation,roles)
    if roles not in allowed:errors.append('skill_route_or_target_semantics_unknown')
    op_action=operation.get('action',{})
    if op_action.get('source_action_id')!=action.get('action_id'):errors.append('original_action_id_mismatch')
    if any(op_action.get('semantic',{}).get(k)!=action.get(k) for k in ('actor_ref','skill','target_ref')):
        errors.append('original_skill_semantics_mismatch')
    party=option_party if option_party is not None else get(before,'party_slots');post=get(after,'party_slots');aid=action['action_id']
    if not party or not known(party) or post!=party:errors.append('current_party_continuity_unknown')
    actor=action.get('actor_ref');position=(party or {}).get(actor)
    stem=f'skill.{position}.{action.get("skill")}'
    if master:
        stem='master.skill.1'
        if action.get('skill')!=1 or master_identity(before)!=210 or master_identity(after)!=210:
            errors.append('master_equipment_or_skill_unknown')
    observed=after
    if master_observed:
        observed=window or {}
        if (window is None or get(window,'scene')!='master_menu' or get(window,'party_slots')!=party or
                master_identity(window)!=210 or operation['native_steps'][-1]['frame_id']!=window.get('frame_id') or
                get(after,'scene')!='battle_attack_marker'):
            errors.append('master_menu_CD_and_current_close_unproven')
        if window is not None:
            if operation.get('master_close_continuation'):
                if window!=before:errors.append('master_close_current_CD_preframe_changed')
                errors+=timeline([before,after],max_gap_ms=30000)
            else:errors+=timeline([before,window,after],max_gap_ms=30000)
    cd=get(observed,stem+'.cooldown')
    if type(cd)is not int or cd<=0:errors.append('complete_post_CD_missing')
    target_proof=None
    if target:
        if window is None:errors.append('actual_single_target_window_missing')
        else:
            if operation.get('target_continuation'):
                if window!=before:errors.append('target_continuation_current_preframe_changed')
                errors+=timeline([before,after],max_gap_ms=30000)
            else:errors+=timeline([before,window,after],max_gap_ms=30000)
            step=(operation.get('native_steps') or [{}])[-1];control=selected_control(window,step,'target')
            actual=step.get('binding',{}).get('member')
            if (get(window,'target.window') is not True or get(window,'target.complete') is not True or not control or
                    actual!=target or get(window,'selected_member') not in (None,actual) or
                    get(after,'effect.target_member') not in (None,actual)):
                errors.append('target_bound_command_and_CD_unproven')
            if step.get('frame_id')!=window.get('frame_id'):
                errors.append('target_leaf_frame_mismatch')
            target_proof=dict(member=actual,frame_id=after['frame_id'],evidence_id='command-target-'+after['frame_sha256'])
    option_proof=None
    if option:
        if window is None or option!='不付与即死':errors.append('special_option_window_missing')
        elif (get(window,'scene')!='special_option_selection' or get(window,'special_option.actor_atlas_id')!=405900 or
              get(window,'special_option.skill')!=3 or get(window,'special_option.no_instant_death.label')!=option or
              get(window,'special_option.no_instant_death.enabled') is not True or
              get(after,'effect.selected_option') not in (None,option) or
              not selected_control(window,operation['native_steps'][-1],'special_option') or
              operation['native_steps'][-1].get('binding')!=dict(actor=actor,skill=3,option=option) or
              operation['native_steps'][-1]['frame_id']!=window['frame_id']):errors.append('special_option_effect_unknown')
        else:option_proof=dict(option=option,frame_id=after['frame_id'],evidence_id='command-option-'+after['frame_sha256'])
    fields={}
    if not errors:
        fields['previous_step_effect']=dict(step_id=operation['native_steps'][-1].get('step_id',''),frame_id=after['frame_id'],
            confirmed=True,evidence_id='pixel-cd-'+after['frame_sha256'])
        if not fields['previous_step_effect']['step_id']:errors.append('original_step_id_missing');fields={}
        elif target_proof:fields['target_effects']={aid:target_proof}
        if option_proof and not errors:fields['option_effects']={aid:option_proof}
    return candidate(fields=fields,reasons=sorted(set(errors)),operation_id=operation.get('operation_id'),
        selection_effect_basis='original_pixel_bound_control_return_and_positive_CD',buff_mechanism_verified=False,
        cooldown_observation_frame_id=observed.get('frame_id'))


def op_master_observation(operation):
    from execution_master_observe import applies
    return applies(operation['action']) and ((operation.get('native_route') or [])[-2:]==['master_menu','master_menu_close'] or
        operation.get('master_close_continuation') and operation.get('native_route')==['master_menu_close'])


def skill_page_ack(before,after,operation):
    """Returned input plus positive current dialog, not a skill success receipt."""
    steps=operation.get('native_steps') or [];route=operation.get('native_route') or []
    fields={};errors=[]
    if not steps or len(steps)>=len(route):return candidate(fields=fields,reasons=['intermediate_skill_leaf_required'])
    if route[len(steps)]=='skill_post_tap':
        from execution_native import observed_skill_route
        try:route=observed_skill_route(operation,get(after,'scene'))
        except ValueError as error:return candidate(fields=fields,reasons=[str(error)])
        operation=deepcopy(operation);operation['native_route']=route
        if len(steps)==len(route):
            action=dict(operation['action']['semantic'],action_id=operation['action']['source_action_id'])
            return skill_effect(before,None,after,operation,action)
    roles=[s['role'] for s in steps];errors=operation_link(before,after,operation,route[:len(steps)])
    next_role=route[len(steps)];a=operation['action']['semantic']
    if next_role=='skill' and a.get('actor_ref')=='master':
        ok=get(after,'scene')=='master_menu' and master_identity(after)==210 and get(after,'master.skill.1.enabled') is True
    elif next_role=='master_menu' and op_master_observation(operation):
        ok=get(after,'scene')=='battle_attack_marker' and master_identity(after)==210 and get(after,'master.menu.control') is True
    elif next_role=='master_menu_close' and op_master_observation(operation):
        cd=get(after,'master.skill.1.cooldown')
        party=get(before,'party_slots')
        if operation.get('master_continuation'):
            from execution_master_menu_continue import effect_source
            party=effect_source(operation,before)
        ok=(get(after,'scene')=='master_menu' and master_identity(after)==210 and type(cd)is int and cd>0 and
            get(after,'party_slots')==party and get(after,'master.menu.close.control') is True)
    elif next_role=='target':
        ok=get(after,'scene')=='target_selection' and get(after,'target.window') is True and get(after,'target.complete') is True
    elif next_role=='special_option':
        ok=(get(after,'scene')=='special_option_selection' and get(after,'special_option.actor_atlas_id')==405900 and
            get(after,'special_option.skill')==3 and get(after,'special_option.no_instant_death.label')==a.get('editor_special_option'))
    elif next_role=='skill_confirm':ok=get(after,'scene')=='skill_confirmation' and get(after,'skill.confirmation') is True
    else:ok=False
    if not ok:errors.append('current_skill_dialog_unproven')
    if not errors:fields['previous_step_effect']=dict(step_id=steps[-1]['step_id'],frame_id=after['frame_id'],confirmed=True,evidence_id='pixel-page-'+after['frame_sha256'])
    return candidate(fields=fields,reasons=errors)


def basic_attack_result(before,after,operation,*,history=(),settlement_sufficient=False):
    """Returned selections and terminal evidence; never per-card hit claims."""
    route=operation.get('native_route');steps=operation.get('native_steps') or []
    timing=operation.get('native_timing') or {};span=timing.get('deadline_ms',0)-timing.get('created_ms',0)
    errors=operation_link(before,after,operation,route or [],max_gap_ms=span)
    if get(after,'scene') not in ('battle_result','quest_reward'):errors.append('current_settlement_page_required')
    from execution_attack_continue import card_bindings,prefix
    inherited=prefix(operation)
    if route not in (['attack_open','card_1','card_2','card_3'],['card_1','card_2','card_3']) and not (inherited and route==['card_1','card_2','card_3'][len(inherited):]):errors.append('attack_route_unknown')
    if operation.get('status')!='returned':errors.append('attack_route_not_returned')
    if route==['card_1','card_2','card_3'] and (operation.get('attack_origin_scene')!='battle_cards' or not operation.get('attack_inspection_id')):
        errors.append('original_card_page_inspection_missing')
    cards=card_bindings(operation)
    if len(cards)!=3 or len({c.get('entity_id') for c in cards})!=3 or any(not c.get('entity_id') for c in cards):errors.append('three_selection_entities_missing')
    if after.get('operation_id')!=operation.get('operation_id'):errors.append('settlement_operation_changed')
    if get(after,'settlement.visible') is not True:errors.append('terminal_pixel_unknown:settlement.visible')
    finish=next((f for f in reversed(history) if f.get('operation_id')==operation.get('operation_id')
                 and get(f,'battle.finished') is True),None)
    if settlement_sufficient:
        if after.get('clock',{}).get('captured_ms',float('inf'))>timing.get('deadline_ms',0):
            errors.append('settlement_after_original_attack_deadline')
    elif finish is None:errors.append('battle_finish_frame_missing_for_original_attack')
    else:
        errors+=operation_link(before,finish,operation,route or [],max_gap_ms=span)
        errors+=timeline([before,finish,after],max_gap_ms=span)
    fields={}
    if not errors:
        a=operation['action']
        fields['attack_result']=dict(operation_id=operation['operation_id'],group_id=a['group_id'],slots=a['slots'],
            enemy_binding_id=operation.get('enemy_binding_id'),attack_finished=True,extra_finished=None,
            actual_critical=[None]*3,damage=[None]*3,battle_finished=True,settlement_observed=True,played_card_entities=None)
    return candidate(fields=fields,reasons=sorted(set(errors)),selection_receipts=len(cards),played_attacks=None,
        evidence_frames=[after['frame_id']] if settlement_sufficient else [finish['frame_id'],after['frame_id']] if finish else [],
        basis='settlement' if settlement_sufficient else 'finish_and_settlement',
        attack_finished_basis=('three_returned_selections_then_settlement_not_individual_hit_confirmation' if settlement_sufficient
            else 'observed_battle_finish_then_settlement_not_individual_hit_confirmation'))


def card_page_ack(before,after,operation,selection):
    """Positive ordinal markers must agree with the original returned leaves."""
    steps=operation.get('native_steps') or [];route=operation.get('native_route') or []
    errors=operation_link(before,after,operation,route[:len(steps)])
    if not steps or len(steps)>=len(route):errors.append('intermediate_card_leaf_required')
    if get(after,'scene')!='battle_cards':errors.append('current_card_page_required')
    from execution_attack_continue import card_bindings
    expected=[{k:s[k] for k in ('kind','owner','slot')} for s in card_bindings(operation)]
    if selection!=expected:errors.append('current_selection_order_unknown_or_changed')
    fields={}
    if not errors:fields['previous_step_effect']=dict(step_id=steps[-1]['step_id'],frame_id=after['frame_id'],confirmed=True,evidence_id='pixel-card-order-'+after['frame_sha256'])
    return candidate(fields=fields,reasons=errors)

def swap_effect(before,window,after,operation,action):
    # The observation precedes commit. Only the original effect transaction
    # invalidates identities/cards, once; never rewrite a capture's header.
    errors=operation_link(before,after,operation,['master_menu','swap_skill','swap_out','swap_in','swap_confirm'])
    errors+=timeline([before,window,after],max_gap_ms=30000)
    original=operation.get('action',{})
    if original.get('source_action_id')!=action.get('action_id') or not action.get('action_id'):
        errors.append('original_swap_action_id_missing_or_changed')
    if any(original.get('semantic',{}).get(k)!=action.get(k) for k in ('out_ref','in_ref')):
        errors.append('original_swap_semantics_mismatch')
    if get(before,'scene')!='battle_attack_marker' or get(window,'scene')!='swap_selection' or get(after,'scene')!='battle_attack_marker':
        errors.append('battle_swap_pages_required_not_initial_formation')
    # Six actual identities are required; no initial_slot or expected rear fill.
    a=get(before,'party_slots');w=get(window,'party_slots');b=get(after,'party_slots')
    if not a or not known(a) or w!=a or not b or not known(b):errors.append('complete_actual_six_member_evidence_missing')
    elif sorted(a.values())!=list(range(1,7)) or sorted(b.values())!=list(range(1,7)):errors.append('six_slots_not_bijective')
    else:
        expected=deepcopy(a);x,y=action.get('out_ref'),action.get('in_ref')
        if x not in a or y not in a or x==y:errors.append('actual_swap_members_unknown')
        else:
            expected[x],expected[y]=expected[y],expected[x]
            if expected!=b:errors.append('actual_swap_poststate_mismatch')
    if get(window,'swap.window') is not True or get(window,'swap.selected_members')!=[action['out_ref'],action['in_ref']]:
        errors.append('swap_window_selection_unknown')
    for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn'):
        if after.get('context',{}).get(k)!=scope(before).get(k):errors.append('swap_attempt_changed')
    for k in ('identity_generation','card_generation'):
        if type(scope(before).get(k))is not int or after.get('context',{}).get(k)!=scope(before)[k]:errors.append('swap_precommit_generation_changed')
    steps=operation.get('native_steps',[])
    if not steps or steps[-1].get('frame_id')!=window.get('frame_id'):errors.append('swap_confirm_source_not_selected_window')
    if len(steps)==5 and not steps[-2].get('returned_ms',float('inf'))<window.get('clock',{}).get('captured_ms',-1):
        errors.append('selected_window_precedes_actual_swap_in_return')
    return candidate(party_slots=b if not errors else None,observed_six_poststate=b,reasons=sorted(set(errors)))

def segment_card_windows(frames,operation,cards,*,max_gap_ms):
    """Positive cut-in/start AND end candidates, never a hit-count/elapsed timer.

    Repeated damage frames remain one card. Adjacent same-colour cards require
    an observed end and a new positive start. No ordinal is read from labels,
    planned damage, card-selection badges, NP or Extra. Calibration of those
    native start/end/actor/color predicates remains a separate requirement.
    """
    output=deepcopy(frames);errors=timeline(frames,max_gap_ms=max_gap_ms)
    active=None;ordinal=0;armed=True;starts=[]
    for f in output:
        f.get('values',{}).pop('attack.ordinal',None);f.get('evidence',{}).pop('attack.ordinal',None)
        if errors:continue
        kind=get(f,'attack.kind');start=get(f,'attack.card_start');end=get(f,'attack.card_end')
        if start is True and armed and kind=='normal':
            ordinal+=1;active=ordinal;armed=False;starts.append(f['frame_id'])
        if active in (1,2,3) and len(cards)==3 and kind=='normal':
            card=cards[active-1]
            if get(f,'attack.actor')==card.get('owner') and get(f,'attack.color')==card.get('color'):
                f['values']['attack.ordinal']=active
                f['evidence']['attack.ordinal']=dict(frame_id=f['frame_id'],frame_sha256=f['frame_sha256'],
                    method='positive_card_start_end_state_machine',start_frame=starts[-1],operation_id=operation.get('operation_id'))
        if end is True and active is not None:active=None;armed=True
        if kind in ('np','extra'):active=None;armed=False
    if ordinal!=3:errors.append('three_distinct_positive_card_windows_missing')
    if errors:
        for f in output:f.get('values',{}).pop('attack.ordinal',None);f.get('evidence',{}).pop('attack.ordinal',None)
    return candidate(frames=output,start_frames=starts,reasons=errors,segmentation_complete=not errors,
        used_manual_ordinals=False)


def attack_window(frames,operation,cards,*,max_gap_ms,damage_model_sha256):
    """Three ordinary physical entities, actual CRITICAL/text+damage agreement.

    Caller cards are the original binder output, not inferred IDs. Frame evidence
    must bind each hit's ordinal AND actor, explicit normal damage not no-CRITICAL.
    NP and Extra are never eligible ordinary-card critical observations.
    """
    errors=timeline(frames,max_gap_ms=max_gap_ms);crit=[None]*3;hits=[[] for _ in range(3)]
    if len(cards)!=3 or len({c.get('entity_id') for c in cards})!=3 or any(not c.get('entity_id') for c in cards):
        errors.append('three_original_distinct_card_entities_required')
    if not operation.get('operation_id'):errors.append('original_attack_operation_missing')
    steps=operation.get('native_steps',[])
    origin=operation.get('attack_origin_observation') or {};scene=operation.get('attack_origin_scene')
    roles=['card_1','card_2','card_3'] if scene=='battle_cards' else ['attack_open','card_1','card_2','card_3']
    if (scene not in ('battle_cards','battle_attack_marker') or origin.get('scene')!=scene or
            not origin.get('frame_id') or origin.get('selected_entities')!=[]):
        errors.append('original_attack_start_page_missing')
    if [s.get('role') for s in steps]!=roles or operation.get('native_route')!=roles:
        errors.append('returned_three_card_leaves_missing')
    binding=origin.get('binding') or {}
    if any(binding.get('identity_generation' if k=='party_generation' else k)!=v
            for k,v in operation.get('context',{}).items()):
        errors.append('original_attack_start_context_changed')
    clock=(operation.get('native_timing') or {}).get('clock') or {}
    pre=operation.get('pre_observation') or {};pc=pre.get('clock') or {};oc=origin.get('clock') or {}
    if (not frames or any(clock.get(k) is None or clock[k]!=frames[0].get('clock',{}).get(k) or
            pc.get(k)!=clock[k] or oc.get(k)!=clock[k] for k in CLOCK)):
        errors.append('original_attack_clock_domain_missing_or_changed')
    if (not steps or pre.get('scene')!=scene or pre.get('frame_id')!=steps[0].get('frame_id') or
            not all(type(t) in (int,float) for t in (oc.get('captured_ms'),pc.get('captured_ms'),steps[0].get('dispatched_ms'))) or
            not oc['captured_ms']<=pc['captured_ms']<=steps[0]['dispatched_ms']):
        errors.append('original_attack_start_frame_or_time_changed')
    if scene=='battle_cards':
        inspection=operation.get('attack_inspection') or {};receipt=(inspection.get('native_v2_commit') or {}).get('receipt') or {}
        if (inspection.get('operation_id')!=operation.get('attack_inspection_id') or not inspection.get('operation_id') or
                inspection.get('action',{}).get('kind')!='inspect_cards' or inspection.get('status')!='effect_confirmed' or
                receipt.get('effect_confirmed') is not True or not receipt.get('frame_id') or
                inspection.get('context')!=operation.get('context')):
            errors.append('original_committed_card_inspection_missing')
    last=None
    for s in steps:
        t,u=s.get('dispatched_ms'),s.get('returned_ms')
        if s.get('status')!='returned' or s.get('receipt',{}).get('actual_device_dispatch') is not True or not s.get('frame_id'):
            errors.append('returned_three_card_leaves_missing')
        if type(t) not in (int,float) or type(u) not in (int,float) or not t<=u or (last is not None and t<last):
            errors.append('original_attack_leaf_clock_invalid')
        last=u
    if frames and (type(last) not in (int,float) or not last<frames[0].get('clock',{}).get('captured_ms',-1)):
        errors.append('attack_hits_precede_original_selection_return')
    if frames:
        for k,v in scope(frames[0]).items():
            key='party_generation' if k=='identity_generation' else k
            if operation.get('context',{}).get(key,operation.get('context',{}).get(k))!=v:errors.append('attack_operation_context_mismatch:'+k)
    if operation.get('action',{}).get('slots')!=[c.get('slot') for c in cards]:errors.append('original_physical_card_slots_mismatch')
    leaves=[s for s in steps if s.get('role','').startswith('card_')]
    if len(leaves)!=3 or any(any(s.get('binding',{}).get(k)!=c.get(v) for k,v in
        (('entity_id','entity_id'),('slot','slot'),('owner','owner'),('color','color'))) for s,c in zip(leaves,cards)):
        errors.append('original_leaf_entity_binding_mismatch')
    semantics=operation.get('action',{}).get('semantic',[])
    if operation.get('action',{}).get('kind')!='attack' or len(semantics)!=3 or len(cards)!=3:
        errors.append('original_three_card_attack_required')
    elif any(s.get('card_kind')!='normal' or s.get('owner_ref')!=c.get('owner') or s.get('color')!=c.get('color') for s,c in zip(semantics,cards)):
        errors.append('bound_cards_disagree_with_original_attack')
    for f in frames:
        ordinal=get(f,'attack.ordinal');kind=get(f,'attack.kind')
        if kind!='normal' or ordinal not in (1,2,3):continue
        i=ordinal-1
        if len(cards)!=3 or get(f,'attack.actor')!=cards[i].get('owner'):continue
        if f.get('operation_id')!=operation.get('operation_id'):continue
        if not damage_model_sha256 or f.get('evidence',{}).get('attack.damage_class',{}).get('model_sha256')!=damage_model_sha256:continue
        text=get(f,'attack.critical_text');damage=get(f,'attack.damage_class')
        value=True if text is True and damage=='critical' else False if text is False and damage=='normal' else None
        hits[i].append(dict(frame_id=f['frame_id'],sha256=f['frame_sha256'],value=value,captured_ms=f['clock']['captured_ms']))
    if not errors:
        for i,group in enumerate(hits):
            values={h['value'] for h in group if h['value'] is not None}
            if len(values)==1:crit[i]=next(iter(values))
    kind_trace=[get(f,'attack.kind') for f in frames]
    normal_end=get(frames[-1],'attack.complete') if frames else None
    extra_end=get(frames[-1],'extra.complete') if frames else None
    # Explicit Extra start, explicit end and a positive stable final page; no
    # banner disappearance, lack of damage or one early HUD frame as completion.
    ordinary_trace=[get(f,'attack.ordinal') for f in frames if get(f,'attack.kind')=='normal']
    ordered=(bool(ordinary_trace) and set(ordinary_trace)=={1,2,3} and ordinary_trace==sorted(ordinary_trace))
    stable=(len(frames)>=2 and all(get(f,'scene')=='battle_attack_marker' for f in frames[-2:]))
    normal_finished=not errors and ordered and normal_end is True and stable
    extra_indices=[i for i,k in enumerate(kind_trace) if k=='extra']
    normal_indices=[i for i,k in enumerate(kind_trace) if k=='normal']
    completed=(not errors and ordered and bool(extra_indices) and bool(normal_indices) and
        min(extra_indices)>max(normal_indices) and extra_end is True and stable)
    return candidate(actual_critical=crit,hit_windows=hits,attack_finished=True if normal_finished else None,
        extra_finished=True if completed else None,reasons=errors+([] if normal_finished and completed else ['complete_attack_or_Extra_window_missing']),
        operation_id=operation.get('operation_id'),card_entities=[c.get('entity_id') for c in cards],
        unknown_is_failure=False)

def boss_change(before,after):
    errors=timeline([before,after],max_gap_ms=30000)
    for f in (before,after):
        if get(f,'enemy.count')!=1 or not get(f,'enemy.binding_id') or get(f,'enemy.hp') is None or get(f,'enemy.bar_index') is None:
            errors.append('unique_complete_Boss_evidence_missing')
    if get(before,'enemy.binding_id')!=get(after,'enemy.binding_id'):errors.append('Boss_identity_changed')
    broken=None
    if not errors and get(after,'enemy.break_popup') is True and type(get(before,'enemy.bar_index'))is int and get(after,'enemy.bar_index')==get(before,'enemy.bar_index')+1:
        broken=True
    return candidate(break_observed=broken,hp=get(after,'enemy.hp'),reasons=sorted(set(errors)),
        reliable_no_break=None,reason='missing_popup_or_equal_bar_is_not_no_Break')

def recovery_compare(before,after,*,max_gap_ms,lifecycle_transition=None):
    """Keep every original recovery field; no cursor/used_actions reconstruction."""
    required=('quest_identity','party','party_slots','hp','np','cooldowns','cards','effects','enemy','battle_context','observed_used_skills')
    values={};unknown=[];different=[]
    for frame in (before,after):
        party=get(frame,'party');slots=get(frame,'party_slots')
        if not isinstance(party,list) or len(party) not in (3,6) or len(set(party))!=len(party):
            unknown.append('complete_party_shape');continue
        if not isinstance(slots,dict) or set(slots)!=set(party) or len(set(slots.values()))!=len(party):unknown.append('complete_party_slot_binding')
        for key in ('hp','np'):
            value=get(frame,key)
            if not isinstance(value,dict) or set(value)!=set(party) or any(type(v)is not int or v<0 for v in value.values()):
                unknown.append('complete_'+key)
        if not get(frame,'cooldowns'):unknown.append('complete_cooldowns')
        if not isinstance(get(frame,'effects'),list):unknown.append('complete_effects')
    for key in required:
        a=get(before,key);b=get(after,key)
        if key=='enemy':
            keys=('count','identity_ref','slot','hp','bars')
            if not isinstance(a,dict) or not isinstance(b,dict) or not all(a.get(k) is not None and b.get(k) is not None for k in keys):unknown.append('enemy_identity_HP_bars')
            elif any(a[k]!=b[k] for k in keys):different.append(key)
            else:values[key]=deepcopy(b)
        elif not known(a) or not known(b):unknown.append(key)
        elif key=='cards':
            if not isinstance(a,list) or not isinstance(b,list) or len(a)!=5 or len(b)!=5 or not all(isinstance(x,str) for x in a+b):unknown.append(key)
            elif sorted(a)!=sorted(b):different.append(key)
            else:values[key]=deepcopy(b)
        elif a!=b:different.append(key)
        else:values[key]=deepcopy(b)
    for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn'):
        if scope(before).get(k) is None or scope(after).get(k)!=scope(before).get(k):unknown.append(k)
    for k in ('identity_generation','card_generation'):
        if type(scope(before).get(k)) is not int or scope(after).get(k)!=scope(before)[k]+1:unknown.append(k)
    if lifecycle_transition is None:
        unknown.append('original_close_launch_rebind_receipts_required')
    elif (type(lifecycle_transition.get('launch_requested_ms')) not in (int,float) or
            type(lifecycle_transition.get('deadline_ms')) not in (int,float) or
            not lifecycle_transition['launch_requested_ms']<after.get('clock',{}).get('captured_ms',-1)<=lifecycle_transition['deadline_ms']):
        unknown.append('original_recovery_lifecycle_time_invalid')
    unknown+=timeline([before,after],max_gap_ms=max_gap_ms,recovery_transition=lifecycle_transition)
    return candidate(comparable_fields=values,unknown=unknown,different=different,
        visual_fields_equal=True if not unknown and not different else None,
        used_actions=None,cursor=None,progress_source='original_Store_required',resume_allowed=False,
        original_consumer='execution_local.recovery_review / RecoveryStepRunner.confirm_recovered')
