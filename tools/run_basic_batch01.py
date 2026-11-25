"""Bounded original-owner rounds in one existing family; draft by default."""
from pathlib import Path
import argparse,json,sys,time
ROOT=next(p for p in Path(__file__).resolve().parents if (p/'PROJECT_MASTER.md').is_file())
sys.path[:0]=[str(ROOT/'dev/fgo_automata'),str(ROOT/'dev/codex_bridge'),str(ROOT/'tools')]


def completed(service,task_id):
    """Existing committed settlement plus a released owner, never a return alone."""
    from completed_batch06 import old_facts
    host=json.loads((service.directory/'session-host/state.json').read_bytes())
    if (host.get('task_id')!=task_id or host.get('phase')!='stopped' or
            host.get('owner_released') is not True or host.get('owner_attached') or
            host.get('device_connected') or host.get('lease_held')):
        raise ValueError('batch_previous_owner_not_released')
    return old_facts(service,task_id,task_id)


def wait_completed(service,task_id,scope):
    from clock_contract import read_clock
    while True:
        host_path=service.directory/'session-host/state.json'
        host=json.loads(host_path.read_bytes()) if host_path.exists() else {}
        if host.get('task_id')==task_id and host.get('owner_released') is True:
            return completed(service,task_id)
        now=read_clock();end=scope['expires']
        if any(now.get(k)!=end.get(k) for k in ('host_id','boot_id','domain_id','unit')):
            raise ValueError('batch_scope_clock_changed')
        if now['now_ms']>=end['now_ms']:raise ValueError('batch_owner_not_released_before_scope_expiry')
        time.sleep(1)


def available(service,task_id):
    budget=service.family_budget(task_id);total=budget['total'];remaining=budget['remaining']
    if total['refills']>3 or any(total[k] for k in ('quartz','command_spells','close','launch','retreats')):
        raise ValueError('batch_outside_authorized_blue_three_resources')
    if any(remaining[k]<=0 for k in ('max_inputs','timeout_ms','entries')):
        raise ValueError('batch_remaining_budget_exhausted')
    return budget


