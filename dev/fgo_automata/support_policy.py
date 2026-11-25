"""Immutable starting support requirements and strict evidence matching.

Reuses UI05's eleven fields. Atlas IDs are comparison data, never BBC codes.
No image recognition, fallback selection, network or device actions here.
"""
from copy import deepcopy
import hashlib
import json
import math

from party_loadout import FIELDS, EXTRA_FIELDS, validate_condition, validate_loadout

KEYS = tuple(row[0] for row in FIELDS)
OPTIONAL_KEYS = tuple(row[0] for row in EXTRA_FIELDS)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def finite(value):
    return type(value) in (int,float) and math.isfinite(value)


def validate_ce_slot(rule):
    if (not isinstance(rule,dict) or set(rule)!={'mode','id','mlb'} or rule['mode']!='any' or
            type(rule['id'])is not int or rule['id']<=0 or rule['mlb'] is not True):
        raise ValueError('任意礼装槽必须明确礼装ID与同槽满破要求')


def freeze_support(plan):
    """Missing/unknown is preserved and blocks use; it never becomes 'any'."""
    validate_loadout(plan)
    supplied=plan.get('support_conditions') or {}
    ce_slot=plan.get('support_ce_slot')
    if ce_slot is not None:validate_ce_slot(ce_slot)
    keys=KEYS+tuple(key for key in OPTIONAL_KEYS if key in supplied or ce_slot is not None and key in ('ce_slot2_id','ce_slot2_mlb','ce_slot3_id','ce_slot3_mlb'))
    conditions={key:deepcopy(supplied.get(key,dict(mode='unknown',value=None))) for key in keys}
    if ce_slot is not None:
        if any(conditions[key]['mode']!='any' for key in ('craft_essence_id','mlb')):
            raise ValueError('任意槽要求须与主槽指定条件分开')
        for key in ('ce_slot2_id','ce_slot2_mlb','ce_slot3_id','ce_slot3_mlb'):
            if key not in supplied:conditions[key]=dict(mode='any',value=None)
    blockers=['助战%s待确认'%key for key,rule in conditions.items() if rule['mode']=='unknown']
    extra=sorted(set(supplied)-set(keys))
    blockers.extend('助战扩展条件尚无匹配适配：'+key for key in extra)
    supports=[p for p in plan['party'] if p.get('is_support') is True]
    member=deepcopy(supports[0]) if len(supports)==1 else None
    if member is None: blockers.append('必须明确一个助战成员身份')
    if member:
        ref=member.get('data_ref') or {};ce=member.get('craft_essence') or {}
        known={'servant_id':ref.get('svt_id'), 'craft_essence_id':ce.get('id'), 'mlb':ce.get('mlb'),
               'ascension':int(ref['combat_ascension']) if ref.get('combat_ascension') else None,
               'class_name':ref.get('class_name')}
        for key,actual in known.items():
            if conditions[key]['mode']=='eq' and actual is not None and actual!=conditions[key]['value']:
                blockers.append('助战条件与编队冲突：'+key)
    snapshot=dict(schema_version='support-policy-1',conditions=conditions,
                  extra_conditions={key:deepcopy(supplied[key]) for key in extra},
                  starting_member=member,blockers=blockers,
                  id_namespaces=dict(servant_id='atlas_svt_id',craft_essence_id='atlas_equip_id'))
    for key in ('ce_slot2_id','ce_slot3_id'):
        if key in conditions:snapshot['id_namespaces'][key]='atlas_equip_id'
    if ce_slot is not None:snapshot['ce_slot']=deepcopy(ce_slot)
    snapshot['sha256']=digest(snapshot)
    return snapshot


def validate_snapshot(snapshot):
    if (not isinstance(snapshot,dict) or snapshot.get('schema_version')!='support-policy-1' or
            digest({k:v for k,v in snapshot.items() if k!='sha256'})!=snapshot.get('sha256')):
        raise ValueError('起始助战快照哈希不匹配')
    keys=set(snapshot.get('conditions',{}))
    if not set(KEYS)<=keys or not keys<=set(KEYS+OPTIONAL_KEYS):raise ValueError('助战快照字段不完整')
    for key,rule in snapshot['conditions'].items():validate_condition(key,rule)
    if 'ce_slot' in snapshot:
        validate_ce_slot(snapshot['ce_slot'])
        if not all(key in keys for key in ('ce_slot2_id','ce_slot2_mlb','ce_slot3_id','ce_slot3_mlb')) or any(snapshot['conditions'][key]['mode']!='any' for key in ('craft_essence_id','mlb')):
            raise ValueError('任意槽快照缺少槽位字段或与主槽条件冲突')


