"""TEST ONLY: run original launcher.main with one injected original 01 owner.

Production launcher/task_bootstrap never imports this fixture or selects it.
"""
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
from legacy import ROOT
from test_device_session import DeviceTests
import launcher
import task_owner_host


def main():
    request=Path(sys.argv[1]);body=json.loads(request.read_text(encoding='utf-8'))
    scope=json.loads(Path(body['scope_file']).read_text(encoding='utf-8'));case=DeviceTests();case.setUp()
    case.root=Path(scope['device_config']['install']);case.ms=scope['issued']['now_ms']+1
    case.config=scope['device_config'];sessions=[]
    def factory(*args,**kwargs):
        session=case.session();sessions.append(session);session.connect();return session
    def wait_for_stop(runtime,reader):
        while not runtime.session.cancel.is_set():time.sleep(.02)
        return dict(test_only='no_capture_or_input')
    try:
        with patch('task_bootstrap.read_clock',side_effect=case.now),patch.object(launcher,'open_device_session',side_effect=factory),\
             patch.object(task_owner_host,'observe_once',side_effect=wait_for_stop),\
             patch('sys.argv',['launcher.py','--task-session',str(request)]):
            launcher.main()  # ACTUAL public dispatch, not a copied host implementation.
        Path(body['root'],'fixture-owner-proof.json').write_text(json.dumps(dict(factory_calls=len(sessions),
            actual_launcher_main=True,original_device_session=True,leases_released=all(not s.lease.held() for s in sessions),
            fake_device_commands=case.fake.calls,real_device_connections=0,real_model_calls=0)),encoding='utf-8')
    finally:
        for session in sessions:session.disconnect()
        case.doCleanups()


if __name__=='__main__':main()
