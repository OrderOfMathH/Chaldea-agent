"""Bounded real Codex CLI read-only MCP smoke, with per-run config and raw events.

Uses the user's existing CLI authentication without opening credential files.
No global MCP config is modified. No execution or STOP tool is exposed to this run.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from core import Bridge
from fake import fixture
from schemas import export,SMOKE
from jsonschema import validate


def run(directory):
    directory=Path(directory).resolve(); directory.mkdir(parents=True,exist_ok=False)
    export(); base=Path(__file__).parent.resolve()
    b=Bridge(directory/'session'); b.initialize()
    with b.store.connect() as db:s=b.store.state(db)
    b.ingest_fake_observation(fixture(s))
    cli=shutil.which('codex')
    if not cli: raise RuntimeError('codex CLI not found')
    names=['get_capabilities','get_state','preview_next_step']
    toml=lambda x:json.dumps(x,ensure_ascii=False)
    config='mcp_servers.chaldea_bridge06={command='+toml(sys.executable.replace('\\','/'))+',args='+toml(
        [str(base/'server.py').replace('\\','/'),'--session',str(directory/'session').replace('\\','/'),
         '--audit-file',str(directory/'server-discovery.jsonl').replace('\\','/')])+',enabled_tools='+toml(names)+',startup_timeout_sec=30,tool_timeout_sec=20,required=true}'
    prompt=('This is an explicitly authorized read-only MCP connectivity acceptance test. '
        'Call the chaldea_bridge06 tools get_capabilities, get_state and preview_next_step exactly once each. '
        'Do not use shell, browser, other tools, files or game actions. Do not modify anything. '
        'Return the requested JSON from the actual tool responses. State is synthetic and may be stale; '
        'a stale-frame blocker is an expected correct response, not an error. Do not claim real MuMu observation. '
        'Set each called flag true only if that tool actually returned successfully. '
        'Use observation_kind synthetic_test_double if the state labels it synthetic. '
        'Briefly report the next-step blocker, if any.')
    args=[cli,'exec','--ignore-user-config','--skip-git-repo-check','--ephemeral','--sandbox','read-only',
          '-c',config,'-c','features.shell_tool=false','-c','features.apps=false',
          '-c','features.browser_use=false','-c','features.computer_use=false',
          '--json','--output-schema',str(base/'schemas/codex-smoke.schema.json'),
          '-o',str(directory/'answer.json'),'-']
    (directory/'invocation.json').write_text(json.dumps(dict(args=args,prompt=prompt),ensure_ascii=False,indent=2),encoding='utf-8')
    timed_out=False; start=time.monotonic()
    with (directory/'events.jsonl').open('w',encoding='utf-8') as stdout,(directory/'stderr.txt').open('w',encoding='utf-8') as stderr:
        try:
            proc=subprocess.run(args,input=prompt,text=True,encoding='utf-8',stdout=stdout,stderr=stderr,
                 cwd=str(directory),env=dict(os.environ,PYTHONIOENCODING='utf-8',PYTHONUTF8='1'),timeout=180)
            code=proc.returncode
        except subprocess.TimeoutExpired:
            timed_out=True;code=None
    events=[]
    for line in (directory/'events.jsonl').read_text(encoding='utf-8').splitlines():
        try: events.append(json.loads(line))
        except json.JSONDecodeError: pass
    calls=[e['item'] for e in events if e.get('type')=='item.completed' and e.get('item',{}).get('type')=='mcp_tool_call']
    successful=[c.get('tool') for c in calls if c.get('status')=='completed' and not c.get('error')]
    answer=None
    if (directory/'answer.json').exists():
        answer=json.loads((directory/'answer.json').read_text(encoding='utf-8'));validate(answer,SMOKE)
    discovery=[json.loads(line) for line in (directory/'server-discovery.jsonl').read_text(encoding='utf-8').splitlines()] if (directory/'server-discovery.jsonl').exists() else []
    discovered=any(all(n in row['tools'] for n in names) for row in discovery)
    passed=(code==0 and discovered and all(n in successful for n in names) and answer is not None and
            all(answer[k] for k in ('capabilities_called','state_called','preview_called')) and
            answer['device_dispatch'] is False and answer['plan_sha256']==s['plan_sha256'])
    result=dict(codex_actual_connection=passed,scope='real Codex CLI read-only calls; synthetic state only',
                protocol_client_is_not_codex=True,exit_code=code,timed_out=timed_out,
                elapsed_seconds=round(time.monotonic()-start,3),successful_tools=successful,
                tools_list_observed=discovered,answer=answer,game_actions=0,global_config_modified=False,
                code_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in base.glob('*.py')})
    (directory/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args()
    r=run(a.output);print(json.dumps(r,ensure_ascii=False,indent=2));sys.exit(0 if r['codex_actual_connection'] else 1)
