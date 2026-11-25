"""05 editing transactions over 02 enemy_targets; never execution state."""
from copy import deepcopy
import uuid
from enemy_targets import new_enemy_draft,add_enemy,edit_enemy,remove_enemy
from turn_plan import validate


def contexts(plan,index):
    t=plan['turns'][index];rows=[('本回合攻击目标',('attack','turn',None))]
    rows += [('本次攻击 · 组%d %s'%(i+1,g['gate_order']),('attack','attack',g['group_id'])) for i,g in enumerate(t['groups'])]
    for key in ('regular_actions','sl_actions'):
        for i,a in enumerate(t.get(key) or []):
            if a.get('kind')=='skill':rows.append(('%s技能 · %d %s S%d'%('SL ' if key=='sl_actions' else '',i+1,a['actor_ref'],a['skill']),('skill','skill',a['action_id'])))
    rows.append(('Break检查对象（启用要求）',('break_check','check',None)))
    for r in (plan.get('status_rules') or {}).get('rules',[]):
        if (r.get('checkpoint') or {}).get('turn_id')==t['turn_id'] and (r.get('target') or {}).get('side')=='enemy':
            rows.append(('状态对象 · '+str(r.get('rule_id')),('status_check','check',r.get('rule_id'))))
    return rows


def matching(plan,index,context):
    purpose,kind,ref=context;tid=plan['turns'][index]['turn_id'];key={'skill':'action_ref','attack':'group_ref','status_check':'rule_ref'}.get(purpose)
    return [s for s in (plan.get('enemy_targets') or {}).get('selections',[]) if s.get('turn_id')==tid and s.get('purpose')==purpose and
            (s.get('scope') or {}).get('kind')==kind and (key is None or (s.get('scope') or {}).get(key)==ref)]


def set_target(plan,index,context,enemy_id,interaction=None,effect_scope='single',replace_legacy=False,policy=None):
    p=deepcopy(plan);t=p['turns'][index]
    if not isinstance(p.get('enemy_targets'),dict):raise ValueError('旧文件未含敌方名单；请先明确启用当前草稿的敌方配置')
    purpose,kind,ref=context;found=matching(p,index,context)
    if len(found)>1:raise ValueError('同一作用范围存在多个目标；请先在JSON/共享检查中修复，不采用最后一个覆盖')
    enemies={e['enemy_id']:e for e in p['enemy_targets']['enemies']}
    all_effect=purpose=='skill' and effect_scope=='all'
    if not all_effect and enemy_id not in enemies:raise ValueError('需单选一个已配置的逻辑敌人')
    enemy=enemies.get(enemy_id,{})
    if purpose=='skill':
        action=next((a for key in ('regular_actions','sl_actions') for a in (t.get(key) or []) if a['action_id']==ref and a.get('kind')=='skill'),None)
        if action is None:raise ValueError('所选技能已删除或不在本回合')
        if action.get('target_ref') is not None and not replace_legacy:raise ValueError('原技能已有其他目标；需明确确认替换')
        action['target_ref']=None
    if purpose=='break_check':
        if t['result_requirements'].get('break_target') is not None and not replace_legacy:raise ValueError('原Break有旧引用；需明确确认替换')
        t['result_requirements'].update(require_break=True,break_target=None)
    if purpose=='status_check':
        r=next((r for r in (p.get('status_rules') or {}).get('rules',[]) if r.get('rule_id')==ref),None)
        if r is None:raise ValueError('状态规则已删除')
        r['target']=dict(side='enemy',role_ref=enemy_id,entity_ref=None)
    s=found[0] if found else dict(selection_id='target-'+uuid.uuid4().hex)
    s.update(turn_id=t['turn_id'],wave=t['wave'],appearance_id=enemy.get('appearance_id') if not all_effect else 'all-current',
        purpose=purpose,enemy_ref=None if all_effect else enemy_id,policy=policy or s.get('policy','explicit'),
        effect_scope='focus_only' if purpose=='attack' else effect_scope if purpose=='skill' else 'single',
        interaction='current_focus' if purpose=='attack' else 'observe_only' if purpose in ('break_check','status_check') else 'no_target' if all_effect else interaction,
        scope=dict(kind=kind,action_ref=ref if purpose=='skill' else None,group_ref=ref if purpose=='attack' and kind=='attack' else None,
                   rule_ref=ref if purpose=='status_check' else None),
        at=dict(kind='turn_start' if kind=='turn' else 'before_attack' if kind=='attack' else 'before_action' if kind=='skill' else 'check',action_ref=ref if purpose=='skill' else None))
    if not found:
        actions=[a['action_id'] for key in ('regular_actions','sl_actions') for a in (t.get(key) or [])]
        def rank(v):
            at=v.get('at') or {};k=at.get('kind')
            return -1 if k=='turn_start' else actions.index(at['action_ref']) if k=='before_action' and at.get('action_ref') in actions else len(actions) if k=='before_attack' else len(actions)+1
        values=p['enemy_targets']['selections'];dest=next((i for i,v in enumerate(values) if v.get('turn_id')==t['turn_id'] and rank(v)>rank(s)),len(values))
        values.insert(dest,s)
    validate(p);return p


