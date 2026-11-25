"""01/02/03 real API replay; explicit injected devices/process substitute only.

Creates no real DeviceSession connection. The fixture owns its fake session;
06 accepts its existing 01 handle and never calls capture/lifecycle methods.
"""
import argparse
import asyncio
import hashlib
import json
import os
import subprocess
from pathlib import Path
import sys
from test_stage05_adapter import AdapterTests
from task_model_host import run_checkpoint
from legacy import ROOT


def save(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def case_at(path):
    c=AdapterTests('test_adapter_full_binding_gate_and_revalidation_no_advance');c.setUp()
    path.mkdir(parents=True);c.root=path;c.config['install']=str(path)
    (path/'nx_main').mkdir()
    for name in ('adb.exe','MuMuManager.exe'):(path/'nx_main'/name).touch()  # Never executed placeholders.
    return c


async def run(output):
    out=Path(output).resolve();out.mkdir(parents=True,exist_ok=False)
    case=case_at(out/'six-checks')
    try:
        result,_=case.attack_case(False);cp=case.service.open_checkpoint(case.task_id,result_key=result['checkpoint_key'])
        before=len(case.fake.calls);model=run_checkpoint(case.service,case.task_id,'synthetic_process',timeout=5)
        assert model['status']=='completed',model
        assert case.state()['cursor']==0 and len(case.fake.calls)==before
        save(out/'six-required.json',dict(result=result,checkpoint=cp,model=model,state=case.state(),
            calls_from_06=0,fixture_commands=len(case.fake.calls)))
    finally:case.doCleanups()
    case=case_at(out/'media')
    try:
        case.build();base=ROOT/'dev/fgo_automata/evidence'
        paths=[base/'fsr_recognition03_gaps_20261028/m5-final-01/v3-candidates.json',
               base/'fsr_recognition03_20261028/run-04/replay-events.json']
        new=json.loads(paths[0].read_text(encoding='utf-8'));old_events=json.loads(paths[1].read_text(encoding='utf-8'))
        old=[e['v3_candidate'] for e in old_events if e.get('v3_candidate')]+[f['v3_candidate'] for e in old_events for f in e['frame_results'] if f.get('v3_candidate')]
        assert len(new)==106 and len(old)==20
        source_hashes={str(p.relative_to(ROOT)):sha(p) for p in paths};rows=[]
        for origin,packets in [('m5',new),('run04',old)]:
            for packet in packets:
                rid=packet.get('formal_result',packet.get('result',{})).get('rule_id','rule')
                rows.append(dict(origin=origin,rule_id=rid,evidence=packet['evidence']))
        before=len(case.fake.calls)
        reply=case.service.stage05_call(case.task_id,'ingest_result_candidates',request_id='historical-media',candidates=rows)
        assert reply['status']=='returned' and reply['result']['outcome']=='unknown'
        assert len(case.fake.calls)==before and case.state()['cursor']==0
        assert all(sha(ROOT/p)==h for p,h in source_hashes.items())
        save(out/'historical-candidates.json',dict(new=106,old=20,source_sha256=source_hashes,reply=reply,context_patched=False))
        # Current fixture candidate gets an explicit checkpoint with only pause/stop.
        result=case.evaluate('candidate');cp=case.service.open_checkpoint(case.task_id,result_key=result['checkpoint_key'])
        assert cp['allowed_choices']==['pause','stop'];save(out/'unknown-checkpoint.json',cp)
        env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
        probe=subprocess.run([str(Path(__file__).parent/'.venv/Scripts/python.exe'),str(Path(__file__).with_name('stage06_protocol.py')),
            '--root',str(case.service.directory),'--task-id',case.task_id,'--output',str(out)],env=env,capture_output=True,timeout=45)
        if probe.returncode:raise RuntimeError(probe.stderr.decode('utf-8',errors='replace'))
        protocol=json.loads((out/'protocol-result.json').read_text(encoding='utf-8'))
        assert len(case.fake.calls)==before and case.state()['cursor']==0
        save(out/'final-state.json',case.state())
    finally:case.doCleanups()
    result=dict(**protocol,
        historical_new=106,historical_old=20,historical_outcome='unknown',context_patched=False,
        six_required_offline='pass_no_cursor_advance',model_substitute='synthetic_process',
        actual_model_calls=0,real_device_connections=0,real_captures=0,real_game_inputs=0,real_close_launch=0,
        commands_from_06_adapter=0,production_accepted=False)
    save(out/'result.json',result);return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args()
    print(json.dumps(asyncio.run(run(a.output)),ensure_ascii=False,indent=2))
