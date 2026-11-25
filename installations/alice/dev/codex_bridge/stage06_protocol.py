"""SDK-only task protocol probe, run in the existing MCP environment."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters,stdio_client
from protocol_smoke import data


async def run(root,task_id,out,session_host=False):
    out=Path(out);transcript=[];env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
    args=[str(Path(__file__).with_name('task_server.py')),'--root',str(root)]+(['--session-host'] if session_host else [])
    params=StdioServerParameters(command=sys.executable,args=args,env=env)
    with (out/'mcp-stderr.txt').open('w',encoding='utf-8') as err:
        async with stdio_client(params,errlog=err) as (read,write):
            async with ClientSession(read,write,read_timeout_seconds=20) as client:
                init=await client.initialize();names=[t.name for t in (await client.list_tools()).tools]
                assert len(names)==7 and 'capture' not in names and 'start_task' not in names
                for tool,args in [('get_task_capabilities',{}),('get_task_status',dict(task_id=task_id)),
                    ('get_task_events',dict(task_id=task_id,limit=1)),('reconcile_task',dict(task_id=task_id)),
                    ('pause_at_boundary',dict(task_id=task_id)),('stop_task',dict(task_id=task_id))]:
                    transcript.append(dict(tool=tool,result=data(await client.call_tool(tool,args))))
                status=data(await client.call_tool('get_task_status',dict(task_id=task_id)));assert status['stop_latched']
    (out/'protocol-transcript.json').write_text(json.dumps(transcript,ensure_ascii=False,indent=2),encoding='utf-8')
    result=dict(protocol_passed=True,protocol_version=init.protocol_version,tools=names)
    (out/'protocol-result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--task-id',required=True);p.add_argument('--output',required=True);p.add_argument('--session-host',action='store_true');a=p.parse_args()
    asyncio.run(run(a.root,a.task_id,a.output,a.session_host))
