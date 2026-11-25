"""Build static B6 wire schemas; no service, device or application imports.

JSON Schema checks shape only. TaskService re-derives every request under the
original owner mutex and compares the complete context/checkpoint/budget.
"""
from copy import deepcopy
import json
from pathlib import Path

DIR=Path(__file__).parent/'schemas'
def obj(fields,required=None):
    return dict(type='object',properties=fields,required=list(fields) if required is None else required,additionalProperties=False)
def nullable(x):return {'anyOf':[{'type':'null'},x]}
def number(low=0,high=None,integer=False):
    r=dict(type='integer' if integer else 'number',minimum=low)
    if high is not None:r['maximum']=high
    return r
def enum(*values):return dict(enum=list(values))
TEXT=dict(type='string',minLength=1)
SHA=dict(type='string',pattern='^[0-9a-f]{64}$')
OPAQUE=dict(type='object',description='Original contract snapshot; exact equality checked against original Store, never caller truth.')
POLICY=('confidence','stable_frames','stable_ms','max_gap_ms','max_age_ms','deadline_ms','exit_timeout_ms','close_not_after_ms')
COSTS=('ap','entries','retreats','refills','quartz','command_spells')
NAV=('recovery_continue',)
REENTRY=('open_battle_menu','choose_retreat','confirm_retreat','open_same_quest','refresh_support',
         'select_support','enter_quest','support_details','support_return','support_scroll','support_skill_panel')

def build():
    policy=obj({k:number(.95,1) if k=='confidence' else number(2,100,True) if k=='stable_frames' else
        dict(type='number',exclusiveMinimum=0,**({'maximum':1500} if k in ('max_gap_ms','max_age_ms') else
        {'maximum':120000} if k=='deadline_ms' else {'maximum':30000} if k=='exit_timeout_ms' else {})) for k in POLICY})
    basis=obj(dict(kind=enum('bounded_calibration','accepted_measurement'),reference=TEXT,
        fields=obj({k:obj(dict(value=policy['properties'][k],unit={'const':'ratio' if k=='confidence' else 'frames' if k=='stable_frames' else 'ms'},source_ref=TEXT)) for k in POLICY})))
    life=obj(dict(close=number(1,100,True),launch=number(0,100,True),failure_branch=enum('critical','break','either','probe'),
        stop_at=enum('absence','launch','reconciled'),local_timing_policy=policy,timing_basis=basis))
    def navigation(names,scenes):
        leaves=obj({k:number(1,100,True) for k in names},[]);leaves['minProperties']=1
        return obj(dict(max_inputs=number(1,100,True),leaf_limits=leaves,
            costs=obj({k:dict(const=0) if k in ('refills','quartz','command_spells') else number(0,10000,True) for k in COSTS}),
            initial_scene=enum(*scenes),stop_at={'const':{'kind':'scope_success'}}))
    ceiling=obj(dict(schema={'const':'automata-t1-recovery-ceiling06-1'},lifecycle=nullable(life),
        navigation=nullable(navigation(NAV,('continue_battle',))),
        reentry=nullable(navigation(REENTRY,('battle_cards','battle_attack_marker'))),
        post_enter={'const':'pause_reconcile_no_transfer'}))
    clock=obj(dict(host_id=TEXT,boot_id=TEXT,domain_id=TEXT,unit={'const':'ms'}))
    timed=deepcopy(clock);timed['properties']['now_ms']=number();timed['required'].append('now_ms')
    context=obj(dict(task_id=TEXT,run_family=TEXT,binding=OPAQUE,run_generation=number(0,integer=True),
        task_binding=obj({k:TEXT for k in ('session_id','plan_sha256','quest_attempt_id')}),scope=OPAQUE,owner=OPAQUE,
        device=OPAQUE,device_session_id=TEXT,collector_generation=number(0,integer=True),party_generation=number(0,integer=True),
        card_generation=number(0,integer=True),clock=clock,stop_stamp=nullable(number(0,integer=True)),launch_sha256=SHA,
        family_stop_stamps=dict(type='object',additionalProperties=nullable(number(0,integer=True)))))
    common=dict(cursor=number(0,integer=True),used_actions_sha256=SHA,retry_sha256=SHA)
    cp={'oneOf':[obj(dict(common,kind={'const':'pre_attack'},operation_id=TEXT,action_sha256=SHA)),
        obj(dict(common,kind={'const':'reentry'},reason=enum('local_reentry_required_missing_cards','local_reentry_required_exhausted'),state_version=number(0,integer=True)))]}
    request=obj(dict(schema={'const':'automata-t1-recovery-request06-1'},purpose=enum('recovery','reentry'),context=context,
        checkpoint=cp,allocation=ceiling,expected_family_budget_sha256=SHA,family_total=OPAQUE,expires=timed,
        user_source=obj(dict(operator=TEXT,user_authorization_ref=TEXT))))
    scope=json.loads((DIR/'task-owner-launch-scope.schema.json').read_text(encoding='utf8'))
    scope['properties']['schema']={'const':'automata-task-owner-launch-scope-2'}
    scope['properties']['permission']={'const':'supervised_t1_local'}
    local=scope['properties']['local_execution']['oneOf'][0]
    local['properties']['recovery_authority']=ceiling;local['required'].append('recovery_authority')
    for k in ('close','launch'):local['properties']['lifecycle']['properties'][k]={'const':0}
    scope['properties']['local_execution']=local
    # v1 repeats its permission-discriminated bodies in allOf. v2 is T1-only
    # with the complete local body above, so those v1 bodies must not survive.
    scope.pop('allOf',None)
    if 'local_execution' not in scope['required']:scope['required'].append('local_execution')
    for k in ('issued','expires'):scope['properties'][k]=timed
    result={'t1-recovery-ceiling.schema.json':ceiling,'t1-recovery-request.schema.json':request,
        'task-owner-launch-scope-v2.schema.json':scope}
    for name,schema in result.items():
        schema['$schema']='https://json-schema.org/draft/2020-12/schema'
        schema['title']=name
        schema['description']='Shape only; original runtime, family budget, exact CAS and timing acceptance remain mandatory.'
    return result

if __name__=='__main__':
    for name,schema in build().items():
        (DIR/name).write_text(json.dumps(schema,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
