"""Backward-compatible data upgrade; never adds a clock, identity or trust."""
from copy import deepcopy
from observation_contract import (ENVELOPE, FIELD, TEXT, NULL_TEXT, UINT, TRISTATE,
    object_schema as obj, validate_shape)

ENVELOPE_V2=deepcopy(ENVELOPE)
ENVELOPE_V2['properties']['schema_version']={'const':'automata-observation-envelope-2'}
props=ENVELOPE_V2['properties']['fields']['properties']
props['cards']['properties']['value']['anyOf'][1]['items']['properties']['entity_id']=NULL_TEXT
props['cards']['properties']['value']['anyOf'][1]['items']['required'].append('entity_id')
rows=props['support_list']['properties']['value']['anyOf'][1]['properties']['rows']['items']
rows['properties']['candidate_id']=NULL_TEXT;rows['required'].append('candidate_id')
CONTROL=obj(dict(role=TEXT,rect={'type':'array','minItems':4,'maxItems':4,'items':{'type':'number','minimum':0}},
    frame_id=TEXT,binding={'type':'object'},evidence_id=TEXT,enabled=TRISTATE))
NATIVE_VALUES=dict(controls={'type':'array','maxItems':64,'items':CONTROL},
    input_profile=obj(dict(skill_confirmation=TRISTATE,special_option=TRISTATE)),
    selected_entities={'type':'array','maxItems':3,'uniqueItems':True,'items':TEXT},
    selected_members={'type':'array','maxItems':2,'uniqueItems':True,'items':TEXT},
    previous_step_effect=obj(dict(step_id=TEXT,frame_id=TEXT,confirmed=TRISTATE,evidence_id=TEXT)),
    target_effects={'type':'object','additionalProperties':obj(dict(member=TEXT,frame_id=TEXT,evidence_id=TEXT))},
    effects={'type':'array','items':{'type':'object'}},
    support_tracks=obj(dict(list_generation=TEXT,rows={'type':'array','items':obj(dict(
        row_id=TEXT,track_key=TEXT,appearance_sha256={'type':'string','pattern':'^[0-9a-f]{64}$'}))})))
for name,value in NATIVE_VALUES.items():
    props[name]=deepcopy(FIELD);props[name]['properties']['value']={'anyOf':[{'type':'null'},value]}
    ENVELOPE_V2['properties']['fields']['required'].append(name)

# Existing local-observer contracts, carried as independently verified fields.
# Optional on saved v2 envelopes: old logs contain no such evidence.
FACT=obj(dict(value={'type':['boolean','number','null']},confidence={'type':'number','minimum':0,'maximum':1},evidence_id=TEXT))
COVERAGE=obj(dict(complete={'type':'boolean'},occluded={'type':'boolean'},max_gap_ms=UINT,
    start_frame_id=TEXT,end_frame_id=TEXT))
COMMON=dict(schema_version=TEXT,source={'enum':['pixel_candidate']},session_id=TEXT,attempt_id=TEXT,
    wave=UINT,turn=UINT,frame_id=TEXT,captured_ms={'type':'number','minimum':0},phase=TEXT)
RECOVERY_VALUES=dict(
    critical_observation=obj(dict(COMMON,position={'type':'integer','minimum':1,'maximum':3},actor_id=TEXT,
        card_entity_id=TEXT,binding_evidence_id=TEXT,evidence_id=TEXT,value={'type':'boolean'},
        confidence={'type':'number','minimum':.95,'maximum':1},damage_region_visible={'const':True},
        proof_kind={'enum':['critical_damage_popup','validated_noncritical_damage']},
        negative_validation_id=NULL_TEXT,coverage=COVERAGE)),
    completion_observation=obj(dict(COMMON,enemy_binding_id=TEXT,coverage=COVERAGE,
        critical={'type':'array','minItems':3,'maxItems':3,'items':FACT},
        completion=obj(dict(chain_resolved=FACT,extra_resolved=FACT)),
        enemies={'type':'object','additionalProperties':FACT})),
    observed_used_skills={'type':'array','uniqueItems':True,'items':TEXT},
    quest_identity=TEXT,recovery_complete={'type':'boolean'},
    cooldowns={'type':'object','additionalProperties':{'type':['integer','null'],'minimum':0}})
for name,value in RECOVERY_VALUES.items():
    props[name]=deepcopy(FIELD);props[name]['properties']['value']={'anyOf':[{'type':'null'},value]}
enemy=props['enemy']['properties']['value']['anyOf'][1]['properties']
enemy.update(identity_ref=NULL_TEXT,slot=NULL_TEXT,bars={'type':['integer','null'],'minimum':0},evidence_id=NULL_TEXT)

# Optional current-page facts; old recordings provide none. NP button identities
# are assigned by the existing entity binder, never by a reader or a charge value.
NP_BUTTON=obj(dict(owner={'enum':['member'+str(i) for i in range(1,7)]},
    slot={'enum':[1,2,3]},selectable=TRISTATE,entity_id=NULL_TEXT,
    frame_id=TEXT,order={'type':['integer','null'],'minimum':0,'maximum':3}))
BASIC_VALUES=dict(np_cards={'type':'object','additionalProperties':NP_BUTTON},
    card_selection={'type':'array','maxItems':3,'items':obj(dict(kind={'enum':['np','normal']},
        owner=TEXT,slot={'type':'integer','minimum':1,'maximum':5}))},
    special_options={'type':'object','additionalProperties':obj(dict(option=TEXT,selectable=TRISTATE,frame_id=TEXT,evidence_id=TEXT))},
    option_effects={'type':'object','additionalProperties':obj(dict(option=TEXT,frame_id=TEXT,evidence_id=TEXT))})
for name,value in BASIC_VALUES.items():
    props[name]=deepcopy(FIELD);props[name]['properties']['value']={'anyOf':[{'type':'null'},value]}
# A three-member active roster is legal. Absent rear slots stay absent; no zeros.
props['party_slots']['properties']['value']['anyOf'][1]['required']=[]
attack=props['attack_result']['properties']['value']['anyOf'][1]['properties']
attack['slots']['uniqueItems']=False  # NP slot1 and normal slot1 are different entities.
attack.update(enemy_binding_id={'anyOf':[TEXT,{'type':'null'}]},battle_finished=TRISTATE,settlement_observed=TRISTATE,
    played_card_entities={'type':['array','null'],'items':TEXT,'uniqueItems':True})


def upgrade_envelope(value):
    """v1 remains supported. v2 absent IDs stay null, never slot/row-derived."""
    schema=ENVELOPE if value.get('schema_version')=='automata-observation-envelope-1' else ENVELOPE_V2
    validate_shape(value,schema)
    result=deepcopy(value)
    if result['schema_version']=='automata-observation-envelope-2':return result
    result['schema_version']='automata-observation-envelope-2'
    cards=result['fields']['cards']['value']
    if cards is not None:
        for card in cards:card['entity_id']=None
    support=result['fields']['support_list']['value']
    if support is not None:
        for row in support['rows']:row['candidate_id']=None
    for name in NATIVE_VALUES:
        result['fields'][name]=dict(status='unknown',value=None,evidence=[],verified_by=None)
    validate_shape(result,ENVELOPE_V2)
    return result
