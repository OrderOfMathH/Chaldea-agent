"""Resolve the isolated target from the operator's original admission record."""
from registration import operator_s0_time_source,same
from s1_grant import original_instance_created

SCHEMA='automata-independent-current-entry-admission-1'


def trusted(service,ref):
    source=service.s0_time_source or operator_s0_time_source(service.directory)
    if source is None:raise ValueError('current_entry_operator_source_required')
    record=source.verified_grant(ref)
    if not isinstance(record,dict):raise ValueError('current_entry_original_grant_required')
    return record


def resolve(service,ref,binding,device,budget,plan,ident):
    raw=trusted(service,ref)
    if not same(device,dict(instance='1',created_timestamp=original_instance_created())):
        raise ValueError('current_entry_instance_changed')
    expected=dict(schema=SCHEMA,authorization_ref=ref,target_task_id=ident['task_id'],
        file_sha256=binding['file_sha256'],plan_sha256=binding['plan_sha256'],device_binding=device,
        budget=budget,quest_label=plan['quest_reentry']['quest_identity'],stage='current_team_to_first_entry',
        stop_at='enter_quest_then_capture_once',existing_ap_only=True,ap_cost_may_be_unknown=True)
    if not same({k:raw.get(k) for k in expected},expected):
        raise ValueError('current_entry_operator_grant_mismatch')
    for k in ('normal_entry_authority_id','operator'):
        if not isinstance(raw.get(k),str) or not raw[k].strip():raise ValueError('current_entry_'+k+'_required')
        expected[k]=raw[k]
    return expected

def reject_observation_ap(service,db,canonical):
    from independent_s0_admission import _grant_key
    key=_grant_key(canonical)
    if db.execute('SELECT 1 FROM tasks WHERE id=? AND run_key=?',(key[:32],'s0-'+key)).fetchone():
        raise ValueError('independent_s0_authorization_requires_original_task')
    schema='automata-independent-s0-grant-1'
    source=service.s0_time_source or operator_s0_time_source(service.directory,grant_schema=schema)
    grant=source.verified_grant(canonical) if source else None
    if isinstance(grant,dict) and grant.get('schema')==schema:
        raise ValueError('independent_s0_authorization_requires_original_task')

def dedicated(service,db,reference,*,normal_entry=False):
    from uuid import UUID
    import json
    if not isinstance(reference,str):return None,None
    try: canonical='00/'+str(UUID(reference.strip().removeprefix('00/').split('/',1)[0]))
    except ValueError:return None,None
    if normal_entry:reject_observation_ap(service,db,canonical)
    row=db.execute("select body from tasks where json_extract(body,'$.current_entry.authorization_ref')=?",(canonical,)).fetchone()
    source=service.s0_time_source or operator_s0_time_source(service.directory,grant_schema=SCHEMA)
    raw=source.verified_grant(canonical) if source else None
    return (json.loads(row[0])['current_entry'] if row else None,
            raw if isinstance(raw,dict) and raw.get('schema')==SCHEMA else None)


def authorize(service,db,target,authority_id,max_entries,operator,ref):
    from first_inspect_owner import reject_other_use
    reject_other_use(service,db,ref)
    reserved,active=dedicated(service,db,ref,normal_entry=True)
    target_grant=target.get('current_entry')
    if not (target_grant or reserved or active):return
    if (not target_grant or not active or not reserved or target_grant!=reserved or
            ref!=reserved['authorization_ref'] or max_entries!=1 or authority_id!=reserved['normal_entry_authority_id']
            or operator!=reserved['operator'] or target['task_id']!=reserved['target_task_id']
            or any(not same(active.get(k),v) for k,v in reserved.items() if k!='scope_id')):
        raise ValueError('dedicated_current_entry_normal_authority_required')
