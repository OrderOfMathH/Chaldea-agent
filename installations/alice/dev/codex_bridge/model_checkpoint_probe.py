"""Game-independent checkpoint test. Default PREPARES only, never calls a model.

Existing CLI authentication is reused; no API key reading/storage requirement.
The task contains no runtime owner, no observation and no executable choice.
"""
import argparse
import json
from pathlib import Path
import uuid
from task_service import TaskService,DEFAULT_ROOT
from task_model_host import run_checkpoint
from legacy import ROOT,digest
from turn_plan import load_plan
from store import encode


def prepare(root,plan_path):
    service=TaskService(root);plan=load_plan(plan_path)
    scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(plan));pre=service.executor.preflight(plan_path,scope)
    budget=dict(max_inputs=1,close=0,launch=0,entries=0,retreats=0,support_refreshes=0,ap=0,refills=0,quartz=0,command_spells=0,timeout_ms=600000)
    task=service.start_t1_trial(plan_path,scope,pre['binding'],'model-probe-'+uuid.uuid4().hex,budget,mode='offline_t1')
    if task['stop_latched'] or task['pause_requested']:raise ValueError('existing_probe_requires_reconciliation')
    cp=service.open_checkpoint(task['task_id'],'model_only_no_game')
    with service.registry.transaction() as db:
        t=service._row(db,task['task_id']);t['checkpoint']['allowed_choices']=['pause','stop']
        t['checkpoint']['feedback'].update(context_kind='offline_model_probe',runtime_context=None,
            observation=None,plan_is_expectation_only=True,game_execution_permitted=False)
        service._save(db,t);cp=t['checkpoint']
    return service,dict(status='prepared_only',task_id=task['task_id'],checkpoint=cp,
        grant_template=dict(task_id=task['task_id'],checkpoint_id=cp['checkpoint_id'],plan_sha256=plan and digest(plan),
            allow_model_call=False,expires_at=None),
        actual_model_call=False,device_owner=None,game_actions=0,model_called=False)


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',default=str(DEFAULT_ROOT/'model-probe'))
    p.add_argument('--plan',default=str(ROOT/'dev/fgo_automata/plans/alice-max-t1-independent-test-20261029.json'))
    p.add_argument('--output',required=True);p.add_argument('--execute',action='store_true')
    p.add_argument('--provider',choices=['codex','synthetic_process']);p.add_argument('--grant');a=p.parse_args()
    service,result=prepare(a.root,a.plan)
    if a.execute:
        if not a.provider:raise ValueError('explicit_provider_required')
        grant=json.loads(Path(a.grant).read_text(encoding='utf-8')) if a.grant else None
        result['invocation']=run_checkpoint(service,result['task_id'],a.provider,grant,timeout=60)
        result['status']='invocation_recorded';result['actual_model_call']=result['invocation']['actual_model_call']
        result['model_called']=result['actual_model_call']
        result['model_substitute_called']=a.provider=='synthetic_process'
    Path(a.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(status=result['status'],task_id=result['task_id'],actual_model_call=result['actual_model_call'],game_actions=0),ensure_ascii=False))


if __name__=='__main__':main()
