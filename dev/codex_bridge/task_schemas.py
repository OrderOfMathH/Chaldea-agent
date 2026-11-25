"""Public 05/06 task envelopes. Existing automata-plan/operation schemas unchanged."""
import json
from copy import deepcopy
from pathlib import Path
from schemas import obj,TEXT
from task_model_host import DECISION_SCHEMA

SHA=dict(type='string',pattern='^[0-9a-f]{64}$')
RUN_SUPPORT_POLICY=obj(dict(schema=dict(const='automata-run-support-policy-input06-1'),task_id=TEXT,request_id=TEXT,mode=dict(enum=['strict','explicit_temporary']),
    user_source=obj(dict(kind=dict(const='current_user_choice'),text=TEXT,reference=TEXT,run_generation=dict(type='integer',minimum=0))),
    overrides=dict(type='object',additionalProperties=obj(dict(mode=dict(const='any'),value=dict(type='null')))),
    issued=dict(type='object'),expires=dict(type='object')))
ENTRY_TRIAL_TRANSFER=obj(dict(schema=dict(const='automata-entry-trial-transfer-input06-1'),task_id=TEXT,request_id=TEXT))
SCOPE=obj(dict(first_turn=dict(type='integer',minimum=1),last_turn=dict(type='integer',minimum=1),plan_sha256=SHA))
BINDING=obj(dict(saved_path=TEXT,file_sha256=SHA,plan_sha256=SHA,plan_id=TEXT,revision={},scope=SCOPE))
START=obj(dict(saved=TEXT,scope=SCOPE,expected=BINDING,request_id=TEXT,
    device_id=dict(type=['string','null']),authorization=dict(type=['object','null']),mode=dict(enum=['production','offline'])))
STATUS=dict(type='object',required=['schema_version','task_id','status','binding','mode','execution_session_created',
    'request_record_created','task_created','device_dispatch','game_actions','progress','model_actual_evidence'],properties=dict(
    schema_version=dict(const='automata-managed-task-1'),task_id=dict(type='string',pattern='^[0-9a-f]{32}$'),
    status=dict(enum=['blocked','initializing','ready_offline','review_only','trial_waiting_owner','s0_waiting_owner','s1_waiting_owner','current_entry_waiting_owner','awaiting_effect','paused','reconciliation_required','completed','failed','stopped']),
    binding=BINDING,mode=dict(enum=['production','offline','offline_review','trial','offline_t1','s0_observation','s1_support','current_entry']),execution_session_created=dict(type='boolean'),
    request_record_created=dict(type='boolean'),task_created=dict(type='boolean'),device_dispatch=dict(const=False),
    game_actions=dict(type='integer',minimum=0),progress=dict(type=['object','null']),model_actual_evidence=dict(type=['object','null'])))
EVENTS=dict(type='object',required=['task_id','events','next_cursor'],properties=dict(task_id=TEXT,
    events=dict(type='array',items=dict(type='object',required=['seq','event'])),next_cursor=dict(type='integer',minimum=0)))
BUDGET=obj({k:dict(type='integer',minimum=0) for k in
    ('max_inputs','close','launch','entries','retreats','support_refreshes','ap','refills','quartz','command_spells','timeout_ms')})
for k in ('close','launch','entries','retreats','support_refreshes'):BUDGET['properties'][k]['maximum']=100
BUDGET['properties']['max_inputs'].update(minimum=1,maximum=200)
BUDGET['properties']['timeout_ms'].update(minimum=1,maximum=1200000)
for k in ('refills','quartz','command_spells'):BUDGET['properties'][k]['const']=0
TRIAL_START=obj(dict(saved=TEXT,scope=SCOPE,expected=BINDING,request_id=dict(type='string',minLength=1,maxLength=128),
    budget=BUDGET,mode=dict(enum=['trial','offline_t1'])))
TRIAL_START['properties'].update(run_generation=dict(type='integer',minimum=0),previous_task_id=dict(type=['string','null']))
OWNER_SCOPE=obj(dict(schema=dict(const='automata-task-owner-launch-scope-1'),root=TEXT,
    task_id=dict(type='string',pattern='^[0-9a-f]{32}$'),binding=BINDING,budget=BUDGET,
    run_generation=dict(type='integer',minimum=0),device_config=dict(type='object',properties=dict(binding_query=dict(enum=['serial_v1','bundled_v1','bundled_host_vm_v1']),capture_encoding=dict(enum=['adb_png','adb_raw_rgba_v1','adb_raw_gzip_v1','mumu_native_rgba_v1']))),
    operator=dict(type='string',minLength=1),user_authorization_ref=dict(type='string',minLength=1),
    permission=dict(enum=['connect_observe_only','capture_calibration_only','select_support_once','supervised_t1_local','supervised_support_local','supervised_team_local','supervised_entry_local']),max_frames=dict(type='integer',minimum=0,maximum=2000),
    issued=dict(type='object'),expires=dict(type='object'),runtime_event=dict(type=['object','null']),collector=dict(type=['object','null'])))
