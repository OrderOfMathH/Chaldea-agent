"""Pure retirement/entry/formation predicates for opt-in status rules v2.

Facts are provided by a synthetic fixture or a future independently validated
adapter. HP, portraits, predicted slots and Buff disappearance are not proofs.
"""
OPS={'member_retired','member_not_in_front','member_in_front','member_entered_front',
     'member_alive','member_actionable','frontline_matches'}


def configuration_issues(condition,member_ids):
    c=condition;op=c.get('op');rows=[]
    if op=='frontline_matches':
        if c.get('lineup_mode') not in ('exact','contains'):rows.append(('lineup_mode','需明确最终阵容精确匹配还是包含指定成员'))
        expected=c.get('expected_members')
        if not expected:rows.append(('expected_members','所需最终阵容待确认'))
        elif any(e.get('member_ref') not in member_ids for e in expected):rows.append(('expected_members','最终阵容角色身份待绑定'))
        elif len({e['member_ref'] for e in expected})!=len(expected):rows.append(('expected_members','最终阵容成员不可重复'))
        slots=[e.get('slot') for e in (expected or []) if e.get('slot') is not None]
        if any(type(s) is not int or not 1<=s<=3 for s in slots) or len(slots)!=len(set(slots)):
            rows.append(('expected_members','前排槽位须为不同的1/2/3，null明确不限定槽位'))
    elif c.get('member_ref') not in member_ids:rows.append(('member_ref','退场/补位必须使用明确角色身份，不依赖当前槽位'))
    if c.get('slot') is not None and not 1<=c['slot']<=3:rows.append(('slot','实际前排槽位须1/2/3，null不限定'))
    if op in ('member_in_front','member_entered_front'):
        policy=c.get('slot_policy')
        if policy not in ('any','exact'):rows.append(('slot_policy','指定槽位/明确不限槽位仍待确认'))
        if policy=='exact' and c.get('slot') is None:rows.append(('slot','所需槽位待确认'))
        if policy=='any' and c.get('slot') is not None:rows.append(('slot','不限槽位与指定槽位冲突'))
    if op=='member_retired':
        cause=c.get('cause') or {}
        if cause.get('mode') not in ('any_confirmed','specified_event'):rows.append(('cause.mode','需确认只要求死亡退场，还是限定原因'))
        if cause.get('mode')=='specified_event':
            for key in ('kind','enemy_ref','action_ref'):
                if not cause.get(key):rows.append(('cause.'+key,'指定攻击退场原因仍待确认'))
    if op=='member_entered_front' and c.get('entry_kind') not in ('reserve_replacement','any_confirmed'):
        rows.append(('entry_kind','需确认要求真实后排补位，还是任意已确认上场'))
    return rows