def match_support(snapshot, row):
    """A row is already recognized, frame-bound evidence, not a name guess.

    Returns match/mismatch/unknown. Different friends meeting the same policy
    may match; the old row index/account is never reused after refreshing.
    """
    validate_snapshot(snapshot)
    if snapshot['blockers']:
        return dict(status='unknown',reasons=list(snapshot['blockers']))
    if not isinstance(row,dict) or not isinstance(row.get('row_id'),str) or not row['row_id']:
        return dict(status='unknown',reasons=['助战条目未绑定'])
    if row.get('selectable') is not True:
        return dict(status='mismatch' if row.get('selectable') is False else 'unknown',reasons=['助战可选性未确认'])
    return match_support_requirements(snapshot,row)


def match_support_requirements(snapshot,row):
    """Review field requirements only; does not establish row selectability."""
    validate_snapshot(snapshot)
    if snapshot['blockers']:
        return dict(status='unknown',reasons=list(snapshot['blockers']))
    if not isinstance(row,dict) or not isinstance(row.get('row_id'),str) or not row['row_id']:
        return dict(status='unknown',reasons=['助战条目未绑定'])
    values=row.get('values',{});evidence=row.get('field_evidence_ids',{})
    if not isinstance(values,dict) or not isinstance(evidence,dict):
        return dict(status='unknown',reasons=['助战资料结构未确认'])
    unknown=[];mismatches=[]
    for key,rule in snapshot['conditions'].items():
        mode=rule['mode']
        if mode=='any':continue
        actual=values.get(key)
        if actual is None or not isinstance(evidence.get(key),str) or not evidence[key]:
            unknown.append(key);continue
        try:validate_condition(key,dict(mode='eq',value=actual))
        except ValueError:unknown.append(key);continue
        namespace=snapshot['id_namespaces'].get(key)
        if namespace and (not isinstance(row.get('id_namespaces'),dict) or row['id_namespaces'].get(key)!=namespace):
            unknown.append(key);continue
        expected=rule['value']
        if (mode=='eq' and (type(actual) is not type(expected) or actual!=expected) or
                mode=='min' and actual<expected):mismatches.append(key)
    matched_ce_slot=None
    if snapshot.get('ce_slot'):
        target=snapshot['ce_slot'];uncertain=False
        for slot,id_key,mlb_key in ((1,'craft_essence_id','mlb'),(2,'ce_slot2_id','ce_slot2_mlb'),(3,'ce_slot3_id','ce_slot3_mlb')):
            identity=values.get(id_key);mlb=values.get(mlb_key)
            id_known=(type(identity)is int and identity>0 and isinstance(evidence.get(id_key),str) and bool(evidence[id_key]) and
                row.get('id_namespaces',{}).get(id_key)=='atlas_equip_id')
            mlb_known=(type(mlb)is bool and isinstance(evidence.get(mlb_key),str) and bool(evidence[mlb_key]))
            if id_known and identity==target['id'] and mlb_known and mlb is True:
                matched_ce_slot=slot;break
            if not (id_known and identity!=target['id'] or mlb_known and mlb is False):uncertain=True
        if matched_ce_slot is None:
            (unknown if uncertain else mismatches).append('ce_slot')
    # A confirmed mismatch is enough to reject a row even if other fields lack
    # evidence, but missing evidence alone is never a confirmed mismatch.
    return dict(status='mismatch' if mismatches else ('unknown' if unknown else 'match'),
                mismatched_fields=mismatches,unknown_fields=unknown,**({'matched_ce_slot':matched_ce_slot} if snapshot.get('ce_slot') else {}))


def select_support(snapshot, listing, context, now_ms, max_age_ms=1500):
    validate_snapshot(snapshot)
    if (not isinstance(listing,dict) or listing.get('source') not in ('manual_annotation','verified_adapter') or
            listing.get('scene')!='support_list' or
            any(listing.get(k)!=v for k,v in context.items()) or
            not isinstance(listing.get('frame_id'),str) or not listing['frame_id'] or
            not isinstance(listing.get('list_generation'),str) or not listing['list_generation'] or
            not finite(now_ms) or not finite(listing.get('captured_ms')) or
            not 0<=now_ms-listing['captured_ms']<=max_age_ms):
        return dict(status='unknown',selected=None,reason='助战名单来源/代次/时间未确认',rows=[])
    rows=listing.get('support_rows')
    if not isinstance(rows,list):return dict(status='unknown',selected=None,reason='助战名单缺失',rows=[])
    ids=[r.get('row_id') if isinstance(r,dict) else None for r in rows]
    if any(not isinstance(i,str) or not i for i in ids) or len(ids)!=len(set(ids)):
        return dict(status='unknown',selected=None,reason='助战条目身份重复或缺失',rows=[])
    evaluated=[dict(row_id=row['row_id'],**match_support(snapshot,row)) for row in rows]
    match=next((r for r in evaluated if r['status']=='match'),None)
    return dict(status='match' if match else ('unknown' if any(r['status']=='unknown' for r in evaluated) else 'no_match'),
                selected=match['row_id'] if match else None,rows=evaluated,
                policy_sha256=snapshot['sha256'],list_generation=listing['list_generation'])
