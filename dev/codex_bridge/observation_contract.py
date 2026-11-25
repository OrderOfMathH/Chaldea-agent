"""03 -> 06 -> 01 read-only envelope. Structural freshness is not visual truth.

Registry acceptance is a local, reviewed code-side input; producer labels and
model payloads cannot grant verification. Only the explicitly reviewed fields for each stage are registered.
"""
from copy import deepcopy
import json
import math
from jsonschema import Draft202012Validator


def object_schema(properties):
    return dict(type='object',properties=properties,required=list(properties),additionalProperties=False)


TEXT={'type':'string','minLength':1,'maxLength':200}
SHA={'type':'string','pattern':'^[0-9a-f]{64}$'}
UINT={'type':'integer','minimum':0}
STAMP={'type':'number','minimum':0}
NULL_TEXT={'type':['string','null']}
FIELDS=('scene','battle_context','party_slots','cards','skills','hp','np','enemy','attack_result','mystic_code','support_list')
IDENTITY=object_schema(dict(collector_id=TEXT,capture_session_id=TEXT,generation=UINT,device_session_id=TEXT))
BINDING=object_schema(dict(session_id=TEXT,plan_sha256=SHA,quest_attempt_id=TEXT,
    wave={'type':['integer','null'],'minimum':1},turn={'type':['integer','null'],'minimum':1},
    phase=NULL_TEXT,state_version=UINT,identity_generation=UINT,card_generation=UINT))
CLOCK=object_schema(dict(host_id=SHA,boot_id=SHA,domain_id=SHA,
    source={'enum':['windows.GetTickCount64','linux.CLOCK_BOOTTIME']},unit={'const':'ms'},
    captured_ms=STAMP,published_ms=STAMP,unix_ms=STAMP))
LIFECYCLE=object_schema(dict(IDENTITY['properties'],status={'enum':['starting','running','stopped','failed']},
    started_ms=STAMP,heartbeat_ms=STAMP,ended_ms={'type':['number','null'],'minimum':0}))
FRAME=object_schema(dict(frame_id=TEXT,sequence=UINT,sha256=SHA,relative_path=TEXT,
    width={'type':'integer','minimum':1},height={'type':'integer','minimum':1},
    evidence_kind={'enum':['synthetic_test_double','real_capture']}))
EVIDENCE=object_schema(dict(evidence_id=TEXT,frame_id=TEXT,frame_sha256=SHA,producer_id=TEXT,
    method=TEXT,model_sha256={'type':['string','null'],'pattern':'^[0-9a-f]{64}$'},
    confidence={'type':['number','null'],'minimum':0,'maximum':1}))
FIELD=object_schema(dict(status={'enum':['unknown','candidate','verified']},value={},
    evidence={'type':'array','items':EVIDENCE,'maxItems':32},verified_by=NULL_TEXT))
