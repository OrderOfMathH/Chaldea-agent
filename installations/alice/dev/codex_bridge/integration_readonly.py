"""03 archived originals -> CLI -> real MCP SDK -> shared state/blockers.

No model call, fake action loop, collector, BBC host or game input. Historical
packets are kept historical; nothing fabricates a monotonic capture receipt.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters,stdio_client
from core import Bridge
from legacy import ROOT,PLAN,FILE_SHA256
from protocol_smoke import data


def save(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


async def run(directory):
    directory=Path(directory).resolve();directory.mkdir(parents=True,exist_ok=False)
    base=ROOT/'dev/fgo_automata/evidence/vision03_20261024'
    inputs=sorted(base.glob('card-candidates-*.json'))+sorted(base.glob('support*-candidates.json'))
    assert len(inputs)==7,inputs
    session=directory/'session';b=Bridge(session);b.initialize();cases=[]
    env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
    for source in inputs:
        p=subprocess.run([sys.executable,str(Path(__file__).parent/'bridge.py'),'--session',str(session),
            '--candidate-file',str(source),'candidates'],capture_output=True,text=True,encoding='utf-8',env=env,timeout=20)
        if p.returncode:raise RuntimeError(p.stdout+p.stderr)
        result=json.loads(p.stdout);assert result['original_frame_hash_matches'] and result['clock'] is None
        assert not result['live_observation'] and not result['verified_for_execution']
        save(directory/source.name,result)
        cases.append(dict(source=str(source.relative_to(ROOT)),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            frame=result['original_frame'],status=result['status'],blockers=result['blockers'],
            field_status={k:v['status'] for k,v in result['fields'].items()}))
    transcript=[]
    params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).parent/'server.py'),
        '--session',str(session),'--candidate-file',str(inputs[0])],env=env)
    with (directory/'server-stderr.txt').open('w',encoding='utf-8') as err:
        async with stdio_client(params,errlog=err) as (read,write):
            async with ClientSession(read,write,read_timeout_seconds=20) as client:
                init=await client.initialize();listed=await client.list_tools();names=[t.name for t in listed.tools]
                assert 'read_candidates' in names and 'execute_next_step' not in names
                for method in ('read_candidates','get_state','preview_next_step','get_events'):
                    value=data(await client.call_tool(method,{}));transcript.append(dict(tool=method,result=value))
                state=transcript[1]['result'];preview=transcript[2]['result']
                assert state['observation'] is None and state['cursor']==0 and state['fake_dispatches']==0 and state['game_actions']==0
                assert state['candidate_observation']['original_context']['session_id']=='OFFLINE'
                assert not preview['allowed_actions'] and 'historical_capture_clock_missing' in preview['candidate_blockers']
                assert data(await client.call_tool('stop_session',{}))['status']=='stop_latched'
                assert data(await client.call_tool('get_state',{}))['phase']=='stopped'
    save(directory/'cases.json',cases);save(directory/'sdk-transcript.json',transcript)
    assert hashlib.sha256(PLAN.read_bytes()).hexdigest()==FILE_SHA256
    result=dict(scope='03 actual archived packet/original bytes -> CLI -> SDK -> shared state and blocked preview',
        archived_packets_checked=len(cases),archived_original_frame_hashes_checked=len(cases),sdk_protocol_passed=True,
        protocol_version=init.protocol_version,tools=names,actual_codex_called=False,
        new_realtime_original_frame_acquired=False,collector_started=False,bbc_host_contacted=False,
        production_visual_acceptance_added=False,fake_dispatches=0,game_actions=0,plan_file_sha256=FILE_SHA256)
    save(directory/'result.json',result);return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True)
    print(json.dumps(asyncio.run(run(parser.parse_args().output)),ensure_ascii=False,indent=2))
