"""Optional, backward compatible UI configuration. No device or support-list adapter."""
from copy import deepcopy
import json
from pathlib import Path


FIELDS = [('servant_id','从者',None),('class_name','职阶',None),('ascension','实战灵基',4),
          ('craft_essence_id','概念礼装',None),('mlb','礼装满破',None),('servant_level','从者等级',120),
          ('skill1','技能1等级',10),('skill2','技能2等级',10),('skill3','技能3等级',10),
          ('np_level','宝具等级',5),('relation','好友 / 关注',None)]
MODES = {'待确认':'unknown','不限':'any','指定':'eq','至少':'min'}
EXTRA_FIELDS = [('grand','冠位从者',None),('ce_slot2_id','礼装槽2',None),('ce_slot2_mlb','槽2满破',None),
                ('ce_slot3_id','礼装槽3',None),('ce_slot3_mlb','槽3满破',None)]+[
                ('append%d'%i,'追加技能%d等级'%i,10) for i in range(1,6)]
ID_FIELDS = ('servant_id','craft_essence_id','ce_slot2_id','ce_slot3_id')
BOOL_FIELDS = ('mlb','grand','ce_slot2_mlb','ce_slot3_mlb')
MIN_FIELDS = ('servant_level','skill1','skill2','skill3','np_level')+tuple('append%d'%i for i in range(1,6))


def equipment_catalog(root):
    path=Path(root)/'catalog/equipment-local.json'
    data=json.loads(path.read_text(encoding='utf-8')) if path.exists() else dict(craft_essences=[],master_images={})
    for row in data['craft_essences']:
        if row['id']==9402100:
            row['aliases']=sorted(set(row.get('aliases',[])+['天堂之孔','天之孔','魔性菩萨']))
    return data


def set_equipment(plan,mid,record,level,mlb):
    result=deepcopy(plan);member=next(m for m in result['party'] if m['party_member_id']==mid)
    if record:
        member['craft_essence']=dict(id=record['id'],region=record['region'],
            display_name='天堂之孔 / 魔性菩萨' if record['id']==9402100 else record['name'],
            level=level,max_level=record['max_level'],mlb=mlb,ownership='unknown',
            source_sha256=record['source_sha256'],bbc_ref=None)
    else:member['craft_essence']=None
    validate_loadout(result)
    return result


def sync_support_equipment(plan, equips):
    """Bind explicitly requested CE to the borrowed member's planned loadout.

    This is configuration, never evidence that a game row has the CE/MLB.
    Unspecified requirements cannot guess or clear an existing equipment slot.
    """
    result=deepcopy(plan)
    members=[m for m in result['party'] if m.get('is_support') is True]
    rules=result.get('support_conditions') or {};rule=rules.get('craft_essence_id',{})
    if len(members)!=1 or rule.get('mode')!='eq':return result
    record=equips.get(rule.get('value'))
    if not record:raise ValueError('指定助战礼装不在本地资料库中')
    old=members[0].get('craft_essence') or {};same=old.get('id')==record['id']
    mlb=rules.get('mlb',{})
    result=set_equipment(result,members[0]['party_member_id'],record,
        old.get('level') if same else None,mlb.get('value') if mlb.get('mode')=='eq' else None)
    return result


def validate_condition(key,condition):
    if not isinstance(condition,dict) or condition.get('mode') not in MODES.values():
        raise ValueError('助战条件模式无效：'+key)
    mode=condition['mode'];value=condition.get('value')
    if mode in ('any','unknown'):
        if value is not None:raise ValueError('不限 / 待确认不能携带指定值')
        return
    maxima={k:limit for k,_,limit in FIELDS+EXTRA_FIELDS}
    if key not in maxima: return  # future fields remain preserved
    limit=maxima[key]
    if limit is not None or key in ID_FIELDS:
        if type(value) is not int or value<1 or limit and value>limit:
            raise ValueError('助战数值超出范围：'+key)
        if mode=='min' and key not in MIN_FIELDS:
            raise ValueError('该条件不支持至少：'+key)
    elif key in BOOL_FIELDS:
        if type(value) is not bool or mode!='eq':raise ValueError('满破要求须为指定是 / 否')
    else:
        if not isinstance(value,str) or not value or mode!='eq':raise ValueError('助战选项无效：'+key)
        if key=='relation' and value not in ('friend','follow','non_friend'):raise ValueError('好友关系无效')


