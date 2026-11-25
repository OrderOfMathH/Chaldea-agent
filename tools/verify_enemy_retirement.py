"""Reproduce offline contract evidence and protected-file hashes. No device IO."""
import ast
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1];APP=ROOT/'dev/fgo_automata';OUT=APP/'evidence/enemy_retirement_20261027'
sys.path.insert(0,str(APP))
from turn_plan import load_plan,save_plan,review_plan
from execution_handoff import build_request,offline_review,preflight
from execution_plan import plan_preflight
from enemy_targets import diagnostics,resolve_selection
from script_input import digest,analyze,apply_review,confirm_imported_draft,import_confirmation_valid
from enemy_targets import bind_plan
from test_enemy_retirement import enemy_plan,target_evidence,target_run,party_plan,party_evidence,party_run
import jsonschema


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(name,value):(OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def count(name):
    path=OUT/name
    if not path.exists():return None
    raw=path.read_bytes();text=raw.decode('utf-16') if raw.startswith(b'\xff\xfe') else raw.decode('utf-8-sig')
    m=re.search(r'Ran (\d+) tests? in ',text)
    return dict(tests=int(m[1]) if m else None,ok=bool(re.search(r'^OK\s*$',text,re.M)),sha256=sha(path))


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    before=json.loads((OUT/'before-hashes.json').read_text(encoding='utf-8'))
    unchanged={name:sha(ROOT/name)==value for name,value in before.items()};assert all(unchanged.values()),unchanged
    schema_files=[APP/('schemas/'+n+'.schema.json') for n in ('enemy-targets-1','target-evidence-1','status-rules-2','status-evidence-2')]
    for path in schema_files:jsonschema.Draft202012Validator.check_schema(json.loads(path.read_text(encoding='utf-8')))
    summaries={}
    synthetic=enemy_plan();parsed=analyze(json.dumps(synthetic,ensure_ascii=False),{})
    imported=apply_review(parsed,synthetic)
    assert imported['enemy_targets']==synthetic['enemy_targets'] and not import_confirmation_valid(imported)
    confirmed=confirm_imported_draft(bind_plan(imported))
    assert import_confirmation_valid(confirmed) and diagnostics(confirmed,'configuration')==[]
    write('synthetic-import-review.json',dict(preserved_enemy_contract=True,unconfirmed_after_apply=True,
        explicit_offline_fixture_confirmation_valid=True,configuration_review=review_plan(confirmed),
        production_dispatch=False,not_a_player_strategy_confirmation=True))
    for path in sorted((APP/'plans/enemy-target-examples').glob('*.json')):
        p=load_plan(path);report=review_plan(p);req=build_request(p)
        write(path.stem+'-review.json',report);write(path.stem+'-handoff.json',req);write(path.stem+'-contract.json',offline_review(req))
        assert report['draft_saveable'];assert preflight(req,None)['device_dispatch'] is False
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder)/'copy.json';save_plan(p,f);assert load_plan(f)==p
        summaries[path.stem]=dict(draft_saveable=True,configuration_complete=report['configuration_complete'],
            executor_support=report['executor_support']['status'],field_match=report['field_match']['status'],
            requested_game_scope=False,sha256=sha(path),semantic_sha256=digest(p))
    p=enemy_plan();e,c=target_evidence(p);save_plan(p,OUT/'synthetic-target-plan.json')
    write('synthetic-target-evidence.json',e);write('synthetic-target-context.json',c);write('synthetic-target-result.json',target_run(p))
    write('candidate-target-result.json',resolve_selection(p,'attack',e,c))
    p=party_plan();a,b,c=party_evidence(p);save_plan(p,OUT/'synthetic-party-plan.json')
    write('synthetic-party-before.json',b);write('synthetic-party-after.json',a);write('synthetic-party-context.json',c)
    passed=party_run(p);write('synthetic-party-pass.json',passed);assert passed['outcome']=='pass'
    missing=deepcopy(a);missing['party_entities'][2].update(zone='back',slot=None,entry=None)
    failed=party_run(p,missing,b,c);write('synthetic-no-replacement.json',missing);write('synthetic-party-fail.json',failed);assert failed['outcome']=='fail'
    unknown=deepcopy(a);unknown['party_entities'][0].update(zone='unknown',life='unknown',retirement='unknown')
    uncertain=party_run(p,unknown,b,c);write('synthetic-occluded-party.json',unknown);write('synthetic-party-unknown.json',uncertain);assert uncertain['outcome']=='unknown'
    write('synthetic-01-preflight.json',plan_preflight(p,dict(first_turn=1,last_turn=1,plan_sha256=digest(p))))
    bad=enemy_plan();bad['enemy_targets']['selections'][1]['interaction']=None
    write('error-locations.json',review_plan(bad))
    sources=[APP/n for n in ('enemy_targets.py','party_results.py','status_rules.py','turn_plan.py','plan_semantics.py','execution_handoff.py','execution_contract.py','test_enemy_retirement.py')]
    sources += [ROOT/'tools'/n for n in ('build_enemy_retirement_contracts.py','build_enemy_target_examples.py','verify_enemy_retirement.py')]
    for path in sources:ast.parse(path.read_text(encoding='utf-8-sig'),feature_version=(3,6))
    write('validation.json',dict(schema_version='enemy-retirement-validation-1',protected_unchanged=unchanged,
        examples=summaries,schemas_valid=True,python36_syntax=True,import_preserved_and_requires_explicit_confirmation=True,
        offline_values=[passed['outcome'],failed['outcome'],uncertain['outcome']],
        tests={n:count(n) for n in ('affected-final-tests.txt','full-final-tests.txt','bridge-tests.txt')},
        earlier_failed_logs=['initial-tests.txt','affected-tests.txt','full-tests.txt'],
        product_ui_implemented=False,live_recognition_accepted=False,production_consumer='unsupported',
        game_inputs=0,new_frames=0,game_lifecycle_calls=0,model_calls=0,cross_chat_messages=0,
        files={str(path.relative_to(ROOT)):sha(path) for path in sources+schema_files+[ROOT/'docs/ENEMY_TARGET_RETIREMENT_CONTRACT_2026-10-27.md']}))
    print('enemy/retirement contract: save/review/handoff/three-value/01 gate/protected hashes OK; device_dispatch=false')


if __name__=='__main__':main()
