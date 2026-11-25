"""Repeat the 16 session/checkpoint cases in isolated injected-01 processes.

No real device/model path. Refuses to replace an existing evidence directory.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import unittest
from legacy import ROOT
import test_task_session


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True)
    args=parser.parse_args();out=Path(args.output).resolve();out.mkdir(parents=True,exist_ok=False)
    files=list(Path(__file__).parent.glob('*.py'))
    files += [ROOT/'dev/fgo_automata'/n for n in ('execution_service.py','execution_native_v2.py',
        'execution_owned_runtime.py','execution_t1_recovery.py','execution_trial.py','device_session.py','execution_plan.py')]
    def hashes():return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    before=hashes();test_task_session.EVIDENCE_DIRECTORY=out/'artifacts'
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(test_task_session.SessionTests)
    with (out/'tests.txt').open('w',encoding='utf-8') as stream:
        result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    after=hashes();passed=result.wasSuccessful() and before==after
    report=dict(passed=passed,tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),
        sources_unchanged=before==after,before_sha256=before,after_sha256=after,
        execution_kind='original_01_injected_device_over_real_local_IPC',actual_model_calls=0,
        real_device_connections=0,real_game_actions=0)
    (out/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(passed=passed,tests=result.testsRun,output=str(out))))
    return 0 if passed else 1


if __name__=='__main__':sys.exit(main())
