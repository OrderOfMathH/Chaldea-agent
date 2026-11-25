"""Compatibility projection for the existing 05 RunPanel service call."""
import json
import os
from pathlib import Path
from legacy import digest
from turn_plan import load_plan
from task_service import TaskService,DEFAULT_ROOT


def review(saved,first,last,directory,intent='preflight',task_root=None,budget=None,launch_scope=None,run_generation=0,previous_task_id=None):
    plan=load_plan(saved);scope=dict(first_turn=first,last_turn=last,plan_sha256=digest(plan))
    service=TaskService(task_root or os.environ.get('CHALDEA_TASK_ROOT') or DEFAULT_ROOT)
    checked=service.preflight(saved,scope)
    from plan_semantics import review as semantic_review
    field_review=semantic_review(plan)
    result=None
    if intent=='request_start' and checked['binding']:
        result=service.start_task(saved,scope,checked['binding'],request_id=Path(directory).resolve().name)
    elif intent=='review_task' and checked['binding']:
        result=service.start_result_review(saved,scope,checked['binding'],Path(directory).resolve().name)
    elif intent=='trial' and checked['binding']:
        if budget is None:raise ValueError('trial_budget_required: 请明确提供当次试验限额，建议不是授权')
        result=service.start_t1_trial(saved,scope,checked['binding'],Path(directory).resolve().name,budget,mode='trial',
            run_generation=run_generation,previous_task_id=previous_task_id)
        from task_bootstrap import request_owner
        try:result['owner_launch']=request_owner(service,result['task_id'],launch_scope)
        except (ValueError,OSError) as exc:
            result['owner_launch']=dict(status='blocked',reason=str(exc),process_started=False)
        if result['owner_launch'].get('status')=='blocked':
            checked['blockers'].append(dict(code='owner_launch_scope_blocked',owner='06 / 当次授权',message=result['owner_launch']['reason']))
    binding=checked['binding'] or dict(saved_path=str(saved),file_sha256=None,plan_sha256=digest(plan),
        plan_id=plan['plan_id'],revision=plan.get('revision'))
    binding=dict(binding,first_turn=first,last_turn=last)
    blockers=checked['blockers']
    for item in blockers:item.setdefault('owner','02 / 01');item.setdefault('message',item['code'])
    report=dict(schema_version='automata-editor-preflight-1',intent=intent,status='blocked',binding=binding,
        actual_calls=checked['actual_calls']+([{'request_start':'TaskService.start_task','review_task':'TaskService.start_result_review','trial':'TaskService.start_t1_trial'}[intent]] if result else []),
        diagnostics=field_review.get('diagnostics',[]),
        capabilities=service.capabilities(),blockers=blockers,preflight=checked,task=result,
        task_id=result['task_id'] if result else None,task_root=str(service.directory),
        request_record_created=bool(result),task_created=bool(result and result.get('task_created')),
        execution_session_created=bool(result and result.get('execution_session_created')),
        model_connected=False,device_dispatch=False,game_actions=0,
        session_directory=str(service.path(result['task_id'])) if result else None)
    if result:report['status']=result.get('status','unknown')
    from task_bootstrap import diagnostics
    report['deployment']=diagnostics(service.directory,report['task_id'],result)
    return report