def update_enemy(plan,enemy_id,name,wave,appearance,display_class='',data_ref=None):
    p=edit_enemy(plan,enemy_id,display_name=name,wave=wave,appearance_id=appearance,data_ref=data_ref)
    row=next(e for e in p['enemy_targets']['enemies'] if e['enemy_id']==enemy_id)
    # Allowed presentation metadata (additionalProperties in 02 schema).
    # Never consulted by the executor or treated as a confirmed game class.
    if display_class:row['display_class']=display_class
    else:row.pop('display_class',None)
    validate(p);return p


def add_retirement_draft(plan,index,retiree,entrant,phase=None):
    p=deepcopy(plan);members={m['party_member_id'] for m in p['party']}
    if retiree not in members or entrant not in members or retiree==entrant:raise ValueError('退场者和补位者需是两个不同的明确角色身份')
    if p.get('plan_id')=='alice-max-t1-test-1.0':raise ValueError('冻结有珠T1不追加退场/T3；请使用独立新草稿')
    from status_rules import upgrade_to_v2,EVENT_PHASES
    if 'status_rules' in p:
        if not isinstance(p['status_rules'],dict):raise ValueError('已有状态规则待确认，请先修复，不覆盖原数据')
        p=upgrade_to_v2(p)
    else:p['status_rules']=dict(schema_version='automata-status-rules-2',plan_binding=None,rules=[])
    t=p['turns'][index];rid='party-'+uuid.uuid4().hex
    p['status_rules']['rules'].append(dict(rule_id=rid,enabled=None,intent='玩家编辑：指定退场与实际补位（待核验）',
        checkpoint=dict(checkpoint_id=None,turn_id=t['turn_id'],wave=t['wave'],battle_turn=t.get('battle_turn',t['turn']),phase=EVENT_PHASES.get(phase),
            event=dict(kind=phase,actor_enemy_ref=None,victim_ref=None,enemy_action_ref=None,enemy_action_id=None,break_id=None)),
        target=dict(side='ally',role_ref=retiree,entity_ref=None),condition=dict(condition_id=rid+'-all',op='all',children=[
            dict(condition_id=rid+'-retire',op='member_retired',member_ref=retiree,cause=dict(mode=None,kind=None,enemy_ref=None,action_ref=None)),
            dict(condition_id=rid+'-enter',op='member_entered_front',member_ref=entrant,entry_kind='reserve_replacement',slot_policy='pending',slot=None)]),
        requirements=dict(baseline_checkpoint_id=None,max_age_ms=None,baseline_max_age_ms=None,min_frames=None,coverage=None,settled_required=None,decision_deadline_ms=None),
        branches={'pass':'continue','fail':'configured_sl','unknown':'pause'},
        recovery=dict(domain=None,checkpoint_ref=None,window_status='pending',window_evidence_ref=None,max_elapsed_ms=None,
            already_effective_action_refs=None,retained_state_refs=None,replay_action_refs=None,
            perturbation=dict(kind=None,action_refs=None,group_refs=None),budget=dict(mode='pending',limit=None,same_result_limit=None),repeat_changes_result='unknown')))
    validate(p);return p