TRISTATE={'type':['boolean','null']}
NUMBER_OR_UNKNOWN={'type':['number','null'],'minimum':0}
MEMBER={'enum':[None,*['member'+str(i) for i in range(1,7)]]}
PARTY=object_schema({'member'+str(i):{'enum':[None,1,2,3,4,5,6]} for i in range(1,7)})
CARD=object_schema(dict(slot={'enum':[1,2,3,4,5]},owner=MEMBER,color={'enum':[None,'Q','A','B']},selectable=TRISTATE))
SKILL=object_schema(dict(available=TRISTATE,cooldown={'type':['integer','null'],'minimum':0},target_semantics_confirmed=TRISTATE))
VALUES=dict(scene=TEXT,battle_context=object_schema(dict(wave={'type':['integer','null'],'minimum':1},
    turn={'type':['integer','null'],'minimum':1})),party_slots=PARTY,
    cards={'type':'array','minItems':5,'maxItems':5,'items':CARD},
    skills={'type':'object','additionalProperties':SKILL},
    hp=object_schema({k:NUMBER_OR_UNKNOWN for k in PARTY['properties']}),
    np=object_schema({k:NUMBER_OR_UNKNOWN for k in PARTY['properties']}),
    enemy=object_schema(dict(count={'type':['integer','null'],'minimum':0},binding_id=NULL_TEXT,hp=NUMBER_OR_UNKNOWN,
                            bar_index={'type':['integer','null'],'minimum':0},break_observed=TRISTATE)),
    attack_result=object_schema(dict(operation_id=TEXT,group_id=TEXT,slots={'type':'array','minItems':3,'maxItems':3,
        'uniqueItems':True,'items':{'enum':[1,2,3,4,5]}},enemy_binding_id=TEXT,attack_finished=TRISTATE,extra_finished=TRISTATE,
        actual_critical={'type':'array','minItems':3,'maxItems':3,'items':TRISTATE},
        damage={'type':'array','minItems':3,'maxItems':3,'items':NUMBER_OR_UNKNOWN})),
    mystic_code=object_schema(dict(id={'type':['integer','null'],'minimum':1},level={'type':['integer','null'],'minimum':1},
                                 order_change_ready=TRISTATE)),
    support_list=object_schema(dict(list_generation=TEXT,rows={'type':'array','items':object_schema(dict(row_id=TEXT,
        selectable=TRISTATE,values={'type':'object'},field_evidence_ids={'type':'object','additionalProperties':TEXT}))})))


def field_schema(name):
    result=deepcopy(FIELD)
    result['properties']['value']={'anyOf':[{'type':'null'},VALUES[name]]}
    return result


ENVELOPE=object_schema(dict(schema_version={'const':'automata-observation-envelope-1'},
    producer=object_schema(dict(module={'const':'03'},producer_id=TEXT,adapter_sha256=SHA)),
    binding=BINDING,clock=CLOCK,lifecycle=LIFECYCLE,frame=FRAME,
    fields=object_schema({k:field_schema(k) for k in FIELDS})))

# Reviewed Support, Team and current basic battle fields have separate stage scopes.
# Producer labels do not grant verification; fixed independent reread is required.
ACCEPTED_VISUAL_SOURCES={'current-t1-fields03-8': {'adapter_sha256': 'fa4dd2520f0a8d090c9961b7fe9a70f12291cbdbca76acd41e48e495e4452c2c', 'verifier_id': 'current-t1-fixed-recompute03-6', 'fields': ['attack_result', 'battle_context', 'card_selection', 'cards', 'controls', 'mystic_code', 'np', 'np_cards', 'option_effects', 'party_slots', 'previous_step_effect', 'scene', 'skills', 'special_options', 'support_list', 'support_tracks', 'target_effects'], 'evidence_kind': 'real_capture', 'acceptance_evidence_sha256': '89687d39a86212f7c7a68708d683604276ce52112246ff5f515d5056180fd8f1', 'stage_fields': {'master_detail': ['scene', 'mystic_code', 'controls'], 'team': ['scene', 'mystic_code'], 'battle': ['scene', 'battle_context', 'party_slots', 'controls', 'skills', 'np', 'mystic_code', 'cards', 'card_selection', 'np_cards'], 'inspect': ['scene', 'battle_context', 'party_slots', 'controls', 'skills', 'np', 'cards', 'card_selection', 'np_cards', 'previous_step_effect'], 'skill': ['scene', 'battle_context', 'party_slots', 'controls', 'skills', 'np', 'mystic_code', 'previous_step_effect', 'target_effects', 'special_options', 'option_effects'], 'target': ['scene', 'battle_context', 'party_slots', 'controls', 'previous_step_effect'], 'result': ['scene', 'attack_result']}}}


def finite(v):return type(v) in (int,float) and math.isfinite(v)


def validate_shape(value,schema):
    # Reject non-finite JSON even in arbitrary field values; allow_nan is not JSON.
    json.dumps(value,allow_nan=False)
    error=next(Draft202012Validator(schema).iter_errors(value),None)
    if error:raise ValueError('schema:'+'.'.join(str(x) for x in error.path)+':'+error.message[:220])