LOCAL_EXECUTION=obj(dict(trial=obj(dict(max_inputs=dict(type='integer',minimum=1,maximum=100),
    leaf_limits=dict(type='object',minProperties=1,additionalProperties=dict(type='integer',minimum=1,maximum=100)),
    costs=obj({k:dict(type='integer',minimum=0,**({'const':0} if k in ('quartz','command_spells') else {})) for k in ('ap','entries','retreats','refills','quartz','command_spells')}),
    action_refs=dict(type='array',items=TEXT),initial_scene=TEXT,stop_at=dict(type='object'))),
    lifecycle=obj(dict(close=dict(type='integer',minimum=0,maximum=100),launch=dict(type='integer',minimum=0,maximum=100),
        failure_branch=dict(enum=['critical','break','either','probe']),stop_at=dict(enum=['absence','launch','reconciled']))),
    entry=obj(dict(quest_label=TEXT,entry_mode=dict(const='player_selected_initial'),region=dict(const='JP'),allow_apples=dict(type='boolean'))),
    support_policy=dict(anyOf=[dict(type='null'),obj(dict(schema=dict(const='automata-run-support-reference06-1'),request_id=TEXT))]),
    ap_amendment_id=dict(type=['string','null']),stop_at=dict(enum=['T1_success_then_observe_T2_no_input','battle_settlement_stop_no_repeat'])))
LOCAL_EXECUTION['properties']['trial']['properties']['apple_refill']=obj(dict(item_id=dict(const=104),max_count=dict(type='integer',minimum=1,maximum=3)))
SUPPORT_EXECUTION=deepcopy(LOCAL_EXECUTION)
SUPPORT_EXECUTION['required'].append('post_select_frames')
SUPPORT_EXECUTION['properties']['post_select_frames']=dict(type='integer',minimum=1,maximum=3)
SUPPORT_EXECUTION['properties']['stop_at']=dict(const='support_selected_then_observe_team')
SUPPORT_EXECUTION['properties']['entry']['properties']['allow_apples']=dict(const=False)
for k in ('close','launch'):SUPPORT_EXECUTION['properties']['lifecycle']['properties'][k]=dict(const=0)
support_trial=SUPPORT_EXECUTION['properties']['trial']['properties']
for k in support_trial['costs']['properties']:support_trial['costs']['properties'][k]=dict(const=0)
support_trial['action_refs']['maxItems']=0
support_trial['initial_scene']=dict(const='support_list')
support_trial['stop_at']=dict(const=dict(kind='after_effect',action_ref='select_support'))
support_trial['leaf_limits']=dict(type='object',minProperties=1,additionalProperties=False,
    properties={k:dict(type='integer',minimum=1,maximum=1 if k=='select_support' else 100)
        for k in ('support_details','support_return','support_scroll','support_skill_panel','select_support','refresh_support')})
TEAM_EXECUTION=deepcopy(SUPPORT_EXECUTION)
TEAM_EXECUTION['required'].remove('post_select_frames');TEAM_EXECUTION['required']+=['post_edit_frames','team_edits']
TEAM_EXECUTION['properties'].pop('post_select_frames')
TEAM_EXECUTION['properties'].update(post_edit_frames=dict(type='integer',minimum=1,maximum=3),
    team_edits=dict(enum=[[dict(kind='swap_slots',slots=[1,2])],[dict(kind='team_change_formation')],[dict(kind='team_open_master_equipment')],[dict(kind='dismiss_login_bonus')],[dict(kind='home_list_scroll')],[dict(kind='home_open_main_interlude')],[dict(kind='home_open_crown')],[dict(kind='main_interlude_list_scroll')]]),stop_at=dict(enum=['team_layout_corrected_then_observe','team_preparation_opened_then_observe','login_notice_dismissed_then_observe','home_list_scrolled_then_observe','home_entry_opened_then_observe','main_interlude_scrolled_then_observe']))
