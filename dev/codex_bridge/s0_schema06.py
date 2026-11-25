"""Static shape of the local S0 request; authoritative validation is in service."""
import json
from pathlib import Path

def schema():
    text={'type':'string','minLength':1};sha={'type':'string','pattern':'^[0-9a-f]{64}$'}
    clock={'type':'object','required':['host_id','boot_id','domain_id','unit','now_ms'],
        'properties':{**{k:text for k in ('host_id','boot_id','domain_id')},'unit':{'const':'ms'},'now_ms':{'type':'number','minimum':0}}}
    declaration={'type':'object','additionalProperties':False,'required':['text','source_ref','current_scene','visual_verified'],
        'properties':{'text':text,'source_ref':text,'current_scene':{'type':'null'},'visual_verified':{'const':False}}}
    device={'type':'object','additionalProperties':False,
        'properties':{'install':text,'instance':{'type':'integer','minimum':0},'command_timeout_seconds':{'const':5},
            'binding_query':{'enum':['bundled_v1','bundled_host_vm_v1']},'capture_encoding':{'const':'mumu_native_rgba_v1'}},
        'required':['install','instance','command_timeout_seconds','binding_query','capture_encoding']}
    fields=dict(schema={'const':'automata-child-support-window06-1'},request_id={'type':'string','pattern':'^[A-Za-z0-9]{1,32}$'},
        parent_task_id=text,child_task_id=text,historical_request_id=text,continuation_id=text,checkpoint_sha256=sha,creation_sha256=sha,
        binding={'type':'object'},run_family=sha,expected_budget_sha256=sha,operator=text,authorization_ref=text,declaration=declaration,
        issued=clock,expires=clock,max_frames={'const':1},max_inputs={'const':0},lifecycle_actions={'const':0},device_config=device)
    return {'$schema':'https://json-schema.org/draft/2020-12/schema','title':'Existing child S0 observation request v1',
        'description':'Local operator request only. Original lineage, full family, owner, frame and time checks are mandatory.',
        'type':'object','additionalProperties':False,'required':list(fields),'properties':fields}

if __name__=='__main__':
    (Path(__file__).parent/'schemas/child-support-window.schema.json').write_text(json.dumps(schema(),indent=2)+'\n',encoding='utf8')
