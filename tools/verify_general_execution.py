"""Verify general execution delivery artifacts; never imports a device module."""
import ast
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'dev/fgo_automata'
OUT=APP/'evidence/general_execution_20261026'


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))


def main():
    counts={}
    for name,n in [('full-tests.txt',462),('affected-final.txt',72),('bridge-tests.txt',99),('general-tests-final.txt',16)]:
        content=(OUT/name).read_text(encoding='utf-8-sig')
        assert re.search(r'Ran %d tests in [\d.]+s\s+OK\s*$'%n,content),name
        counts[name]=n
    plan=APP/'plans/alice-max-t1-test-1.0.json'
    assert sha(plan)=='d78d065d224f5e471be220a6a82ef05586fab8a840c9cf80461e35b2b4fc3b38'
    replay=read(OUT/'replays/result.json')
    assert replay['real_observations']==replay['game_actions']==0 and not replay['production_dispatch']
    assert replay['two_turn']['touches']==12 and replay['three_turn']['touches']==18
    assert replay['two_turn']['phase']==replay['three_turn']['phase']=='succeeded'
    no=read(OUT/'api/production-start.json');yes=read(OUT/'api/offline-start.json')
    assert no['status']=='unsupported' and no['task_created'] is False
    assert yes['status']=='offline_created' and yes['mode']=='offline_fake_only' and yes['game_actions']==0
    caps=read(APP/'execution_capabilities.json');assert caps['device_dispatch_enabled'] is False
    names=['execution_plan.py','execution_service.py','execution_native.py','execution_pages.py','execution_local.py','execution_reentry.py']
    files=[APP/n for n in names]
    for p in files:ast.parse(p.read_text(encoding='utf-8-sig'),filename=str(p),feature_version=(3,6))
    files.extend([APP/'test_execution_plan.py',APP/'execution_capabilities.json',plan,
                  ROOT/'tools/general_execution.py',ROOT/'tools/replay_general_execution.py',Path(__file__).resolve()])
    docs=[ROOT/'docs/GENERAL_EXECUTION01_2026-10-26.md',OUT/'ACCEPTANCE.md']
    for p in docs:
        for target in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8-sig')):
            if '://' not in target:assert (p.parent/target.split('#')[0]).exists(),target
    files.extend(docs)
    evidence=[p for p in OUT.rglob('*') if p.is_file() and p.name not in ('manifest.json','verification.txt')]
    dependencies=[ROOT/'dev/codex_bridge'/n for n in ('core.py','store.py','fake.py','schemas.py','legacy.py','native_observation.py')]
    def hashes(seq):return {p.relative_to(ROOT).as_posix():sha(p) for p in seq}
    report=dict(date='2026-10-26',evidence_kind='OFFLINE_ONLY',test_counts=counts,
        syntax36_files=len(names),python36_runtime_verified=False,real_observations=0,game_actions=0,
        sources=hashes(files),evidence=hashes(evidence),current_bridge_dependencies=hashes(dependencies))
    (OUT/'manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('sources','evidence','current_bridge_dependencies')}))


if __name__=='__main__':main()