team_trial=TEAM_EXECUTION['properties']['trial']['properties']
team_trial['initial_scene']=dict(enum=['team_confirmation','team_formation_configuration','login_bonus_popup','home','main_interlude_list'])
team_trial['stop_at']=dict(type='object')
team_trial['leaf_limits']=dict(type='object',minProperties=1,propertyNames=dict(pattern='^(team_|dismiss_login_bonus$|home_list_scroll$|home_open_main_interlude$|home_open_crown$|main_interlude_list_scroll$)'),additionalProperties=dict(type='integer',minimum=1,maximum=100))
TEAM_EXECUTION['allOf']=[{'if':{'properties':{'team_edits':{'const':[{'kind':'dismiss_login_bonus'}]}}},
    'then':{'properties':{'stop_at':{'const':'login_notice_dismissed_then_observe'},'trial':{'properties':{
        'max_inputs':{'const':1},'leaf_limits':{'const':{'dismiss_login_bonus':1}},
        'initial_scene':{'const':'login_bonus_popup'},'stop_at':{'const':{'kind':'after_effect','action_ref':'dismiss_login_bonus'}}}}}},
    'else':{'properties':{'trial':{'properties':{'initial_scene':{'enum':['team_confirmation','team_formation_configuration']},
        'leaf_limits':{'propertyNames':{'pattern':'^team_'}}}},'stop_at':{'enum':['team_layout_corrected_then_observe','team_preparation_opened_then_observe']}}}}]
TEAM_EXECUTION['allOf'][0]['else']={'if':{'properties':{'team_edits':{'const':[{'kind':'home_list_scroll'}]}}},
    'then':{'properties':{'stop_at':{'const':'home_list_scrolled_then_observe'},'trial':{'properties':{
        'max_inputs':{'const':1},'leaf_limits':{'const':{'home_list_scroll':1}},
        'initial_scene':{'const':'home'},'stop_at':{'const':{'kind':'after_effect','action_ref':'home_list_scroll'}}}}}},
    'else':TEAM_EXECUTION['allOf'][0]['else']}
TEAM_EXECUTION['allOf'][0]['else']={'if':{'properties':{'team_edits':{'const':[{'kind':'home_open_main_interlude'}]}}},
    'then':{'properties':{'stop_at':{'const':'home_entry_opened_then_observe'},'trial':{'properties':{
        'max_inputs':{'const':1},'leaf_limits':{'const':{'home_open_main_interlude':1}},
        'initial_scene':{'const':'home'},'stop_at':{'const':{'kind':'after_effect','action_ref':'home_open_main_interlude'}}}}}},
    'else':TEAM_EXECUTION['allOf'][0]['else']}
TEAM_EXECUTION['allOf'][0]['else']={'if':{'properties':{'team_edits':{'const':[{'kind':'home_open_crown'}]}}},
    'then':{'properties':{'stop_at':{'const':'home_entry_opened_then_observe'},'trial':{'properties':{
        'max_inputs':{'const':1},'leaf_limits':{'const':{'home_open_crown':1}},
        'initial_scene':{'const':'home'},'stop_at':{'const':{'kind':'after_effect','action_ref':'home_open_crown'}}}}}},
    'else':TEAM_EXECUTION['allOf'][0]['else']}
TEAM_EXECUTION['allOf'][0]['else']={'if':{'properties':{'team_edits':{'const':[{'kind':'main_interlude_list_scroll'}]}}},
    'then':{'properties':{'stop_at':{'const':'main_interlude_scrolled_then_observe'},'trial':{'properties':{
        'max_inputs':{'const':1},'leaf_limits':{'const':{'main_interlude_list_scroll':1}},
        'initial_scene':{'const':'main_interlude_list'},'stop_at':{'const':{'kind':'after_effect','action_ref':'main_interlude_list_scroll'}}}}}},
    'else':TEAM_EXECUTION['allOf'][0]['else']}
LOCAL_EXECUTION['properties']['normal_entry']=obj(dict(authorization_id=TEXT))
FIRST_ENTRY_EXECUTION=deepcopy(LOCAL_EXECUTION)
FIRST_ENTRY_EXECUTION['required'].append('normal_entry')
FIRST_ENTRY_EXECUTION['properties']['stop_at']=dict(const='enter_quest_then_capture_once')
FIRST_ENTRY_EXECUTION['properties']['entry']['properties']['allow_apples']=dict(const=False)
FIRST_ENTRY_EXECUTION['properties']['trial']['properties'].update(
    max_inputs=dict(const=3),initial_scene=dict(const='team_confirmation'),action_refs=dict(const=[]),
    leaf_limits=dict(const=dict(team_open_master_equipment=1,team_return_master_equipment=1,enter_quest=1)),
    costs=dict(const=dict(ap=0,entries=1,retreats=0,refills=0,quartz=0,command_spells=0)),
    stop_at=dict(const=dict(kind='after_capture',action_ref='enter_quest',max_frames=1)))
