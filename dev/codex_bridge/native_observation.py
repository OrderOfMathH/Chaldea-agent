"""06 native-frame projection and SAME-DOMAIN timing. No Unix conversion.

The caller supplies local state/operation and the fresh file review. Runtime
dispatch remains disabled until 01's owner/host and field acceptance are ready.
"""
from copy import deepcopy
from observation_contract import finite
from legacy import digest

CLOCK_KEYS=('host_id','boot_id','domain_id','source','unit')


def binding_from_state(s):
    result={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','phase','state_version','card_generation')}
    result['identity_generation']=s['party_generation'];return result


def review_timing(s,op,frame,now,max_age_ms=1500):
    errors=[];clock=frame.get('clock',{});intent=op.get('native_timing',{});identity=intent.get('clock',{})
    if frame.get('schema_version')!='automata-native-observation-2':errors.append('native_v2_clock_required')
    if not now.get('domain_id') or any(clock.get(k)!=now.get(k) or identity.get(k)!=now.get(k) for k in CLOCK_KEYS):
        errors.append('native_clock_domain_not_bound')
    captured=clock.get('captured_ms');published=clock.get('published_ms');current=now.get('now_ms')
    started=intent.get('created_ms');deadline=intent.get('deadline_ms');age=None
    if not all(finite(x) for x in (captured,published,current,started,deadline)):
        errors.append('native_millisecond_timestamps_required')
    elif not errors:
        if not started<=captured<=published<=current<=deadline:errors.append('native_clock_order_or_deadline')
        else:
            age=current-captured
            if age>max_age_ms:errors.append('native_frame_expired')
    if 'captured_at' in frame:errors.append('mixed_unix_and_monotonic_frame')
    if frame.get('operation_id')!=op.get('operation_id'):errors.append('native_operation_mismatch')
    if frame.get('binding')!=binding_from_state(s):errors.append('native_state_binding_mismatch')
    for key in ('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation'):
        if op.get('context',{}).get(key)!=s.get(key):errors.append('native_intent_context_mismatch:'+key)
    if op.get('status') in ('uncertain','cancelled','effect_confirmed'):errors.append('native_operation_not_dispatchable')
    steps=op.get('native_steps',[])
    if steps:
        last=steps[-1];returned=last.get('returned_ms')
        if last.get('status')!='returned' or not finite(returned) or not finite(captured) or captured<=returned:
            errors.append('native_previous_return_not_reconciled')
        if last.get('clock_domain')!=now.get('domain_id'):errors.append('native_step_clock_domain_missing')
    return dict(valid=not errors,blockers=errors,frame_age_ms=age,clock_domain=now.get('domain_id'),
                unit='ms',unix_conversion_performed=False)


def project_native(review,operation_id,entities=None):
    e=review.get('candidate',{});values=review.get('verified_fields',{})
    if not review.get('fresh') or not e.get('clock'):return None
    # Unverified values never enter this projection; per-page checks remain in 01.
    f=dict(schema_version='automata-native-observation-2',source='verified_field_projection',
        operation_id=operation_id,binding=deepcopy(e['binding']),clock=deepcopy(e['clock']),
        collector=deepcopy(e['lifecycle']),frame_id=e['frame']['frame_id'],frame_sha256=e['frame']['sha256'],
        resolution=[e['frame']['width'],e['frame']['height']],evidence_kind=e['frame']['evidence_kind'],
        publication_sha256=review['publication_sha256'],verified_field_evidence_ids=[])
    f['field_evidence']={}
    for name,value in values.items():
        f[name]=deepcopy(value)
        if review['field_review'][name]['status']=='verified':
            f['verified_field_evidence_ids'] += [v['evidence_id'] for v in review['field_review'][name]['evidence']]
            f['field_evidence'][name]=e['frame']['frame_id']
            if name in ('cards','np'):f[('card' if name=='cards' else 'np')+'_evidence_frame']=e['frame']['frame_id']
    slots=values.get('party_slots')
    f['front']={k:v for k,v in (slots or {}).items() if v in (1,2,3)}
    skills=values.get('skills') or {}
    f['skill_available']={k:v['available'] for k,v in skills.items()}
    if f['field_evidence'].get('cooldowns')!=f['frame_id']:
        f['cooldowns']={k:v['cooldown'] for k,v in skills.items()}
    f['target_semantics']={k:v['target_semantics_confirmed'] for k,v in skills.items()}
    if entities:
        f['cards']=deepcopy(entities.get('cards'));f['support_list']=deepcopy(entities.get('support_list'))
        f['np_cards']=deepcopy(entities.get('np_cards'))
        # Resolve only independently verified physical button facts through the
        # existing binder. Reader-provided UUIDs are never trusted.
        def entity(ref):
            if ref.get('kind')=='np':
                c=(f.get('np_cards') or {}).get(ref.get('owner'))
            else:c=next((c for c in (f.get('cards') or []) if c['slot']==ref.get('slot') and c['owner']==ref.get('owner')),None)
            return c if c and c['slot']==ref.get('slot') else None
        if f['field_evidence'].get('card_selection')==f['frame_id']:
            selected=[entity(ref) for ref in f['card_selection']]
            if all(selected) and len({c['entity_id'] for c in selected})==len(selected):
                f['selected_entities']=[c['entity_id'] for c in selected]
                f['field_evidence']['selected_entities']=f['frame_id']
            else:f['selected_entities']=None
        if f['field_evidence'].get('controls')==f['frame_id']:
            for control in f.get('controls') or []:
                ref=control['binding']
                if control['role'].startswith('card_'):
                    c=entity(ref)
                    if c and ref.get('entity_id') is None:ref['entity_id']=c['entity_id']
    f['projection_sha256']=digest(f)
    return f


def verify_projection(review,s,op,frame,now,entities=None,required_fields=()):
    errors=[]
    if not review.get('fresh'):errors.extend(review.get('blockers',['fresh_bound_publication_required']))
    for name in required_fields:
        if review.get('field_review',{}).get(name,{}).get('status')!='verified':errors.append('native_field_unverified:'+name)
    e=review.get('candidate',{})
    if e.get('frame',{}).get('evidence_kind')!='real_capture':errors.append('native_requires_real_capture')
    expected=project_native(review,op.get('operation_id'),entities)
    if expected is None or expected!=frame:errors.append('native_projection_does_not_match_current_verified_file')
    temporal=review_timing(s,op,frame,now);errors.extend(temporal['blockers'])
    if s.get('phase') in ('stopped','paused','uncertain','succeeded'):errors.append('native_session_not_actionable')
    return dict(observation_valid=not errors,blockers=errors,timing=temporal,
                device_dispatch=False,verified_for_execution=False)
