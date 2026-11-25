"""Opt-in status v3 leaves. Pure offline evidence logic, never a game adapter.

Retirement/entry retain v2 semantics. An NP recipient is an entity receiving
that event, irrespective of aim, damage, immunity, survival or HP delta.
"""
import json
import math

OPS={'enemy_defeated','enemy_np_victim_included','enemy_np_victim_excluded',
     'appearance_present','appearance_absent','member_not_retired'}
NP_OPS={'enemy_np_victim_included','enemy_np_victim_excluded'}
APPEARANCE_OPS={'appearance_present','appearance_absent'}


def appearance_key(state):
    if not isinstance(state,dict) or state.get('kind')!='visual_appearance':return None
    values=tuple(state.get(k) for k in ('appearance_id','asset_sha256','asset_revision'))
    sha=state.get('asset_sha256')
    if not all(isinstance(x,str) and x for x in values) or len(sha)!=64 or any(x not in '0123456789abcdef' for x in sha):return None
    return values


def configuration_issues(plan,rule,c):
    rows=[];op=c.get('op');cp=rule.get('checkpoint') or {};ev=cp.get('event') or {}
    enemies={e['enemy_id']:e for e in (plan.get('enemy_targets') or {}).get('enemies',[])}
    members={m['party_member_id'] for m in plan['party']}
    def issue(key,msg):rows.append((key,msg))
    if op in APPEARANCE_OPS:
        if appearance_key(c.get('state')) is None:issue('state','图标外观需明确appearance_id、资源SHA及版本，不需唯一Buff定义')
        if ev.get('kind')=='after_enemy_action':
            for key in ('enemy_action_ref','actor_enemy_ref'):
                if not ev.get(key):issue('^checkpoint.event.'+key,'敌方技能后外观检查须指定敌人及技能动作引用')
    elif op=='member_not_retired':
        if c.get('member_ref') not in members:issue('member_ref','禁止退场者须绑定计划角色身份')
    else:
        enemy=c.get('enemy_ref');target=rule.get('target') or {}
        if enemy not in enemies:issue('enemy_ref','必须绑定enemy_targets逻辑敌人')
        elif enemies[enemy].get('wave')!=cp.get('wave'):issue('enemy_ref','敌人出现Wave与检查点不同')
        if target.get('side')!='enemy' or target.get('role_ref')!=enemy:issue('enemy_ref','规则对象须与本叶节点敌人一致')
        if op=='enemy_defeated':
            if ev.get('kind') not in ('after_player_attack','after_enemy_action','next_player_turn'):
                issue('op','最终击破需结算检查点，Break触发不能替代')
        if op in NP_OPS:
            if ev.get('kind')!='after_enemy_action':issue('op','宝具受击集合只能在该敌方行动结算后检查')
            if ev.get('actor_enemy_ref')!=enemy:issue('enemy_ref','受击规则须绑定同一宝具行动者')
            for key in ('enemy_action_ref','np_ref'):
                if not ev.get(key):issue('^checkpoint.event.'+key,'需明确指定宝具动作，不是同回合任意宝具')
            refs=c.get('member_refs')
            if not isinstance(refs,list) or not refs:issue('member_refs','空列表明确无成员但不是有效受击限制；null为待确认')
            elif any(x not in members for x in refs) or len(set(refs))!=len(refs):issue('member_refs','受击集合角色必须唯一并存在于编队')
    return rows


def _one(rows):
    """Duplicate equal assertions allowed; conflicting assertions stay unknown."""
    if not rows:return None,'event_evidence_missing'
    if len({json.dumps(r,sort_keys=True) for r in rows})!=1:return None,'conflicting_event_evidence'
    return rows[0],None


def _finite(x):return type(x) in (int,float) and math.isfinite(x)


def _interval(row,evidence,context):
    b=evidence['binding'];a=row.get('start_ms');z=row.get('end_ms')
    if not _finite(a) or not _finite(z) or not a<=z<=b['event_ms']<=evidence['sampling']['captured_ms']:
        return 'event_interval_unknown_or_unsettled'
    if context.get('event_start_ms')!=a or context.get('event_end_ms')!=z:return 'current_event_interval_mismatch'
    return None


