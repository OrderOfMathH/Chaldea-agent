"""Offline acceptance for the source distribution. Run from any directory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
def run(args, directory, env, expect_json=False):
    command = [sys.executable, '-B', '-X', 'utf8', *map(str, args)]
    print('+', ' '.join(map(str, args)), flush=True)
    result = subprocess.run(command, cwd=directory, env=env, capture_output=True,
                            text=True, encoding='utf-8', errors='replace', timeout=120)
    if result.returncode:
        raise RuntimeError(result.stdout[-1600:] + result.stderr[-4000:])
    if expect_json:
        return json.loads(result.stdout)
    print((result.stderr or result.stdout).strip()[-1000:])

def main():
    with tempfile.TemporaryDirectory(prefix='chaldea-offline-') as name:
        base = Path(name)
        user = base / 'home'
        user.mkdir()
        env = dict(os.environ, HOME=str(user), USERPROFILE=str(user), PYTHONUTF8='1',
                   PYTHONDONTWRITEBYTECODE='1', CHALDEA_TASK_ROOT=str(base/'tasks'))
        # Never inherit an operator's SDK, API key or old import locations.
        for key in list(env):
            if key in ('PYTHONPATH', 'PYTHONHOME', 'OPENAI_API_KEY', 'CHALDEA_ORIGINAL_INSTANCE_CREATED'):
                del env[key]
        app = ROOT/'dev/fgo_automata'
        bridge = ROOT/'dev/codex_bridge'
        run(['-m','unittest','test_turn_plan','test_card_rules','test_plan_semantics',
             'test_execution_timing','test_portable_binding','test_ap_recovery_vision.ApRecoveryRowTests.test_invalid_images_raise'], app, env)
        run(['-m','unittest','test_bridge.BridgeTests.test_full_synthetic_t1_stops_before_t2','test_bridge.BridgeTests.test_stop_queued_action','test_bridge.BridgeTests.test_stale_frame_blocks_preview_and_submit','test_bridge.BridgeTests.test_lost_reply_restart_no_resend_and_reconcile','test_bridge.BridgeTests.test_unknown_cards_no_action'], bridge, env)
        run(['-m','unittest','test_decision_adapter','test_client'], ROOT/'dev/api07', env)
        run(['-m','unittest','discover','-s','scripts/tests','-p','test_delegate_antigravity.py'], ROOT, env)
        run(['-m','unittest','test_evidence04.AnnotationBoundaries','test_evidence04.TimingBoundaries'], ROOT/'tools', env)
        demo = run([bridge/'bridge.py','--session',base/'synthetic','demo'], base, env, True)
        if (demo['status'],demo['phase'], demo['game_actions'],demo['fake_dispatches']) != ('synthetic_T1_passed','succeeded',0,11):
            raise RuntimeError('Synthetic bridge replay did not meet its existing assertions')
        listing = run([bridge/'task_cli.py','--root',base/'tasks','list'], base, env, True)
        print(json.dumps({'bridge_demo':demo['status'],'game_actions':demo['game_actions'],
                          'temporary_task_list':listing}, ensure_ascii=False))
if __name__=='__main__':
    main()


