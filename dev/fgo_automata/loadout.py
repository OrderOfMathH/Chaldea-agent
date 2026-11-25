"""Explicit player choices over Atlas candidates; no inferred battle state."""
from copy import deepcopy
from turn_plan import validate


def choose_skill(plan, member_id, record, number, skill_id, level):
    member=next(p for p in plan['party'] if p['party_member_id']==member_id)
    ref=member.get('data_ref') or {}
    if (ref.get('svt_id'),ref.get('region'))!=(record['svt_id'],record['region']):
        raise ValueError('技能资料不属于当前阵容成员或区服')
    if level is not None and (type(level) is not int or not 1<=level<=10):
        raise ValueError('技能等级必须为1–10或待确认')
    if skill_id is not None and not any(s['skill_id']==skill_id and s['number']==number for s in record['skills']):
        raise ValueError('所选版本不属于这个从者的技能位')
    result=deepcopy(plan)
    member=next(p for p in result['party'] if p['party_member_id']==member_id)
    member.setdefault('skill_config',{})[str(number)]=dict(skill_id=skill_id,level=level,
        source_sha256=record['source_sha256'])
    validate(result)
    return result


def selected_skill(member, record, number):
    choice=member.get('skill_config',{}).get(str(number),{})
    variant=next((s for s in record['skills'] if s['number']==number and s['skill_id']==choice.get('skill_id')),None)
    stale=bool(choice and choice.get('source_sha256')!=record['source_sha256'])
    return variant,choice.get('level'),stale


def skill_summary(member, record, number):
    variant,level,stale=selected_skill(member,record,number)
    text='%s / Lv%s'%(variant['name'] if variant else '版本待确认',level if level is not None else '?')
    if variant and level is not None:
        cooldown=variant.get('cool_down') or []
        if len(cooldown)>=level:text+=' / 资料冷却%s'%cooldown[level-1]
    if stale:text+=' / 快照已变，需复核'
    return text


def choose_master(plan, record, enabled, level):
    if level is not None and (type(level) is not int or not 1<=level<=record['max_level']):
        raise ValueError('礼装等级超出本地资料范围')
    candidate=deepcopy(plan)
    candidate['mystic_code']=dict(id=record['id'],display_name=record['name'],region=record['region'],
        enabled=bool(enabled),level=level,max_level=record['max_level'],source_sha256=record['source_sha256'],
        source_url=record['source_url'],bbc_ref=None)
    validate(candidate)
    return candidate