OWNER_SCOPE['properties']['local_execution']=dict(oneOf=[LOCAL_EXECUTION,SUPPORT_EXECUTION,TEAM_EXECUTION,FIRST_ENTRY_EXECUTION])
RESOURCE_AMENDMENT=obj(dict(task_id=TEXT,amendment_id=TEXT,expected_ap=dict(type='integer',minimum=0),
    ap_total=dict(type='integer',minimum=0),expected_refills=dict(type='integer',minimum=0),refills_total=dict(type='integer',minimum=0),
    operator=TEXT,authorization_ref=TEXT))
ENTRY_EFFECT_REQUEST=obj(dict(parent_task_id=TEXT,request_id=TEXT,action_id=TEXT,expected_pending_sha256=SHA,operator=TEXT,authorization_ref=TEXT))
COMMITTED_ENTRY_EFFECT_REQUEST=obj(dict(schema=dict(const='automata-committed-entry-effect-input06-1'),parent_task_id=TEXT,
    request_id=TEXT,expected_entry_sha256=SHA,expected_effect_receipt_sha256=SHA,operator=TEXT,authorization_ref=TEXT))
CURRENT_SUPPORT_DECLARATION=obj(dict(schema=dict(const='automata-player-support-declaration-input06-1'),
    parent_task_id=TEXT,declaration_id=TEXT,text=TEXT,source_ref=TEXT))
CURRENT_SUPPORT_REQUEST=obj(dict(schema=dict(const='automata-current-support-input06-1'),parent_task_id=TEXT,
    request_id=TEXT,historical_request_id=TEXT,declaration_event_seq=dict(type='integer',minimum=1),
    declaration_sha256=SHA,expected_entry_sha256=SHA,expected_effect_receipt_sha256=SHA,operator=TEXT,authorization_ref=TEXT))
ENTRY_EFFECT_REQUEST['properties']['review_kind']=dict(enum=['effect','login_interruption','notice_transition','notice_home','home_scroll','main_interlude_open','main_interlude_scroll','crown_open','player_support_restore'],default='effect')
ENTRY_CONTINUATION_REQUEST=obj(dict(parent_task_id=TEXT,request_id=TEXT,continuation_request_id=TEXT))
NORMAL_ENTRY_AUTHORITY=obj(dict(task_id=TEXT,authorization_id=TEXT,max_entries=dict(type='integer',minimum=1,maximum=2),operator=TEXT,authorization_ref=TEXT))
OWNER_SCOPE['allOf']=[
    {'if':{'properties':{'permission':{'enum':['supervised_t1_local','supervised_support_local','supervised_team_local','supervised_entry_local']}}},'then':{'required':['local_execution']},
     'else':{'not':{'required':['local_execution']},'properties':{'max_frames':{'maximum':3}}}},
    {'if':{'properties':{'permission':{'const':'supervised_support_local'}}},'then':{'properties':{'local_execution':SUPPORT_EXECUTION,'max_frames':{'minimum':1,'maximum':60}}}},
    {'if':{'properties':{'permission':{'const':'supervised_t1_local'}}},'then':{'properties':{'local_execution':LOCAL_EXECUTION}}}]
OWNER_SCOPE['allOf'].append({'if':{'properties':{'permission':{'const':'supervised_entry_local'}}},
    'then':{'properties':{'local_execution':FIRST_ENTRY_EXECUTION,'max_frames':{'minimum':1,'maximum':60}}}})
OWNER_SCOPE['allOf'].append({'if':{'properties':{'permission':{'const':'supervised_team_local'}}},'then':{'properties':{'local_execution':TEAM_EXECUTION,'max_frames':{'minimum':1,'maximum':60}}}})
OWNER_SCOPE['allOf'].append({'if':{'required':['local_execution'],'properties':{'local_execution':{'required':['team_edits'],
    'properties':{'team_edits':{'enum':[[{'kind':'dismiss_login_bonus'}],[{'kind':'home_list_scroll'}],[{'kind':'home_open_main_interlude'}],[{'kind':'home_open_crown'}],[{'kind':'main_interlude_list_scroll'}]]}}}}},
    'then':{'properties':{'device_config':{'required':['capture_encoding'],'properties':{'capture_encoding':{'const':'mumu_native_rgba_v1'}}}}}})