def validate_loadout(plan):
    for member in plan['party']:
        ce=member.get('craft_essence')
        if ce is not None:
            if not isinstance(ce,dict) or type(ce.get('id')) is not int or ce['id']<1:raise ValueError('礼装资料ID无效')
            level=ce.get('level');maximum=ce.get('max_level')
            if type(maximum) is not int or maximum<1:raise ValueError('礼装等级上限缺少资料')
            if level is not None and (type(level) is not int or not 1<=level<=maximum):raise ValueError('礼装等级超出资料上限')
            if ce.get('mlb') is not None and type(ce['mlb']) is not bool:raise ValueError('满破须为是、否或待确认')
        if member.get('is_support') is not None and type(member['is_support']) is not bool:raise ValueError('助战标记无效')
        ref=member.get('data_ref') or {}
        asc=ref.get('combat_ascension')
        if asc is not None and str(asc) not in ('1','2','3','4'):raise ValueError('实战灵基须为1–4或待确认')
    conditions=plan.get('support_conditions')
    if conditions is not None:
        if not isinstance(conditions,dict):raise ValueError('助战条件无效')
        for key,value in conditions.items():validate_condition(key,value)


def loadout_issues(plan):
    problems=[];supports=[m for m in plan['party'] if m.get('is_support') is True]
    if len(supports)!=1:problems.append('助战人数为%d：保持草稿，需明确一个助战'%len(supports))
    for m in plan['party']:
        if m.get('loadout_review_required'):problems.append('%s：更换身份后需复核已有动作引用'%m['party_member_id'])
        if m.get('craft_essence_review_required'):problems.append('%s：区服已变，礼装待复核'%m['party_member_id'])
    for key,label,_ in FIELDS+[f for f in EXTRA_FIELDS if f[0] in (plan.get('support_conditions') or {})]:
        if (plan.get('support_conditions') or {}).get(key,{}).get('mode','unknown')=='unknown':problems.append('助战%s待确认'%label)
    if len(supports)==1:
        m=supports[0];ref=m.get('data_ref') or {};ce=m.get('craft_essence') or {}
        checks={'servant_id':ref.get('svt_id'),'ascension':int(ref['combat_ascension']) if ref.get('combat_ascension') else None,
                'craft_essence_id':ce.get('id'),'mlb':ce.get('mlb')}
        for key,actual in checks.items():
            condition=(plan.get('support_conditions') or {}).get(key,{})
            if condition.get('mode')=='eq' and actual is not None and actual!=condition.get('value'):
                problems.append('助战条件与编队配置冲突：'+dict((k,l) for k,l,_ in FIELDS)[key])
    return problems


def support_ce_slot_summary(plan,equips=None):
    rule=plan.get('support_ce_slot')
    if rule is None:return None
    from support_policy import validate_ce_slot
    validate_ce_slot(rule)
    name='午茶' if rule['id']==9403520 else (equips or {}).get(rule['id'],{}).get('name',str(rule['id']))
    return '满破%s：任意礼装位'%name


def support_summary(plan,catalog=None,equips=None):
    lines=[];conditions=plan.get('support_conditions') or {};reverse={v:k for k,v in MODES.items()}
    for key,label,_ in FIELDS+[f for f in EXTRA_FIELDS if f[0] in conditions]:
        condition=conditions.get(key,dict(mode='unknown'));mode=condition['mode'];value=condition.get('value')
        if key=='servant_id' and value in (catalog or {}):value='%s (%s)'%(catalog[value]['name'],value)
        if key in ('craft_essence_id','ce_slot2_id','ce_slot3_id') and value in (equips or {}):value='%s (%s)'%(equips[value]['name'],value)
        if key in BOOL_FIELDS and type(value) is bool:value='是' if value else '否'
        if key=='relation':value={'friend':'好友','follow':'关注','non_friend':'非好友'}.get(value,value)
        lines.append('%s：%s%s'%(label,reverse[mode],(' '+str(value)) if mode in ('eq','min') else ''))
    ce_slot=support_ce_slot_summary(plan,equips)
    if ce_slot:lines.insert(0,ce_slot)
    return '；'.join(lines)+'\n'+ '\n'.join(loadout_issues(plan))+'\n严格匹配：全部指定条件须有同一候选的有效证据；未知不通过、无匹配不放宽。\n执行能力：可离线检查截图候选；游戏助战筛选适配器未接通、未实测。'
