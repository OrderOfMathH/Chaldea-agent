"""Reproduce 02 status data-layer examples. Offline only; no device imports.

Run after tools/run_local_tests.py to include that independent log's count.
Examples deliberately reuse synthetic test fixtures, never game references.
"""
import ast
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'dev/fgo_automata'
OUT=APP/'evidence/status_rules_20261027'
sys.path.insert(0,str(APP))
from turn_plan import load_plan,save_plan,review_plan
from execution_handoff import build_request,offline_review,preflight
from execution_plan import plan_preflight
from script_input import digest
from status_rules import bind_plan,diagnostics,evaluate_rule,checkpoint_gate,recovery_preview
from test_status_rules import fixture,evidence,run,recovery_context,CLOCK
import jsonschema


def write(name,value):
    path=OUT/name;path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def log_count(name):
    path=OUT/name
    if not path.exists():return None
    # PowerShell redirects native stderr using UTF16 in some versions.
    raw=path.read_bytes();text=raw.decode('utf-16') if raw.startswith(b'\xff\xfe') else raw.decode('utf-8-sig')
    found=re.search(r'Ran (\d+) tests? in ',text)
    return dict(path=str(path.relative_to(ROOT)),tests=int(found[1]) if found else None,
                ok=bool(re.search(r'^OK\s*$',text,re.M)),sha256=sha(path))


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    frozen=APP/'plans/alice-max-t1-test-1.0.json';before=frozen.read_bytes();legacy=load_plan(frozen)
    assert sha(frozen)=='d78d065d224f5e471be220a6a82ef05586fab8a840c9cf80461e35b2b4fc3b38'
    assert 'status_rules' not in legacy
    with tempfile.TemporaryDirectory() as folder:
        copy=Path(folder)/'old.json';save_plan(legacy,copy);assert copy.read_bytes()==before
    assert review_plan(legacy)['turns'][0]['transition']['on_success']=='stop'
    write('original-review.json',review_plan(legacy))
    for case in 'abc':
        p=load_plan(APP/('plans/status-rule-drafts/case-'+case+'.json'))
        request=build_request(p)
        write('case-'+case+'-review.json',review_plan(p))
        write('case-'+case+'-handoff.json',request)
        write('case-'+case+'-contract.json',offline_review(request))
        assert review_plan(p)['draft_saveable'] and not review_plan(p)['configuration_complete']
        assert preflight(request,None)['status']=='pause'
        assert request['status_rules_contract']['executor_support']=='unsupported'
    p=fixture('retained');after=evidence(p);baseline=evidence(p,checkpoint='pre')
    save_plan(p,OUT/'synthetic-plan.json')
    write('synthetic-before.json',baseline);write('synthetic-after.json',after)
    passed=run(p,after,baseline);assert passed['outcome']=='pass'
    lost=deepcopy(after);lost['facts'][0]['instance_ids']=['new-instance']
    failed=run(p,lost,baseline);assert failed['outcome']=='fail'
    unknown=deepcopy(after);unknown['facts']=[]
    uncertain=run(p,unknown,baseline);assert uncertain['outcome']=='unknown'
    write('synthetic-lost-instance.json',lost);write('synthetic-missing-fact.json',unknown)
    write('synthetic-pass.json',passed);write('synthetic-fail.json',failed);write('synthetic-unknown.json',uncertain)
    write('candidate-result.json',evaluate_rule(p,'rule',after,baseline,now_ms=1005,clock=CLOCK))
    ctx=recovery_context(p,failed)
    write('synthetic-recovery-context.json',ctx)
    write('synthetic-recovery-preview.json',recovery_preview(p,'rule',failed,ctx,mode='offline_fixture'))
    write('synthetic-gate.json',checkpoint_gate(['rule'],[passed],passed['gate_binding']))
    scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(p))
    blocked=plan_preflight(p,scope)
    assert any(x['code']=='status_rules_consumer_pending' for x in blocked['diagnostics'])
    write('synthetic-01-preflight.json',blocked)
    bad=deepcopy(p);bad['status_rules']['rules'][0]['requirements']['max_age_ms']=-1
    write('error-locations.json',review_plan(bad))
    multi=fixture();multi['status_rules']['rules'][0]['condition']=dict(condition_id='effects',op='all',children=[
        dict(condition_id='fx1',op='effect_succeeded',effect_ref='synthetic-effect1'),
        dict(condition_id='fx2',op='effect_succeeded',effect_ref='synthetic-effect2')])
    multi=bind_plan(multi);ev=evidence(multi);ev['facts']=[
        dict(condition_id='fx1',proof_kind='effect_outcome',effect_ref='synthetic-effect1',effect_result='success'),
        dict(condition_id='fx2',proof_kind='effect_outcome',effect_ref='synthetic-effect2',effect_result='failure')]
    save_plan(multi,OUT/'synthetic-multi-effect-plan.json');write('synthetic-multi-effect-evidence.json',ev)
    write('synthetic-partial-failure.json',run(multi,ev))
    schema_paths=sorted((APP/'schemas').glob('status-*.schema.json'))
    schemas={path.name:json.loads(path.read_text(encoding='utf-8')) for path in schema_paths}
    for s in schemas.values():jsonschema.Draft202012Validator.check_schema(s)
    for plan in [p,multi]+[load_plan(APP/('plans/status-rule-drafts/case-'+c+'.json')) for c in 'abc']:
        jsonschema.Draft202012Validator(schemas['status-rules-1.schema.json']).validate(plan['status_rules'])
    for e in (after,baseline,lost,unknown,ev):
        jsonschema.Draft202012Validator(schemas['status-evidence-1.schema.json']).validate(e)
    for r in (passed,failed,uncertain,run(multi,ev)):
        jsonschema.Draft202012Validator(schemas['status-check-result-1.schema.json']).validate(r)
    sources=[APP/n for n in ('status_rules.py','turn_plan.py','plan_semantics.py','execution_handoff.py','execution_contract.py','test_status_rules.py')]
    sources+=[ROOT/'tools/build_status_rule_drafts.py',Path(__file__).resolve()]
    for path in sources:ast.parse(path.read_text(encoding='utf-8-sig'),feature_version=(3,6))
    assert frozen.read_bytes()==before
    protected=[APP/n for n in ('plan_editor.py','buff_catalog.py','execution_plan.py','execution_service.py','device_session.py')]
    protected += [ROOT/'dev/codex_bridge'/n for n in ('task_service.py','general_plan_service.py') if (ROOT/'dev/codex_bridge'/n).exists()]
    # These are final reference hashes; do not call them a before/after diff.
    files=sources+schema_paths+protected+[frozen]+list((APP/'plans/status-rule-drafts').glob('*.json'))
    files+=list((ROOT/'docs').glob('STATUS_RULES*.md'))
    write('validation.json',dict(schema_version='status-contract-validation-1',created_utc=datetime.now(timezone.utc).isoformat(),
        checks=dict(old_plan_byte_identical_roundtrip=True,old_t1_success_stops=True,schemas_valid=True,
                    python36_syntax=True,abc_drafts_saveable=True,abc_configuration_complete=False,
                    status_configuration_complete=not diagnostics(p,'configuration'),
                    pass_fail_unknown=[passed['outcome'],failed['outcome'],uncertain['outcome']],
                    partial_effect_result=run(multi,ev)['outcome'],shared_01_unsupported=True),
        support=dict(offline_predicate_evaluation='implemented',production_status_consumer='unsupported',
                     live_validation=False,ui_status_panel=False),
        tests=dict(full_initial=log_count('full-tests.txt'),full_final=log_count('full-tests-final.txt'),bridge=log_count('bridge-tests.txt'),
                   status_and_semantics=log_count('status-semantic-tests.txt')),
        frozen_original=dict(file_sha256=sha(frozen),semantic_sha256=digest(legacy)),
        evidence_scope='offline_fixture_only',game_inputs=0,new_frames=0,model_calls=0,cross_chat_messages=0,
        files={str(path.relative_to(ROOT)):sha(path) for path in files},
        protected_hashes_are_final_references_only=True))
    print('status contract: schemas/legacy/ABC/three-value/multi-effect/recovery/01 gate OK; device_dispatch=false')


if __name__=='__main__':main()