def check_watermark(envelope,previous):
    """Repeated reads are idempotent; out-of-order/conflicting publications fail."""
    f=envelope['frame'];life=envelope['lifecycle'];b=envelope['binding'];stamp=envelope['clock']['captured_ms']
    current=dict(capture_session_id=life['capture_session_id'],generation=life['generation'],
                 sequence=f['sequence'],frame_id=f['frame_id'],sha256=f['sha256'],captured_ms=stamp,
                 identity_generation=b['identity_generation'],card_generation=b['card_generation'],
                 publication_sha256=__import__('hashlib').sha256(json.dumps(envelope,sort_keys=True,
                     separators=(',',':'),allow_nan=False).encode('utf-8')).hexdigest())
    if not previous:return [],current,True
    if any(current[k]!=previous[k] for k in ('capture_session_id','generation')):
        return ['collector_changed_without_explicit_binding'],None,False
    if current==previous:return [],current,False
    if current['sequence']<=previous['sequence'] or stamp<=previous['captured_ms']:
        return ['out_of_order_or_conflicting_frame'],None,False
    if current['frame_id']==previous['frame_id']:
        return ['frame_id_reused'],None,False
    if any(current[k]<previous[k] for k in ('identity_generation','card_generation')):
        return ['generation_regression'],None,False
    return [],current,True


