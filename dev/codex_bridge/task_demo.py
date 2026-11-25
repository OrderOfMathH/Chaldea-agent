"""Reproducible editor -> production blockers -> MCP; explicit synthetic local trace.

No paid model/device/capture. Uses 01's existing test harness for offline evidence.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters,stdio_client
from task_service import TaskService
from task_model_host import run_checkpoint
from legacy import ROOT,PLAN,digest
from protocol_smoke import data
from test_execution_plan import sample_plan,scope_for,GeneralHarness
from test_execution_native import Clock,Raw
from execution_native import NativeStepRunner,OwnedBBCTransport


def save(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


async def run(directory):
    folder=Path(directory).resolve();folder.mkdir(parents=True,exist_ok=False)
    task_root=folder/'service';s=TaskService(task_root);env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf-8',CHALDEA_TASK_ROOT=str(task_root))
    sources=[PLAN,ROOT/'dev/fgo_automata/plans/offline-graphics-demo.json'];reports=[]
    for n,source in enumerate(sources):
        reportdir=folder/('editor-'+str(n))
        plan=json.loads(source.read_text(encoding='utf-8-sig'));scope=plan.get('execution_scope') or dict(first_turn=1,last_turn=len(plan['turns']))
        proc=subprocess.run([sys.executable,str(ROOT/'dev/fgo_automata/editor_service.py'),'--saved',str(source),
            '--first',str(scope['first_turn']),'--last',str(scope['last_turn']),'--directory',str(reportdir),
            '--intent','request_start'],env=env,capture_output=True,timeout=25)
        if proc.returncode:raise RuntimeError(proc.stderr.decode('utf-8',errors='replace'))
        report=json.loads((reportdir/'preflight.json').read_text(encoding='utf-8'));reports.append(report)
        assert report['task_id'] and report['status']=='blocked' and not report['task_created']
        assert 'TaskService.start_task' in report['actual_calls']
    task_id=reports[-1]['task_id'];transcript=[]
    params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name('task_server.py')),'--root',str(task_root)],env=env)
    with (folder/'mcp-stderr.txt').open('w',encoding='utf-8') as err:
        async with stdio_client(params,errlog=err) as (read,write):
            async with ClientSession(read,write,read_timeout_seconds=20) as c:
                init=await c.initialize();names=[t.name for t in (await c.list_tools()).tools]
                assert len(names)==7 and 'start_task' not in names
                for method,args in [('get_task_status',dict(task_id=task_id)),('get_task_events',dict(task_id=task_id)),
                    ('pause_at_boundary',dict(task_id=task_id)),('reconcile_task',dict(task_id=task_id)),('stop_task',dict(task_id=task_id))]:
                    result=data(await c.call_tool(method,args));transcript.append(dict(tool=method,result=result))
                assert data(await c.call_tool('get_task_status',dict(task_id=task_id)))['status']=='stopped'
    save(folder/'mcp-transcript.json',transcript)
    # Explicit offline task: same service, same 01 state. No fallback from above requests.
    clock=Clock();offline=TaskService(task_root,clock=clock);p=sample_plan();saved=folder/'synthetic-plan.json';save(saved,p)
    scope=scope_for(p);check=offline.preflight(saved,scope);t=offline.start_task(saved,scope,check['binding'],'explicit-offline',device_id='offline:demo',mode='offline')
    h=GeneralHarness.__new__(GeneralHarness);h.plan=p;h.clock=clock;h.b=offline._bridge(t['task_id']);h.raw=Raw(clock);h.cancel=threading.Event()
    h.runner=NativeStepRunner(h.b,OwnedBBCTransport(h.raw,lambda:True,h.cancel,[2560,1440],synthetic=True))
    h.b.ingest_fake_observation(h.observation());h.card_snapshot();trajectory=[]
    checkpoint=offline.open_checkpoint(t['task_id'])
    model=run_checkpoint(offline,t['task_id'],'synthetic_process',timeout=5)
    assert model['status']=='completed',model
    for _ in range(4):
        op=offline.queue_local_next(t['task_id'])
        while op['status']!='returned':op=h.runner.advance(h.frame(op))
        h.runner.confirm_effect(op['operation_id'],h.effect(op));trajectory.append(offline.task_status(t['task_id']))
        state=h.state()
        if state['phase']=='succeeded':break
        if state['phase']=='awaiting_turn_observation':h.next_turn()
        else:h.card_snapshot()
    final=offline.task_status(t['task_id']);assert final['status']=='completed' and final['game_actions']==0
    save(folder/'synthetic-trajectory.json',trajectory);save(folder/'synthetic-model.json',model)
    save(folder/'synthetic-raw-calls.json',h.raw.calls);save(folder/'final-task.json',final)
    result=dict(schema_version='automata-task-demo-result-1',editor_source_count=2,production_requests_blocked=2,
        protocol_version=init.protocol_version,mcp_tools=names,sdk_protocol_passed=True,
        synthetic_completed=True,synthetic_task_id=t['task_id'],synthetic_checkpoint=checkpoint['checkpoint_id'],
        synthetic_operation_count=len(trajectory),synthetic_raw_calls=len(h.raw.calls),
        actual_model_calls=0,real_game_actions=0,new_realtime_frames=0,bbc_contacted=False)
    save(folder/'result.json',result);return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args()
    print(json.dumps(asyncio.run(run(a.output)),ensure_ascii=False,indent=2))
