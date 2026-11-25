"""Reproduce bootstrap cases using injected 01 devices and actual localhost SDK.

No real device/model path. A new output directory is required.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import unittest
import test_task_bootstrap as cases
from legacy import ROOT


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True);a=p.parse_args()
    out=Path(a.output).resolve();out.mkdir(parents=True,exist_ok=False);cases.ARCHIVE=out/'artifacts'
    paths=list(Path(__file__).parent.glob('*.py'))
    paths += [ROOT/'dev/fgo_automata'/n for n in ('launcher.py','task_owner_host.py','device_session.py',
        'execution_owned_runtime.py','execution_entry.py','execution_t1_recovery.py','execution_native_v2.py',
        'editor_service.py','editor_run_panel.py','editor_task_view.py')]
    def hashes():return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    before=hashes();start=time.monotonic()
    with (out/'tests.txt').open('w',encoding='utf-8') as stream:
        r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(cases.BootstrapTests))
    after=hashes();passed=r.wasSuccessful() and before==after
    value=dict(passed=passed,tests=r.testsRun,failures=len(r.failures),errors=len(r.errors),seconds=round(time.monotonic()-start,3),
        before_sha256=before,after_sha256=after,sources_unchanged=before==after,
        evidence_kind='injected_original_01_owner_over_actual_localhost_SDK',real_device_connections=0,
        real_game_inputs=0,real_game_frames=0,actual_model_calls=0)
    (out/'validation.json').write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(passed=passed,tests=r.testsRun,output=str(out))));return 0 if passed else 1


if __name__=='__main__':sys.exit(main())