def evaluate(plan,rule,c,evidence,baseline,context):
    """Outer evaluate_rule already validates plan/event/frame/time/attempt.

    This layer also requires independent current entity and event scope. It is
    deliberately insufficient to give the top-level JSON a verified flag.
    """
    if configuration_issues(plan,rule,c):return 'unknown','outcome_requirement_pending'
    op=c['op'];b=evidence['binding'];context=context or {}
    if op in APPEARANCE_OPS:
        if rule['checkpoint']['event'].get('kind')=='after_enemy_action':
            for key in ('enemy_action_id','actor_enemy_ref','actor_enemy_entity_id','enemy_action_ref'):
                if not b.get(key) or context.get(key)!=b[key]:return 'unknown','appearance_enemy_skill_binding_pending'
        rows=[f for f in evidence['facts'] if f.get('condition_id')==c['condition_id'] and appearance_key(f.get('state_ref'))==appearance_key(c.get('state'))]
        f,reason=_one(rows)
        if f is None:return 'unknown',reason
        if f.get('occluded') is not False:return 'unknown','appearance_occluded_or_visibility_unknown'
        presence=f.get('presence')
        if presence=='present' and f.get('proof_kind')!='appearance_match':return 'unknown','appearance_positive_proof_missing'
        if presence=='absent' and (f.get('proof_kind')!='appearance_complete_search' or f.get('search_complete') is not True or evidence['sampling'].get('coverage')!='complete'):
            return 'unknown','appearance_absence_search_incomplete'
        values={'present':'pass','absent':'fail'} if op=='appearance_present' else {'present':'fail','absent':'pass'}
        return values.get(presence,'unknown'),None
    if op=='member_not_retired':
        from party_results import evaluate as evaluate_party
        required=dict(c,op='member_retired',cause={'mode':'any_confirmed'})
        value,reason=evaluate_party(required,evidence,baseline)
        if value=='pass':return 'fail',None
        rows=[x for x in evidence.get('party_entities',[]) if x.get('member_ref')==c.get('member_ref')]
        f=rows[0] if len(rows)==1 else {}
        if value!='fail':return 'unknown',reason
        if f.get('lifecycle_complete') is not True or f.get('lifecycle_event_id')!=b['event_id']:
            return 'unknown','retirement_exclusion_coverage_incomplete'
        return 'pass',None
    enemy=c['enemy_ref'];entity=(context.get('enemy_entities') or {}).get(enemy)
    if not entity or evidence['target']['entity_id']!=entity:return 'unknown','outcome_enemy_entity_unbound'
    if op=='enemy_defeated':
        f,reason=_one([r for r in (evidence.get('enemy_outcomes') or []) if r.get('enemy_ref')==enemy])
        if f is None:return 'unknown',reason
        if f.get('entity_id')!=entity or f.get('event_id')!=b['event_id'] or f.get('attempt_id')!=b['attempt_id']:
            return 'unknown','defeat_event_or_entity_mismatch'
        if f.get('proof_kind')!='final_defeat_resolution':return 'unknown','final_defeat_proof_missing'
        if f.get('result')=='not_defeated':return 'fail',None
        if f.get('result')=='defeated' and f.get('all_gauges_resolved') is True:return 'pass',None
        return 'unknown','final_defeat_or_remaining_gauges_unknown'
    if op in NP_OPS:
        event=rule['checkpoint']['event']
        keys=('enemy_action_id','actor_enemy_ref','actor_enemy_entity_id','enemy_action_ref','np_ref')
        if any(not b.get(k) or context.get(k)!=b[k] for k in keys):return 'unknown','current_np_actor_action_binding_missing'
        if b['actor_enemy_ref']!=enemy or b['actor_enemy_entity_id']!=entity or any(event.get(k)!=b[k] for k in ('enemy_action_ref','np_ref')):
            return 'unknown','np_actor_or_ability_mismatch'
        # Ignore other separately identified enemy actions, but never merge them.
        rows=[r for r in (evidence.get('enemy_np_events') or []) if r.get('enemy_action_id')==b['enemy_action_id']]
        f,reason=_one(rows)
        if f is None:return 'unknown',reason
        for key in keys+('event_id','attempt_id'):
            if f.get(key)!=b.get(key):return 'unknown','np_event_identity_mismatch'
        if f.get('effect_scope')!='single' or f.get('event_complete') is not True:return 'unknown','single_np_event_unresolved'
        reason=_interval(f,evidence,context)
        if reason:return 'unknown',reason
        if f.get('recipient_proof')!='direct_received_event':return 'unknown','aim_damage_or_hp_is_not_recipient_proof'
        recipients=f.get('recipients');mapping=context.get('party_entities') or {}
        if not isinstance(recipients,list):return 'unknown','recipient_set_pending'
        refs=[x.get('member_ref') for x in recipients];entities=[x.get('entity_id') for x in recipients]
        if len(set(refs))!=len(refs) or len(set(entities))!=len(entities) or any(not x.get('entity_id') or mapping.get(x.get('member_ref'))!=x['entity_id'] for x in recipients):
            return 'unknown','recipient_identity_conflict'
        if any(not mapping.get(m) for m in c['member_refs']):return 'unknown','requested_recipient_entity_unbound'
        wanted=set(c['member_refs']);hit=set(refs)
        if op=='enemy_np_victim_excluded' and wanted&hit:return 'fail',None
        if op=='enemy_np_victim_included' and wanted<=hit:return 'pass',None
        if f.get('recipient_coverage')!='complete':return 'unknown','recipient_exclusion_or_negative_coverage_incomplete'
        if not f.get('coverage_evidence_refs') or any(not isinstance(x,str) or not x for x in f['coverage_evidence_refs']):
            return 'unknown','recipient_coverage_evidence_missing'
        return ('pass' if op=='enemy_np_victim_excluded' else 'fail'),None
    return 'unknown','unsupported_outcome'


def configured_sl_action_refs(plan,turn_id):
    """Read the actual saved turn; null, empty and ordered IDs stay distinct."""
    rows=[t for t in plan['turns'] if t['turn_id']==turn_id]
    if len(rows)!=1:raise ValueError('回合引用不唯一或不存在')
    actions=rows[0].get('sl_actions')
    return None if actions is None else [a['action_id'] for a in actions]


def set_rule_sl_actions(plan,rule_id,action_refs):
    """Explicit player selection only; never chooses or sorts SL skills."""
    from copy import deepcopy
    p=deepcopy(plan)
    rows=[r for r in (p.get('status_rules') or {}).get('rules',[]) if r.get('rule_id')==rule_id]
    if len(rows)!=1:raise ValueError('规则引用不唯一或不存在')
    r=rows[0];known=configured_sl_action_refs(p,(r.get('checkpoint') or {}).get('turn_id'))
    if action_refs is not None and (not isinstance(action_refs,list) or any(x not in (known or []) for x in action_refs) or len(set(action_refs))!=len(action_refs)):
        raise ValueError('SL动作必须来自该回合实际sl_actions，不能继承其他模板')
    rec=r.setdefault('recovery',{})
    if rec is None:rec={};r['recovery']=rec
    perturb=rec.get('perturbation')
    if not isinstance(perturb,dict):perturb={};rec['perturbation']=perturb
    perturb.update(kind='configured_actions',action_refs=deepcopy(action_refs),group_refs=[])
    return p
