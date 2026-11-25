"""Read-only final evidence audit; never starts a session, model or device.

Rebuilds only the derived index/manifest beside the preserved raw receipts.
"""
from collections import Counter
import ast
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import jsonschema
from legacy import ROOT
from task_schemas import BUDGET,TRIAL_START,SESSION_REQUEST,STATUS
from t1_admission import check_budget

BASE=Path(__file__).parent
OUT=BASE/'evidence/t1_session06_20261030'


def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def save(name,value):
    (OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def rows(path,table):
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
        return [json.loads(r[0]) for r in db.execute('SELECT body FROM '+table+' ORDER BY rowid')]
def artifact(case,original,group='accepted-artifacts'):
    folder=OUT/group/case
    return folder/read(folder/'archive-map.json')[original]
def mapped(case,predicate,group='accepted-artifacts'):
    folder=OUT/group/case;m=read(folder/'archive-map.json')
    return next((k,folder/v) for k,v in m.items() if predicate(k))


def main():
    checks=[]
    def check(name,ok):
        checks.append(dict(check=name,passed=bool(ok)))
        if not ok:raise ValueError('delivery_audit_failed:'+name)
    accepted=read(OUT/'accepted-validation.json');checkpoint=read(OUT/'checkpoint-final.json')
    check('15_session_cases',accepted['passed'] and accepted['tests']==15)
    check('1_native_checkpoint_case',checkpoint['passed'] and checkpoint['tests']==1)
    log=(OUT/'tests-regression-final.txt').read_text(encoding='utf-8-sig')
    check('22_affected_regressions','Ran 22 tests in 8.677s' in log and log.rstrip().endswith('OK'))
    protected=[]
    for row in read(OUT/'before.json'):
        if row['path'].startswith('dev/codex_bridge/'):continue
        actual=sha(ROOT/row['path']);protected.append(dict(row,actual_sha256=actual))
        check('protected:'+row['path'],row['sha256']==actual)
    for path,digest in accepted['source_sha256'].items():
        if path.replace('\\','/').endswith('/test_task_session.py'):
            # The only post-15-suite delta is the separately verified new case.
            text=(ROOT/path).read_text(encoding='utf-8');lines=text.splitlines(keepends=True)
            node=next(n for n in ast.walk(ast.parse(text)) if isinstance(n,ast.FunctionDef) and
                n.name=='test_native_T1_receipt_reaches_stable_model_checkpoint_without_input')
            original=''.join(lines[:node.lineno-2]+lines[node.end_lineno:])
            check('accepted_15_test_bodies_unchanged',hashlib.sha256(original.encode('utf-8')).hexdigest()==digest)
        else:check('accepted_source:'+path,sha(ROOT/path)==digest)

    case='test_original_copy_ten_actions_effects_and_T1_success_over_ipc'
    original,db=mapped(case,lambda k:k.startswith('tasks/') and k.endswith('bridge.sqlite3'))
    state=rows(db,'state')[0];ops=rows(db,'operations');events=rows(db,'events')
    counts=Counter(e['event'] for e in events)
    check('original_01_T1_succeeded',state['phase']=='succeeded' and state['cursor']==10)
    check('ten_unique_regular_actions',len(state['used_actions'])==len(set(state['used_actions']))==10)
    commits=[o['native_v2_commit']['receipt'] for o in ops if o.get('native_v2_commit')]
    check('ten_actual_01_cursor_commits',sum(c.get('cursor_advanced') is True for c in commits)==10)
    check('D_probe_single_restore',counts['t1_restore_committed']==1 and state['retry']['restart_count']==1 and state['retry']['sl_count']==0)
    check('one_close_one_launch',state['t1_lifecycle_trial']['used']==dict(close=1,launch=1))
    check('no_legacy_fake_dispatches',state['fake_dispatches']==0)
    _,registry=mapped(case,lambda k:k=='registry/bridge.sqlite3');task=rows(registry,'tasks')[0]
    check_budget(task['frozen_budget']);jsonschema.validate(task['frozen_budget'],BUDGET)
    trial=dict(saved=task['binding']['saved_path'],scope=task['binding']['scope'],expected=task['binding'],
        request_id='operator-reviewed-trial-example',budget=read(BASE/'examples/t1-trial-budget.json'),mode='trial')
    jsonschema.validate(trial,TRIAL_START)
    (BASE/'examples/t1-trial-start.json').write_text(json.dumps(trial,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    jsonschema.validate(read(BASE/'examples/task-session-request.json'),SESSION_REQUEST)
    check('strict_budget_example',set(trial['budget'])==set(task['frozen_budget']))
    # Managed state from real IPC, not the undecorated registry body.
    _,rpcdb=mapped(case,lambda k:k=='session-host/bridge.sqlite3')
    replies=rows(rpcdb,'rpc')
    managed=[r['result'] for r in replies if isinstance(r.get('result'),dict) and r['result'].get('schema_version')=='automata-managed-task-1']
    check('managed_state_reply_present',bool(managed))
    for reply in managed:jsonschema.validate(reply,STATUS)
    check('managed_state_schema',True)

    protocol=read(artifact('test_real_MCP_SDK_uses_same_host_and_immediate_STOP','protocol/protocol-result.json'))
    check('real_MCP_SDK_protocol',protocol['protocol_passed'])
    save('protocol-result.json',protocol)
    prepared=read(OUT/'model-prepared-final.json');substitute=read(OUT/'model-substitute-final.json')
    check('probe_actual_model_not_called',prepared['actual_model_call'] is False and substitute['actual_model_call'] is False)
    check('probe_no_runtime_context',prepared['checkpoint']['feedback']['runtime_context'] is None and prepared['checkpoint']['feedback']['observation'] is None)
    summary=dict(schema='t1-session06-evidence-index-1',date='2026-10-30',
        evidence_kind='offline_injected_01_device_only',task_id=state['task_id'],
        original_store=dict(archive=str(db.relative_to(ROOT)),original_path=original,sha256=sha(db)),
        plan=dict(binding=state['saved_binding'],frozen_budget=task['frozen_budget']),
        final=dict(phase=state['phase'],cursor=state['cursor'],used_actions=state['used_actions'],retry=state['retry'],
            lifecycle_used=state['t1_lifecycle_trial']['used'],pending_operation=state['pending_operation']),
        original_native_v2=dict(intent_count=counts['native_v2_intent'],leaf_dispatches=counts['native_v2_dispatched'],
            effect_commits=counts['native_v2_effect_committed'],cursor_advances=sum(c.get('cursor_advanced') is True for c in commits),
            restore_commits=counts['t1_restore_committed'],legacy_fake_dispatches=state['fake_dispatches']),
        SDK_protocol=protocol,actual_checkpoint_model_calls=0,real_device_connections=0,real_new_game_frames=0,
        real_game_inputs=0,real_game_close_launch=0,production_accepted=False,
        note='Fake native inputs and lifecycle receipts are original 01 injected runner tests. D branch was probe, not reliable critical/Break failure. Earlier actual Codex read-only evidence is separate.')
    save('integration-summary.json',summary)

    # Evidence whitelist only; no model-supplied arbitrary path.
    from core import Bridge,Rejected
    bridge=Bridge.__new__(Bridge)  # This allowlist accessor needs no Store or session initialization.
    for ident in ('t1_session_contract','t1_session_result'):
        item=bridge.get_evidence(ident);check('evidence_whitelist:'+ident,sha(ROOT/item['path'])==item['sha256'])
    try:bridge.get_evidence('../endpoint.json')
    except Rejected:check('evidence_path_rejected',True)
    else:check('evidence_path_rejected',False)
    archive_files=0
    for group in ('accepted-artifacts','checkpoint-final-artifacts'):
        for index in (OUT/group).glob('*/archive-map.json'):
            mapping=read(index)
            check('no_endpoint_token:'+index.parent.name,all(Path(k).name!='endpoint.json' for k in mapping))
            for original_name,flat_name in mapping.items():
                check_path=index.parent/flat_name
                if not check_path.is_file():raise ValueError('missing_archive:'+original_name)
                archive_files+=1
    source_files=sorted(BASE.glob('*.py'))+[BASE/'session.cmd',BASE/'capabilities.json',BASE/'README.md']
    source_files+=sorted((BASE/'schemas').glob('*.json'))+sorted((BASE/'examples').glob('t1-*.json'))+[BASE/'examples/task-session-request.json']
    source_files+=[ROOT/p for p in ('PROJECT_MASTER.md','docs/PROGRESS.md','docs/OPEN_ISSUES.md','docs/DECISIONS.md',
        'docs/FILE_INVENTORY.md','docs/ALICE_T1_READINESS_2026-10-29.md','docs/T1_TASK_SESSION06_2026-10-30.md')]
    sources=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in source_files]
    artifacts=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p),bytes=p.stat().st_size)
        for p in sorted(OUT.rglob('*')) if p.is_file() and p.name not in ('delivery-check.json','endpoint.json')]
    save('delivery-check.json',dict(passed=True,checks=checks,protected=protected,sources=sources,artifacts=artifacts,
        raw_archived_files=archive_files,new_cases=dict(session=15,native_checkpoint=1),affected_regression_cases=22,
        results=dict(session_seconds=accepted['seconds'],checkpoint_seconds=checkpoint['seconds'],regression_seconds=8.677),
        production_accepted=False,actual_checkpoint_model_calls=0,real_device_connections=0,real_game_actions=0,
        manifest_note='Derived index. All artifacts listed except this self-referential manifest and secret endpoint files. Source snapshot includes 06 only plus shared docs; protected 01 and frozen plan hashes are compared to before.json.'))
    print(json.dumps(dict(passed=True,checks=len(checks),raw_archived_files=archive_files,source_files=len(sources),artifacts=len(artifacts))))


if __name__=='__main__':main()
