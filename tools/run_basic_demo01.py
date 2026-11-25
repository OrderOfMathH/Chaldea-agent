"""Original basic task/launcher. Default checks; --observe reads; --execute runs the saved plan."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'dev/fgo_automata'),str(ROOT/'dev/codex_bridge')]
from task_service import TaskService
from task_bootstrap import scope_template,validate_scope,request_owner,write
from clock_contract import read_clock
from turn_plan import load_plan
from legacy import digest

BUDGET=dict(max_inputs=50,timeout_ms=600000,close=0,launch=0,entries=1,retreats=0,
            support_refreshes=1,ap=0,refills=0,quartz=0,command_spells=0)
PLAN=ROOT/'dev/fgo_automata/plans/bbc-basic-np-np-q-20261105.draft.json'

def execution_scope(plan,policy,normal,remaining):
    """Install the eight-action plan's leaves, not a second action loop."""
    turn=plan['turns'][0]
    leaves=dict(select_support=1,enter_quest=1,support_scroll=2,refresh_support=1,
        support_details=2,support_return=2,support_skill_panel=2,inspect_cards=2,back_from_cards=1,
        skill=8,skill_confirm=8,target=1,special_option=1,master_menu=2,master_menu_close=1,
        attack_open=1,card_1=1,card_2=1,card_3=1,
        team_open_master_equipment=1,team_return_master_equipment=1)
    leaves['refresh_support']=min(leaves['refresh_support'],remaining['support_refreshes'])
    leaves['confirm_support_refresh']=leaves['refresh_support']
    leaves={k:v for k,v in leaves.items() if v}
    result=dict(trial=dict(max_inputs=min(50,remaining['max_inputs']),leaf_limits=leaves,
        costs=dict(ap=0,entries=1,retreats=0,refills=0,quartz=0,command_spells=0),
        action_refs=[a['action_id'] for a in turn['regular_actions']]+[g['group_id'] for g in turn['groups']],
        initial_scene='support_list',stop_at=dict(kind='scope_success')),
        lifecycle=dict(close=0,launch=0,failure_branch='either',stop_at='reconciled'),
        entry=dict(quest_label=plan['quest_reentry']['quest_identity'],entry_mode='player_selected_initial',
            region='JP',allow_apples=False),support_policy=None if policy is None else dict(schema='automata-run-support-reference06-1',request_id=policy['request_id']),ap_amendment_id=None,
        stop_at='battle_settlement_stop_no_repeat')
    if normal is not None:result['normal_entry']=dict(authorization_id=normal['authorization_id'])
    return result


def prepare(service,plan,request_id,authorization_ref,install,instance,out,*,execute=False,previous_task_id=None,window_ms=None):
    from owned_task_loop import load_native_support
    from current_t1_publication01 import reader
    from types import SimpleNamespace
    load_native_support();reader(SimpleNamespace())
    p=load_plan(plan);scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(p))
    checked=service.preflight(plan,scope)
    if checked['executor_review']['status']!='offline_ready':raise ValueError('basic_plan_preflight:'+str(checked))
    write(out/'preflight.json',checked)
    generation=service.task_status(previous_task_id)['run_generation']+1 if previous_task_id else 0
    task=service.start_t1_trial(plan,scope,checked['binding'],request_id,BUDGET,
        run_generation=generation,previous_task_id=previous_task_id)
    if not task.get('task_created'):raise ValueError('basic_trial_not_created:'+str(task))
    if task.get('startup'):raise ValueError('existing_launch_inspect_only_no_reconnect')
    tid=task['task_id'];write(out/'admission.json',task)
    remaining=service.family_budget(tid)['remaining']
    duration=min(600000 if execute else 60000,remaining['timeout_ms'])
    if duration<=0:raise ValueError('basic_family_time_exhausted')
    if window_ms is not None:
        if type(window_ms) is not int or not 0<window_ms<=duration:
            raise ValueError('basic_window_exceeds_existing_scope_or_remaining:'+str(duration))
        duration=window_ms
    now=read_clock();end=dict(now,now_ms=now['now_ms']+duration)
    policy=service.select_support_policy(tid,request_id+'-strict','strict',dict(kind='current_user_choice',
        text='好友莉莉丝Rider405900、120级、NP5、主10/10/10、CE9403520满破',
        reference=authorization_ref,run_generation=generation),{},now,end)
    write(out/'support-policy.json',policy)
    normal=service.authorize_normal_quest_entry(tid,request_id+'-normal-ap',1,'01',authorization_ref)
    write(out/'normal-entry.json',normal)
    state=service._bridge(tid).get_state()
    grant=scope_template(service,tid);now=read_clock()
    grant.update(operator='01',user_authorization_ref=authorization_ref,permission='connect_observe_only',
        issued=now,expires=end,max_frames=1,
        device_config=dict(install=install,instance=instance,command_timeout_seconds=5,
            binding_query='bundled_v1',capture_encoding='mumu_native_rgba_v1'),
        runtime_event=dict(event_id=request_id+'-support-declaration',kind='entry_navigation',action_refs=[],turn_id=None,
            entities={},layout_id='alice-t1-jp-16x9-v1',scene='support_list',
            identity_generation=state['party_generation'],party_generation=state['party_generation'],
            card_generation=state['card_generation'],collector_generation=0))
    if execute:
        grant.update(permission='supervised_t1_local',max_frames=2000,
            local_execution=execution_scope(p,policy,normal,remaining))
    validate_scope(service,tid,grant);write(out/'scope.json',grant)
    write(out/'budget-before.json',service.family_budget(tid))
    return task,grant

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan',default=str(PLAN));p.add_argument('--root',default=str(ROOT/'dev/codex_bridge/runs/tasks'))
    mode=p.add_mutually_exclusive_group();mode.add_argument('--observe',action='store_true');mode.add_argument('--execute',action='store_true')
    p.add_argument('--previous-task-id');p.add_argument('--request-id');p.add_argument('--authorization-ref')
    p.add_argument('--window-ms',type=int,help='Explicit shorter window within original family remaining time; never adds time')
    p.add_argument('--install');p.add_argument('--instance',type=int);p.add_argument('--output',required=True)
    args=p.parse_args();out=Path(args.output).resolve();out.mkdir(parents=True,exist_ok=False)
    if not args.observe and not args.execute:
        from execution_plan import plan_preflight
        plan=load_plan(args.plan);result=plan_preflight(plan,dict(first_turn=1,last_turn=1,plan_sha256=digest(plan)))
        write(out/'plan-check.json',result);print(json.dumps(result,ensure_ascii=False));return
    if any(v is None or v=='' for v in (args.request_id,args.authorization_ref,args.install,args.instance)):
        p.error('--observe/--execute requires current request, authorization, install and explicit instance')
    service=TaskService(args.root)
    task,grant=prepare(service,Path(args.plan),args.request_id,args.authorization_ref,args.install,args.instance,out,
        execute=args.execute,previous_task_id=args.previous_task_id,window_ms=args.window_ms)
    launched=request_owner(service,task['task_id'],out/'scope.json');write(out/'launch.json',launched)
    print(json.dumps(dict(task_id=task['task_id'],launch=launched),ensure_ascii=False))

if __name__=='__main__':main()