def evaluate(condition,evidence,baseline):
    """Called after status_rules checks plan/event/time/target/attempt binding."""
    c=condition;op=c['op'];rows=evidence.get('party_entities')
    def answer(outcome,reason=None):return outcome,reason
    if evidence.get('party_complete') is not True or type(evidence.get('formation_generation')) is not int:
        return answer('unknown','party_coverage_or_generation_unknown')
    if not isinstance(rows,list):return answer('unknown','actual_party_entities_missing')
    members=[r.get('member_ref') for r in rows];entities=[r.get('entity_id') for r in rows]
    front_slots=[r.get('slot') for r in rows if r.get('zone')=='front']
    if any(not x for x in members+entities) or len(set(members))!=len(members) or len(set(entities))!=len(entities) or any(type(s) is not int or not 1<=s<=3 for s in front_slots) or len(set(front_slots))!=len(front_slots):
        return answer('unknown','party_identity_or_slot_conflict')
    primary=evidence['target']
    if not any(r.get('member_ref')==primary['role_ref'] and r.get('entity_id')==primary['entity_id'] for r in rows):
        return answer('unknown','primary_party_entity_mismatch')
    # Every entity used for entry/retirement is linked to an actual pre-event
    # entity, not merely to a reused screen slot or a matching portrait.
    before=(baseline or {}).get('party_entities') or []
    def get(member):
        found=[r for r in rows if r.get('member_ref')==member]
        return found[0] if len(found)==1 else None
    def old(member):
        found=[r for r in before if r.get('member_ref')==member]
        return found[0] if len(found)==1 else None
    def located(r):return r is not None and r.get('zone') in ('front','back','retired')
    if op=='frontline_matches':
        if any(not located(r) for r in rows):return answer('unknown','formation_not_fully_resolved')
        expected=c.get('expected_members') or []
        if not expected or c.get('lineup_mode') not in ('contains','exact'):return answer('unknown','formation_requirement_pending')
        actual={r['member_ref']:r for r in rows if r['zone']=='front'}
        for wanted in expected:
            r=get(wanted.get('member_ref'))
            if r is None:return answer('unknown','expected_member_identity_unbound')
            if r['zone']!='front' or wanted.get('slot') is not None and r['slot']!=wanted['slot']:return answer('fail')
        return answer('pass' if c['lineup_mode']=='contains' or set(actual)=={w['member_ref'] for w in expected} else 'fail')
    member=c.get('member_ref');r=get(member)
    if not located(r):return answer('unknown','member_entity_or_location_unknown')
    if op in ('member_in_front','member_entered_front') and (c.get('slot_policy') not in ('any','exact') or c['slot_policy']=='exact' and c.get('slot') is None or c['slot_policy']=='any' and c.get('slot') is not None):
        return answer('unknown','slot_requirement_pending_or_conflicting')
    if op in ('member_retired','member_entered_front'):
        prior=old(member)
        if not located(prior) or prior.get('entity_id')!=r['entity_id']:return answer('unknown','prior_member_entity_unbound_or_changed')
        if (baseline or {}).get('party_complete') is not True:return answer('unknown','prior_party_coverage_unknown')
    if op=='member_not_in_front':return answer('fail' if r['zone']=='front' else 'pass')
    if op=='member_in_front':return answer('fail' if r['zone']!='front' or c.get('slot') is not None and r.get('slot')!=c['slot'] else 'pass')
    if op=='member_alive':return answer({'alive':'pass','dead':'fail'}.get(r.get('life'),'unknown'))
    if op=='member_actionable':return answer('pass' if r.get('actionable') is True else 'fail' if r.get('actionable') is False else 'unknown')
    if op=='member_entered_front':
        if r['zone']!='front':return answer('fail')
        if c.get('slot') is not None and r.get('slot')!=c['slot']:return answer('fail')
        entry=r.get('entry') or {}
        if prior['zone']!='back':return answer('unknown','required_reserve_baseline_missing')
        if entry.get('confirmed') is not True or entry.get('event_id')!=evidence['binding']['event_id'] or entry.get('from_zone')!='back':
            return answer('unknown','actual_entry_transition_unknown')
        if c.get('entry_kind')=='reserve_replacement':return answer('pass' if entry.get('kind')=='reserve_replacement' else 'fail')
        if c.get('entry_kind')=='any_confirmed':return answer('pass')
        return answer('unknown','entry_kind_pending')
    if op=='member_retired':
        if prior.get('life')!='alive' or prior['zone']=='retired':return answer('unknown','pre_event_alive_member_not_confirmed')
        if r.get('retirement')=='not_retired' and r.get('life')=='alive':return answer('fail')
        if r.get('retirement')!='confirmed' or r.get('life')!='dead' or r['zone']!='retired':
            return answer('unknown','death_retirement_not_confirmed')
        cause=c.get('cause') or {};fact=r.get('cause') or {}
        if cause.get('mode')=='any_confirmed':return answer('pass')
        if cause.get('mode')!='specified_event':return answer('unknown','retirement_cause_requirement_pending')
        if any(not cause.get(k) for k in ('kind','enemy_ref','action_ref')):return answer('unknown','specified_cause_pending')
        if fact.get('confirmed') is not True:return answer('unknown','retirement_cause_unconfirmed')
        b=evidence['binding']
        if fact.get('event_id')!=b['event_id'] or fact.get('victim_entity_id')!=r['entity_id']:
            return answer('unknown','retirement_cause_event_or_victim_unbound')
        if not b.get('actor_enemy_entity_id') or fact.get('enemy_entity_id')!=b['actor_enemy_entity_id']:
            return answer('unknown','retirement_enemy_entity_unbound')
        return answer('pass' if all(fact.get(k)==cause[k] for k in ('kind','enemy_ref','action_ref')) else 'fail')
    return answer('unknown','unsupported_party_predicate')
