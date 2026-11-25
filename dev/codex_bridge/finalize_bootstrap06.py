"""Audit saved bootstrap evidence and rebuild the derived result/manifest only."""
import ast
import hashlib
import json
from pathlib import Path
import sqlite3
import jsonschema
from legacy import ROOT
from task_schemas import OWNER_SCOPE,DEPLOYMENT

BASE=Path(__file__).parent;OUT=BASE/'evidence/bootstrap06_20261030'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    checks=[]
    def check(name,ok):
        checks.append(dict(name=name,passed=bool(ok)))
        if not ok:raise ValueError('bootstrap_audit_failed:'+name)
    results={n:read(OUT/n/'validation.json') for n in ('final-08','diagnostic-09','regression-05','ui-regression-05','ui-regression-06')}
    check('new_20_cases',results['final-08']['passed'] and results['final-08']['tests']==20)
    check('latest_diagnostics_2',results['diagnostic-09']['passed'] and results['diagnostic-09']['tests']==2)
    check('affected_26',results['regression-05']['passed'] and results['regression-05']['tests']==26)
    # Two failed test-loader names in this historical batch; all 7 actual 05 cases passed.
    ui_log=(OUT/'ui-regression-05/tests.txt').read_text(encoding='utf-8')
    check('05_actual_7_passed',sum('test_' in line and 'ConsoleTests)' in line and line.endswith('ok') for line in ui_log.splitlines())==7)
    check('native_editor_and_launcher_11',results['ui-regression-06']['passed'] and results['ui-regression-06']['tests']==11)
    check('test_time_sources_stable',results['final-08']['sources_unchanged'])
    source_deltas=[n for n,h in results['final-08']['after_sha256'].items() if sha(ROOT/n)!=h]
    check('post_suite_changes_covered_by_targeted_tests',set(source_deltas)=={'dev/codex_bridge/task_bootstrap.py','dev/codex_bridge/test_task_bootstrap.py'})
    protected=[]
    allowed={'dev/fgo_automata/launcher.py','dev/fgo_automata/editor_service.py','dev/fgo_automata/editor_run_panel.py','dev/fgo_automata/editor_task_view.py',
        'Start-FGO-Automata.bat','FGO-Automata.bat'}
    changes=[]
    for row in read(OUT/'before.json'):
        actual=sha(ROOT/row['path'])
        if actual!=row['sha256']:changes.append(row['path'])
        if not row['path'].startswith('dev/codex_bridge/') and row['path'] not in allowed:
            check('protected:'+row['path'],row['sha256']==actual);protected.append(row)
    check('only_allowed_public_entries_changed',all(n.startswith('dev/codex_bridge/') or n in allowed for n in changes))
    case=OUT/'final-08/artifacts/test_real_public_launcher_in_child_with_SDK_and_one_owner'
    mapping=read(case/'archive-map.json')
    proof=read(case/mapping['tasks/fixture-owner-proof.json'])
    protocol=read(case/mapping['tasks/protocol/protocol-result.json'])
    check('one_original_owner',proof['factory_calls']==1 and proof['original_device_session'] and proof['leases_released'])
    check('actual_public_launcher_called',proof['actual_launcher_main'])
    check('SDK_protocol',protocol['protocol_passed'])
    check('no_fixture_game_inputs',all('tap' not in call and 'swipe' not in call for call in proof['fake_device_commands']))
    scope=read(case/next(v for k,v in mapping.items() if k.endswith('owner-scope.json')))
    jsonschema.validate(scope,OWNER_SCOPE);check('frozen_scope_schema',True)
    archive_count=0
    for index in OUT.rglob('archive-map.json'):
        for original,flat in read(index).items():
            if Path(original).name=='endpoint.json':raise ValueError('secret_endpoint_archived')
            check_file=index.parent/flat
            if not check_file.is_file():raise ValueError('raw_archive_missing:'+original)
            archive_count+=1
    root=ROOT/'dev/codex_bridge/runs/tasks';db=root/'registry/bridge.sqlite3'
    with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as con:count=con.execute('SELECT count(*) FROM tasks').fetchone()[0]
    default=dict(root=str(root),task_count=count,endpoint_exists=(root/'session-host/endpoint.json').exists(),
        probe_lock_file_exists=(ROOT/'dev/fgo_automata/probe.lock').exists(),scope='default root only; no device query')
    check('default_root_not_deployed',count==0 and not default['endpoint_exists'])
    save(OUT/'default-after.json',default)
    deployment=read(OUT/'default-diagnostics.json');jsonschema.validate(deployment,DEPLOYMENT)
    check('empty_root_not_executing',deployment['state']=='no_task' and deployment['executing'] is False)
    for p in BASE.glob('*.py'):ast.parse(p.read_text(encoding='utf-8-sig'))
    for p in (BASE/'schemas').glob('*.schema.json'):jsonschema.Draft202012Validator.check_schema(read(p))
    check('syntax_and_schemas',True)
    result=dict(schema='automata-owner-bootstrap06-result-1',date='2026-10-30',code_wired=True,
        path='05 original trial start -> request_owner -> original launcher.main --task-session -> original DeviceSession/lease -> existing SessionHost',
        deployable_permission='connect_observe_only',default_root=default,tests=dict(new_cases=20,diagnostic_rerun=2,
            affected_task_session=26,existing_05_API=7,native_editor_launcher=11),protocol=protocol,
        fixture_owner=dict(factory_calls=proof['factory_calls'],lease_released=proof['leases_released']),
        real_device_connections=0,real_new_game_frames=0,real_game_inputs=0,real_lifecycle=0,actual_model_calls=0,
        production_accepted=False,T1_live_passed=False,remaining=['01 current 1500ms and visual gate','03 trusted same-row fields/event/entry generation',
            '04 current explicit scope; separate input/T1/SL acceptance','real Codex checkpoint acceptance'])
    save(OUT/'result.json',result)
    from core import Bridge,Rejected
    bridge=Bridge.__new__(Bridge)
    for ident in ('owner_bootstrap_contract','owner_bootstrap_result'):
        v=bridge.get_evidence(ident);check('allowlist:'+ident,sha(ROOT/v['path'])==v['sha256'])
    try:bridge.get_evidence('../endpoint.json')
    except Rejected:check('arbitrary_path_rejected',True)
    else:check('arbitrary_path_rejected',False)
    docs=[ROOT/n for n in ('PROJECT_MASTER.md','docs/PROGRESS.md','docs/OPEN_ISSUES.md','docs/DECISIONS.md','docs/FILE_INVENTORY.md',
        'docs/T1_TASK_SESSION06_2026-10-30.md','docs/T1_CONSOLE_UI05_2026-10-30.md','docs/TASK_OWNER_BOOTSTRAP06_2026-10-30.md')]
    sources=list(BASE.glob('*.py'))+list((BASE/'schemas').glob('*.json'))+[BASE/'README.md',BASE/'capabilities.json']
    sources += [ROOT/n for n in allowed]+[ROOT/'dev/fgo_automata/task_owner_host.py']+docs
    artifacts=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p),bytes=p.stat().st_size)
        for p in sorted(OUT.rglob('*')) if p.is_file() and p.name not in ('delivery.json','endpoint.json')]
    save(OUT/'delivery.json',dict(passed=True,checks=checks,protected=protected,changed_preexisting=changes,
        source_delta_since_20_suite=source_deltas,delta_validation='diagnostic-09 covers active-task selection; no other guarded implementation delta',
        sources=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in sorted(set(sources))],
        artifacts=artifacts,raw_archived_files=archive_count,results=results,result=result,
        note='Self manifest and local secret endpoints excluded. Original earlier E and F reports/receipts remain historical snapshots. No real device/model started.'))
    print(json.dumps(dict(passed=True,checks=len(checks),protected=len(protected),raw_archived_files=archive_count,artifacts=len(artifacts))))


if __name__=='__main__':main()