def prepare_existing(service,task_id,request_id,authorization_ref,install,instance,out,initial_scene='support_list'):
    from clock_contract import read_clock
    from run_basic_demo01 import execution_scope
    from task_bootstrap import scope_template,validate_scope,write
    with service.registry.connect() as db:row=service._row(db,task_id)
    bridge=service._bridge(task_id)
    with bridge.store.connect() as db:state=bridge.store.state(db)
    if row.get('startup') or row.get('owner_launch_claimed') or state.get('owned_runtime'):
        raise ValueError('batch_existing_task_already_started')
    if initial_scene not in ('support_list','battle_result','team_confirmation'):raise ValueError('batch_initial_scene_unsupported')
    if initial_scene=='battle_result':
        from settlement_navigation01 import completed_parent
        completed_parent(service,task_id,state)
    budget=available(service,task_id);remaining=budget['remaining'];plan=state['handoff']['plan']
    now=read_clock();end=dict(now,now_ms=now['now_ms']+min(600000,remaining['timeout_ms']))
    policy=state.get('support_policy06')
    if policy:
        status=service.support_policy_status(task_id,now)
        if status['borrow_blocked'] or policy['mode']!='strict' or policy['overrides']:
            raise ValueError('batch_existing_strict_policy_unusable:'+str(status['invalidation_reason']))
        end['now_ms']=min(end['now_ms'],policy['expires']['now_ms'])
    else:
        policy=service.select_support_policy(task_id,request_id+'-strict','strict',dict(kind='current_user_choice',
            text='严格好友莉莉丝405900 Lv120 NP5 技能10/10/10；午茶9403520满破在同一任意礼装槽',
            reference=authorization_ref,run_generation=row['run_generation']),{},now,end)
    normal=service.authorize_normal_quest_entry(task_id,request_id+'-entry',1,'01',authorization_ref)
    local=execution_scope(plan,policy,normal,remaining);local['trial']['initial_scene']=initial_scene
    # This family's scope is separate from the single-demo search limits.
    trial=local['trial'];trial['max_inputs']=min(100,remaining['max_inputs'])
    leaves=trial['leaf_limits'];leaves['support_scroll']=trial['max_inputs']
    refreshes=min(remaining['support_refreshes'],trial['max_inputs']//2)
    for role in ('refresh_support','confirm_support_refresh'):
        if refreshes:leaves[role]=refreshes
        else:leaves.pop(role,None)
    if initial_scene=='battle_result':
        local['trial']['leaf_limits'].update(settlement_next=3,decline_friend_request=1,repeat_quest=1)
    apples=min(3,remaining['refills'])
    if apples:
        local['entry']['allow_apples']=True
        apple_policy=dict(item_id=104,max_count=apples)
        if state.get('entry_session_path'):
            entry=json.loads((Path(state['entry_session_path'])/'state.json').read_bytes())
            if entry.get('apple_refill_policy') is not None:
                apple_policy=entry['apple_refill_policy']
        local['trial']['apple_refill']=apple_policy
        local['trial']['costs']['refills']=apples
        local['trial']['leaf_limits'].update(ap_refill_scroll=1,select_apple=apples,confirm_apple=apples)
    amendments=budget['ap_amendments'];local['ap_amendment_id']=amendments[-1]['id'] if amendments else None
    scope=scope_template(service,task_id)
    scope.update(operator='01',user_authorization_ref=authorization_ref,permission='supervised_t1_local',
        issued=now,expires=end,max_frames=2000,local_execution=local,
        device_config=dict(install=install,instance=instance,command_timeout_seconds=5,
            binding_query='bundled_host_vm_v1',capture_encoding='mumu_native_rgba_v1'),
        runtime_event=dict(event_id=request_id+'-entry',kind='entry_navigation',action_refs=[],turn_id=None,
            entities={},layout_id='alice-t1-jp-16x9-v1',scene=initial_scene,
            identity_generation=state['party_generation'],party_generation=state['party_generation'],
            card_generation=state['card_generation'],collector_generation=0))
    validate_scope(service,task_id,scope,now)
    out=Path(out);write(out/'scope.json',scope);write(out/'budget-before.json',budget)
    return scope


def next_generation(service,task_id,request_id):
    completed(service,task_id);available(service,task_id)
    with service.registry.connect() as db:row=service._row(db,task_id)
    b=row['binding']
    return service.start_t1_trial(b['saved_path'],b['scope'],b,request_id,row['frozen_budget'],
        mode=row['mode'],run_generation=row['run_generation']+1,previous_task_id=task_id)


def run(service,existing_task,rounds,request_id,authorization_ref,install,instance,out,*,initial_scene='support_list'):
    from task_bootstrap import request_owner,write
    if type(rounds) is not int or not 1<=rounds<=10:raise ValueError('explicit_round_count_1_to_10_required')
    task_id=existing_task;completed_rounds=[];out=Path(out)
    for index in range(rounds):
        folder=out/('round-'+str(index+1));folder.mkdir(parents=True,exist_ok=False)
        scope=prepare_existing(service,task_id,request_id+'-'+str(index+1),authorization_ref,
            install,instance,folder,initial_scene)
        launched=request_owner(service,task_id,folder/'scope.json');write(folder/'launch.json',launched)
        if launched['status']!='launcher_requested':raise ValueError('batch_owner_not_started:'+str(launched))
        wait_completed(service,task_id,scope)
        proof=completed(service,task_id);completed_rounds.append(proof);write(folder/'completed.json',proof)
        if index+1<rounds:
            task=next_generation(service,task_id,request_id+'-next-'+str(index+1))
            task_id=task['task_id'];initial_scene='battle_result';write(folder/'next-task.json',task)
    return dict(status='requested_rounds_completed',completed_rounds=completed_rounds)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',default=str(ROOT/'dev/codex_bridge/runs/tasks'));p.add_argument('--existing-task',required=True)
    p.add_argument('--rounds',type=int,required=True);p.add_argument('--initial-scene',choices=('support_list','battle_result','team_confirmation'),default='support_list')
    p.add_argument('--output',type=Path,required=True);p.add_argument('--execute',action='store_true')
    p.add_argument('--request-id');p.add_argument('--authorization-ref');p.add_argument('--install');p.add_argument('--instance',type=int)
    args=p.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    draft=dict(status='draft_no_tasks_or_owner_created',existing_task=args.existing_task,rounds=args.rounds,
        initial_scene=args.initial_scene,same_family_only=True,requires_committed_settlement_and_released_owner=True,
        resources='existing shared family budget; blue item104 at most3 total; other replenishment0',
        actual_repeat_and_AP_visual_validation_still_required=True)
    (out/'draft.json').write_text(json.dumps(draft,ensure_ascii=False,indent=2),encoding='utf8')
    if not args.execute:print(json.dumps(draft,ensure_ascii=False));return
    if any(v is None or v=='' for v in (args.request_id,args.authorization_ref,args.install,args.instance)):
        p.error('--execute requires request-id, authorization-ref, install and instance')
    from task_service import TaskService
    service=TaskService(args.root)
    result=run(service,args.existing_task,args.rounds,args.request_id,args.authorization_ref,args.install,args.instance,out,initial_scene=args.initial_scene)
    (out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
