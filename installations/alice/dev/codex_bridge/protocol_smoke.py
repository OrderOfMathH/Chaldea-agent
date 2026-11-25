"""Actual SDK client -> spawned STDIO server; separate from Codex acceptance."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters,stdio_client
from core import Bridge
from fake import FakeExecutor,fixture,make_decision


def data(result):
    if result.is_error: raise RuntimeError(result.model_dump(mode='json',by_alias=True))
    if result.structured_content is not None: return result.structured_content
    return json.loads(next(c.text for c in result.content if c.type=='text'))


async def run(directory):
    directory=Path(directory).resolve(); directory.mkdir(parents=True,exist_ok=False)
    session=directory/'session'; b=Bridge(session); b.initialize()
    with b.store.connect() as db: s=b.store.state(db)
    b.ingest_fake_observation(fixture(s))
    script=Path(__file__).parent/'server.py'
    env=dict(os.environ,PYTHONIOENCODING='utf-8',PYTHONUTF8='1')
    transcript=[]
    with (directory/'server-stderr.txt').open('w',encoding='utf-8') as err:
        params=StdioServerParameters(command=sys.executable,args=[str(script),'--session',str(session),'--fake-actions'],env=env)
        async with stdio_client(params,errlog=err) as (read,write):
            async with ClientSession(read,write,read_timeout_seconds=20) as client:
                initialized=await client.initialize()
                transcript.append(dict(method='initialize',result=initialized.model_dump(mode='json')))
                listed=await client.list_tools()
                transcript.append(dict(method='tools/list',result=listed.model_dump(mode='json')))
                names={t.name for t in listed.tools}
                assert 'execute_next_step' in names and 'stop_session' in names
                for name in ('get_capabilities','validate_plan','load_plan_snapshot','get_state','observe'):
                    r=data(await client.call_tool(name,{})); transcript.append(dict(method='tools/call',name=name,result=r))
                for _ in range(11):
                    # Fixture publication is local, never supplied by the MCP/model.
                    with b.store.connect() as db:s=b.store.state(db)
                    if b.clock()-s['captured_at']>3:
                        from fake import stamp_observation
                        b.ingest_fake_observation(stamp_observation(s,s['observation']))
                    preview=data(await client.call_tool('preview_next_step',{}))
                    decision=make_decision(preview)
                    op=data(await client.call_tool('execute_next_step',{'decision':decision}))
                    duplicate=data(await client.call_tool('execute_next_step',{'decision':decision}))
                    assert duplicate['operation_id']==op['operation_id']
                    # CLI and MCP use the same persisted core. This is the single fake worker.
                    finished=b.run_pending(FakeExecutor())
                    assert finished['status']=='effect_confirmed',finished
                    observed=data(await client.call_tool('get_operation',{'operation_id':op['operation_id']}))
                    transcript.append(dict(method='tools/call',name='execute_next_step',decision=decision,result=observed))
                state=data(await client.call_tool('get_state',{}))
                assert state['phase']=='succeeded' and state['fake_dispatches']==11 and state['game_actions']==0
                events=data(await client.call_tool('get_events',{'after':0,'limit':100}))
                transcript.append(dict(method='tools/call',name='get_events',result=events))
                for evidence_id in b.get_capabilities()['evidence_ids']:
                    evidence=data(await client.call_tool('get_evidence',{'evidence_id':evidence_id}))
                    transcript.append(dict(method='tools/call',name='get_evidence',result=evidence))
                wrong=await client.call_tool('get_evidence',{'evidence_id':'../../auth.json'})
                assert wrong.is_error
                transcript.append(dict(method='tools/call',name='rejected_path',result=wrong.model_dump(mode='json')))
                stopped=data(await client.call_tool('stop_session',{}))
                assert stopped['status']=='stop_latched'
                assert data(await client.call_tool('get_state',{}))['phase']=='stopped'
    # A separate default server must not expose fake execution to Codex.
    monitor=directory/'existing-publication';monitor.mkdir()
    readonly_session=directory/'readonly-session';rb=Bridge(readonly_session,monitor_directory=monitor);rb.initialize()
    from contract_examples import examples,SAMPLE
    from clock_contract import read_clock
    x=examples();rb.bind_monitor(x['identity']);s=rb.get_state();envelope=x['envelope']
    envelope['binding']={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','phase','state_version','card_generation')}
    envelope['binding']['identity_generation']=s['party_generation']
    (monitor/'synthetic-frame.bin').write_bytes(SAMPLE)
    with (directory/'readonly-stderr.txt').open('w',encoding='utf-8') as err:
        params=StdioServerParameters(command=sys.executable,args=[str(script),'--session',str(readonly_session),
                                     '--monitor-directory',str(monitor)],env=env)
        async with stdio_client(params,errlog=err) as (read,write):
            async with ClientSession(read,write,read_timeout_seconds=20) as client:
                await client.initialize(); listed=await client.list_tools()
                assert 'execute_next_step' not in {t.name for t in listed.tools}
                assert 'bind_monitor' not in {t.name for t in listed.tools}
                # Warm host-clock lookup once, then publish synthetic bytes as an existing producer would.
                data(await client.call_tool('read_monitor',{}))
                clock=read_clock();assert clock['domain_id']
                envelope['clock']={k:clock[k] for k in ('host_id','boot_id','domain_id','source','unit','unix_ms')}
                stamp=clock['now_ms'];envelope['clock'].update(captured_ms=stamp,published_ms=stamp)
                envelope['lifecycle'].update(started_ms=stamp,heartbeat_ms=stamp)
                (monitor/'observation.json').write_text(json.dumps(envelope),encoding='utf-8')
                observed=data(await client.call_tool('read_monitor',{}))
                assert observed['fresh'] and observed['is_new_frame'],observed
                assert observed['verified_observation'] is None and not observed['live_observation']
                assert not data(await client.call_tool('read_monitor',{}))['is_new_frame']
                assert data(await client.call_tool('get_state',{}))['observation'] is None
                assert not data(await client.call_tool('preview_next_step',{}))['allowed_actions']
                transcript.append(dict(method='tools/call',name='read_monitor',result=observed))
                forbidden=await client.call_tool('execute_next_step',{'decision':decision})
                assert forbidden.is_error
                transcript.append(dict(method='tools/list',mode='readonly',tools=[t.name for t in listed.tools]))
    result=dict(protocol_passed=True,codex_actual_connection=False,game_actions=0,
                fake_dispatches=11,protocol_version=initialized.protocol_version,
                checks=['initialize','tools/list','tools/call','shared_state','duplicate_idempotency',
                        'ten_regular_steps_including_swap','T1_success_no_T2','operation_events','allowlisted_evidence',
                        'STOP','readonly_execution_tool_absent','bound_synthetic_publication_read',
                        'shared_monitor_watermark','candidate_does_not_enable_execution','all_evidence_ids_readable'])
    (directory/'transcript.json').write_text(json.dumps(transcript,ensure_ascii=False,indent=2),encoding='utf-8')
    (directory/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--output',required=True); a=p.parse_args()
    print(json.dumps(asyncio.run(run(a.output)),ensure_ascii=False,indent=2))