def inspect_envelope(envelope,expected_binding,attachment,now,previous=None,accepted_sources=None,
                     required_fields=('scene','battle_context','party_slots','cards','skills','mystic_code'),max_age_ms=1500):
    if type(max_age_ms)is not int or not 0<max_age_ms<=5000:raise ValueError('frame_age_policy_invalid')
    result=dict(schema_version='automata-observation-review-1',layer='candidate',
        context_valid=False,fresh=False,live_observation=False,current_capture_candidate=False,
        frame_age_ms=None,publication_latency_ms=None,
        clock_status='unverified',blockers=[],field_review={},verified_observation=None,
        verified_for_execution=False,device_dispatch=False,next_watermark=None,is_new_frame=False)
    errors=result['blockers']
    try:
        schema=ENVELOPE
        if isinstance(envelope,dict) and envelope.get('schema_version')=='automata-observation-envelope-2':
            from contract_v2 import ENVELOPE_V2
            schema=ENVELOPE_V2
        validate_shape(envelope,schema)
    except (ValueError,TypeError) as exc:
        errors.append(str(exc));return result
    e=envelope;clock=e['clock'];life=e['lifecycle'];frame=e['frame'];binding=e['binding']
    result.update(frame=deepcopy(frame),binding=deepcopy(binding),lifecycle=deepcopy(life))
    if expected_binding is None:errors.append('bridge_binding_not_provided')
    else:
        for k in BINDING['properties']:
            if type(binding.get(k)) is not type(expected_binding.get(k)) or binding.get(k)!=expected_binding.get(k):
                errors.append('binding_mismatch:'+k)
    if not attachment:errors.append('collector_not_explicitly_attached')
    else:
        for k in IDENTITY['properties']:
            if type(life.get(k)) is not type(attachment.get(k)) or life.get(k)!=attachment.get(k):
                errors.append('collector_binding_mismatch:'+k)
    clock_keys=('host_id','boot_id','source','unit','domain_id')
    if not now.get('domain_id') or not finite(now.get('now_ms')):
        errors.append('local_boot_clock_unavailable')
    elif any(clock[k]!=now.get(k) for k in clock_keys):
        errors.append('boot_or_clock_domain_mismatch')
    else:
        result['clock_status']='same_host_boot_domain'
        if not life['started_ms']<=clock['captured_ms']<=clock['published_ms']<=life['heartbeat_ms']<=now['now_ms']:
            errors.append('clock_order_invalid_or_future')
        else:
            result['frame_age_ms']=now['now_ms']-clock['captured_ms']
            result['publication_latency_ms']=clock['published_ms']-clock['captured_ms']
            if result['frame_age_ms']>max_age_ms:errors.append('frame_expired')
            if now['now_ms']-life['heartbeat_ms']>1500:errors.append('collector_heartbeat_expired')
    if life['status']!='running' or life['ended_ms'] is not None:
        errors.append('collector_not_running')
    if life['ended_ms'] is not None and life['ended_ms']<life['started_ms']:
        errors.append('collector_lifecycle_invalid')
    watermark_errors,next_mark,is_new=check_watermark(e,previous);errors.extend(watermark_errors)
    result['context_valid']=not any(x.startswith(('binding_','bridge_','collector_binding_','collector_not_explicitly_')) for x in errors)
    result['fresh']=not errors
    result['current_capture_candidate']=result['fresh'] and frame['evidence_kind']=='real_capture'
    if not errors:result.update(next_watermark=next_mark,is_new_frame=is_new)
    registry=ACCEPTED_VISUAL_SOURCES if accepted_sources is None else accepted_sources
    acceptance=registry.get(e['producer']['producer_id'],{})
    all_verified=all(name in e['fields'] for name in required_fields);values={}
    for name,field in e['fields'].items():
        reasons=[]
        if field['status']=='unknown':
            if field['value'] is not None:reasons.append('unknown_must_have_null_value')
            reasons.append('unknown')
        else:
            if field['value'] is None:reasons.append('missing_value')
            if not field['evidence']:reasons.append('missing_field_evidence')
            if any(ev['frame_id']!=frame['frame_id'] or ev['frame_sha256']!=frame['sha256'] or
                   ev['producer_id']!=e['producer']['producer_id'] for ev in field['evidence']):
                reasons.append('field_evidence_not_from_corresponding_frame')
            if field['status']!='verified':reasons.append('candidate_only')
            if name=='battle_context' and isinstance(field['value'],dict):
                for key in ('wave','turn'):
                    if field['value'][key] is None:reasons.append('observed_battle_context_unknown:'+key)
                    elif field['value'][key]!=binding[key]:reasons.append('observed_battle_context_mismatch:'+key)
            if name=='party_slots' and isinstance(field['value'],dict):
                known=[v for v in field['value'].values() if v is not None]
                if len(known)!=len(set(known)):reasons.append('duplicate_observed_party_slot')
            if name=='cards' and isinstance(field['value'],list):
                if {v['slot'] for v in field['value']}!={1,2,3,4,5}:reasons.append('duplicate_or_missing_card_slot')
            if (not acceptance or acceptance.get('adapter_sha256')!=e['producer']['adapter_sha256'] or
                name not in acceptance.get('fields',[]) or not acceptance.get('acceptance_evidence_sha256') or
                field['verified_by']!=acceptance.get('verifier_id') or
                acceptance.get('evidence_kind')!=frame['evidence_kind']):
                reasons.append('source_not_independently_accepted')
        accepted=not reasons
        result['field_review'][name]=dict(status='verified' if accepted else ('unknown' if field['status']=='unknown' else 'candidate'),
                                        reasons=reasons,evidence=deepcopy(field['evidence']))
        values[name]=deepcopy(field['value']) if accepted else None
        if name in required_fields and not accepted:all_verified=False
    result['verified_fields']=deepcopy(values)
    result['required_fields']=list(required_fields)
    if not errors and all_verified:
        result['layer']='verified_observation'
        result['live_observation']=frame['evidence_kind']=='real_capture'
        result['verified_observation']=dict(binding=deepcopy(binding),frame=deepcopy(frame),fields=values,
            evidence_kind=frame['evidence_kind'],acceptance_evidence_sha256=acceptance['acceptance_evidence_sha256'])
    # Even verified observations are data, never permission or a dispatch function.
    return result
