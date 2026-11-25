"""Schemas shared by MCP validation, CLI checkpoints and exported JSON files."""
from pathlib import Path
import json
from jsonschema import Draft202012Validator, ValidationError


def obj(properties):
    return dict(type='object',properties=properties,required=list(properties),additionalProperties=False)


TEXT={'type':'string','minLength':1}
CONTEXT=obj({**{k:TEXT for k in ('session_id','plan_sha256','quest_attempt_id','phase','frame_id')},
             **{k:{'type':'integer','minimum':0} for k in
                ('wave','turn','state_version','party_generation','card_generation')},
             'captured_at':{'type':'number'}})
DECISION=obj({'schema_version':{'type':'string','enum':['automata-bridge-decision-1']},
              'choice':{'type':'string','enum':['execute','pause','stop']},
              'context':CONTEXT,'action_id':TEXT,'idempotency_key':TEXT})
SMOKE=obj({'capabilities_called':{'type':'boolean'},'state_called':{'type':'boolean'},
           'preview_called':{'type':'boolean'},'plan_sha256':TEXT,
           'device_dispatch':{'type':'boolean'},'observation_kind':TEXT,'summary':TEXT})

STATE={'type':'object','properties':dict(CONTEXT['properties'],
       schema_version={'const':'automata-bridge-state-1'},
       frame_id={'type':['string','null']},captured_at={'type':['number','null']},
       observation={'type':['object','null']},device_dispatch={'const':False},game_actions={'const':0},
       cursor={'type':'integer','minimum':0},pending_operation={'type':['string','null']}),
       'required':['schema_version',*CONTEXT['required'],'observation','device_dispatch','game_actions','cursor','pending_operation']}
OPERATION={'type':'object','properties':{'operation_id':TEXT,'action_id':TEXT,'idempotency_key':TEXT,
           'context':CONTEXT,'decision':DECISION,'action':{'type':'object'},'status':{'enum':[
           'intent','dispatched','returned','effect_confirmed','uncertain','cancelled']},
           'native_return':{'type':['object','null']},'effect':{'type':['object','null']},'device_dispatch':{'const':False}},
           'required':['operation_id','action_id','idempotency_key','context','decision','action','status','native_return','effect','device_dispatch']}
EVENT={'type':'object','properties':{'seq':{'type':'integer','minimum':1},'stamp':{'type':'number'},
       'event':TEXT,'device_dispatch':{'const':False}},'required':['seq','stamp','event','device_dispatch']}
OBSERVATION={'type':'object','properties':{**{k:CONTEXT['properties'][k] for k in
             ('session_id','plan_sha256','quest_attempt_id','wave','turn')},
             'schema_version':{'const':'automata-bridge-observation-1'},'evidence_kind':{'const':'synthetic_test_double'},
             'frame_id':TEXT,'captured_at':{'type':'number'},'party_generation':{'type':'integer'},
             'card_generation':{'type':'integer'},'party_slots':{'type':'object'},'front':{'type':'object'},
             'field_evidence':{'type':'object'},'cards':{'type':'array'},'scene':TEXT},
             'required':['schema_version','evidence_kind','session_id','plan_sha256','quest_attempt_id','wave','turn','frame_id',
                         'captured_at','party_generation','card_generation','party_slots','front','cards','field_evidence','scene']}


def validate_decision(value):
    try:
        Draft202012Validator(DECISION).validate(value)
    except ValidationError as exc:
        raise ValueError('invalid_decision_schema: '+exc.message) from exc


def export():
    from observation_contract import ENVELOPE,IDENTITY,BINDING
    from adapter_contract import REQUEST,RECEIPT,EFFECT
    from contract_v2 import ENVELOPE_V2
    from host_transport import REQUEST as HOST_REQUEST,RESPONSE as HOST_RESPONSE
    directory=Path(__file__).parent/'schemas'; directory.mkdir(exist_ok=True)
    for name,schema in [('decision',DECISION),('context',CONTEXT),('codex-smoke',SMOKE),
                        ('state',STATE),('operation',OPERATION),('event',EVENT),('observation',OBSERVATION),
                        ('observation-envelope',ENVELOPE),('collector-identity',IDENTITY),('observation-binding',BINDING),
                        ('adapter-request',REQUEST),('adapter-receipt',RECEIPT),('adapter-effect',EFFECT),
                        ('observation-envelope-v2',ENVELOPE_V2),('owned-host-request',HOST_REQUEST),
                        ('owned-host-response',HOST_RESPONSE)]:
        (directory/(name+'.schema.json')).write_text(json.dumps(
            dict(schema,**{'$schema':'https://json-schema.org/draft/2020-12/schema'}),indent=2),encoding='utf-8')
