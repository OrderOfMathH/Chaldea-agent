"""Local JSON task API. Models never supply filesystem, command or device paths."""
import argparse
import json
import os
from pathlib import Path
from task_service import TaskService, DEFAULT_ROOT, independent_stop


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',default=os.environ.get('CHALDEA_TASK_ROOT') or str(DEFAULT_ROOT));p.add_argument('--output')
    sub=p.add_subparsers(dest='command',required=True)
    independent=('s0-observation','s1-support')
    for verb in ('preflight','start','review','trial',*independent):
        q=sub.add_parser(verb);q.add_argument('--saved',required=True);q.add_argument('--first',type=int,required=True)
        q.add_argument('--last',type=int,required=True)
        if verb not in independent:q.add_argument('--device-id')
        if verb!='preflight':
            q.add_argument('--expected',required=True);q.add_argument('--request-id',required=True)
        if verb in ('trial',*independent):q.add_argument('--budget',required=True)
        if verb in independent:
            q.add_argument('--authorization-ref',required=True)
            q.add_argument('--instance',type=int,required=True)
            q.add_argument('--created-timestamp',type=int,required=True)
        if verb=='trial':
            q.add_argument('--run-generation',type=int,default=0);q.add_argument('--previous-task-id')
        if verb=='start':
            q.add_argument('--mode',choices=['production','offline'],default='production')
    q=sub.add_parser('s1-inspect');q.add_argument('--request-id',required=True)
    for verb in ('status','pause','stop','reconcile','events','checkpoint','release-offline'):
        q=sub.add_parser(verb);q.add_argument('--task-id',required=True)
        if verb=='events':q.add_argument('--after',type=int,default=0)
    q=sub.add_parser('model');q.add_argument('--task-id',required=True)
    q.add_argument('--provider',choices=['codex','synthetic_process'],required=True);q.add_argument('--grant')
    q.add_argument('--timeout',type=float,default=60)
    for name in ('deployment','owner-template','owner-check','launch-owner'):
        q=sub.add_parser(name);q.add_argument('--task-id',required=name!='deployment')
        if name in ('launch-owner','owner-check'):q.add_argument('--scope',required=True)
    sub.add_parser('capabilities');sub.add_parser('list');a=p.parse_args()
    try:
        if a.command=='stop':result=independent_stop(a.root,a.task_id)
        else:
            if a.command in independent:
                from registration import operator_s0_time_source
                s=TaskService(a.root,s0_time_source=operator_s0_time_source(a.root))
            else:
                s=TaskService(a.root)
            if a.command=='s1-inspect':result=s.inspect_s1_support(a.request_id)
            elif a.command in ('preflight','start','review','trial',*independent):
                from turn_plan import load_plan
                from legacy import digest
                scope=dict(first_turn=a.first,last_turn=a.last,plan_sha256=digest(load_plan(a.saved)))
                if a.command=='preflight':result=s.preflight(a.saved,scope,device_id=a.device_id)
                else:
                    expected=json.loads(Path(a.expected).read_text(encoding='utf-8'))
                    if a.command=='review':result=s.start_result_review(a.saved,scope,expected.get('binding',expected),a.request_id)
                    elif a.command in independent:
                        start=s.start_s0_observation if a.command=='s0-observation' else s.start_s1_support
                        result=start(a.saved,scope,expected.get('binding',expected),a.request_id,
                            a.authorization_ref,dict(instance=str(a.instance),created_timestamp=a.created_timestamp),
                            json.loads(Path(a.budget).read_text(encoding='utf-8')))
                    elif a.command=='trial':result=s.start_t1_trial(a.saved,scope,expected.get('binding',expected),a.request_id,
                        json.loads(Path(a.budget).read_text(encoding='utf-8')),run_generation=a.run_generation,previous_task_id=a.previous_task_id)
                    else:result=s.start_task(a.saved,scope,expected.get('binding',expected),a.request_id,a.device_id,mode=a.mode)
            elif a.command=='status':
                from task_bootstrap import diagnostics
                result=s.task_status(a.task_id);result['deployment']=diagnostics(a.root,a.task_id,result)
            elif a.command in ('deployment','owner-template','owner-check','launch-owner'):
                from task_bootstrap import diagnostics,scope_template,request_owner,check_owner_scope
                if a.command=='deployment':result=diagnostics(a.root,a.task_id)
                elif a.command=='owner-template':result=scope_template(s,a.task_id)
                elif a.command=='owner-check':result=check_owner_scope(s,a.task_id,a.scope)
                else:result=request_owner(s,a.task_id,a.scope)
            elif a.command=='pause':result=s.pause_at_boundary(a.task_id)
            elif a.command=='reconcile':result=s.reconcile(a.task_id)
            elif a.command=='events':result=s.events(a.task_id,a.after)
            elif a.command=='checkpoint':result=s.open_checkpoint(a.task_id)
            elif a.command=='release-offline':result=s.release_offline_reservation(a.task_id)
            elif a.command=='model':
                from task_model_host import run_checkpoint
                grant=json.loads(Path(a.grant).read_text(encoding='utf-8')) if a.grant else None
                result=run_checkpoint(s,a.task_id,a.provider,grant,a.timeout)
            elif a.command=='list':result=s.list_tasks()
            else:result=s.capabilities()
    except Exception as exc:result=dict(status='service_error',error=str(exc),device_dispatch=False)
    raw=json.dumps(result,ensure_ascii=False,indent=2)
    if a.output:Path(a.output).write_text(raw,encoding='utf-8')
    print(raw)


if __name__=='__main__':main()