S0_BUDGET=obj({key:({'type':'integer','minimum':1,'maximum':60000} if key=='timeout_ms' else {'const':0})
               for key in BUDGET['properties']})
OWNER_SCOPE['properties'].update(s0_scope_id=dict(type='string',pattern='^s0-[0-9a-f]{64}$'),budget=dict(type='object'))
OWNER_SCOPE['allOf'].append({
    'if':{'required':['s0_scope_id']},
    'then':{'properties':dict(budget=S0_BUDGET,permission=dict(const='capture_calibration_only'),max_frames=dict(const=1),
        runtime_event=dict(type='null'),collector=dict(type='null'),run_generation=dict(const=0),
        device_config=dict(required=['binding_query','capture_encoding'],properties=dict(
            binding_query=dict(const='bundled_v1'),capture_encoding=dict(const='mumu_native_rgba_v1'))))},
    'else':{'properties':{'budget':BUDGET}}})
S1_BUDGET=deepcopy(S0_BUDGET)
S1_BUDGET['properties'].update(max_inputs=dict(const=1),timeout_ms=dict(type='integer',minimum=1,maximum=30000))
OWNER_SCOPE['properties']['s1_scope_id']=dict(type='string',pattern='^s1-[0-9a-f]{64}$')
OWNER_SCOPE['allOf'].append({
    'if':{'properties':{'permission':{'const':'select_support_once'}}},
    'then':{'required':['s1_scope_id'],'properties':dict(budget=S1_BUDGET,max_frames=dict(const=2),
        runtime_event=dict(type='null'),collector=dict(type='null'),run_generation=dict(const=0),
        device_config=dict(required=['binding_query','capture_encoding'],properties=dict(instance=dict(const=1),
            binding_query=dict(const='bundled_v1'),capture_encoding=dict(const='mumu_native_rgba_v1'))))},
    'else':{'not':{'required':['s1_scope_id']}}})
DEPLOYMENT=dict(type='object',required=['schema','root','state','task_id','device_connected','owner_bound','executing','automatic_resume'],properties=dict(
    schema=dict(const='automata-task-deployment-status-1'),root=TEXT,task_id=dict(type=['string','null']),
    state=dict(enum=['no_task','control_only','waiting_scope','starting','not_connected','device_bound','missing_trusted_fields',
        'expired','other_task_running','disconnected_reconcile','stopped','waiting_action_scope']),
    device_connected=dict(type='boolean'),owner_bound=dict(type='boolean'),executing=dict(const=False),automatic_resume=dict(const=False)))
SESSION_REQUEST=obj(dict(host_id=dict(type='string',pattern='^[0-9a-f]{32}$'),
    token=dict(type='string',minLength=64,maxLength=64),request_id=dict(type='string',minLength=1,maxLength=160),
    method=dict(enum=['health','capabilities','preflight','start','start_trial','state','events','reconcile',
        'checkpoint','pause','stop','shutdown','t1_call','model_fixture']),args=dict(type='object')))
SESSION_REQUEST['description']='Loopback operator protocol. token is local only. t1_call arguments are validated by original 01; model_fixture requires explicit offline_t1. MCP exposes neither.'


def export():
    base=Path(__file__).parent/'schemas'
    for name,value in [('run-support-policy',RUN_SUPPORT_POLICY),('entry-trial-transfer',ENTRY_TRIAL_TRANSFER),('task-start',START),('task-status',STATUS),('task-events',EVENTS),('stage-decision',DECISION_SCHEMA),
            ('t1-trial-budget',BUDGET),('t1-trial-start',TRIAL_START),('task-session-request',SESSION_REQUEST),
            ('task-owner-launch-scope',OWNER_SCOPE),('task-deployment',DEPLOYMENT),('family-resource-amendment',RESOURCE_AMENDMENT),
            ('support-local-execution',SUPPORT_EXECUTION),('team-local-execution',TEAM_EXECUTION),
            ('entry-effect-request',ENTRY_EFFECT_REQUEST),('committed-entry-effect-request',COMMITTED_ENTRY_EFFECT_REQUEST),
            ('current-support-declaration',CURRENT_SUPPORT_DECLARATION),('current-support-request',CURRENT_SUPPORT_REQUEST),
            ('entry-continuation-request',ENTRY_CONTINUATION_REQUEST),('normal-quest-entry-authority',NORMAL_ENTRY_AUTHORITY)]:
        (base/(name+'.schema.json')).write_text(json.dumps(dict(value,**{'$schema':'https://json-schema.org/draft/2020-12/schema'}),indent=2),encoding='utf-8')


if __name__=='__main__':export()
