from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from execution_recovery import RecoveryStepRunner
from test_execution_native import Harness, enriched
from fake import make_decision, FakeExecutor


def checkpoint(h):
    s=h.state();o=s['observation'];cp=deepcopy(s['restore_checkpoint'])
    cp.update(source='manual_annotation',evidence_kind='synthetic_test_double',evidence_id='SYNTHETIC-checkpoint',
        complete=True,phase='player_command',session_id=s['session_id'],quest_attempt_id=s['quest_attempt_id'],
        plan_sha256=s['plan_sha256'],quest_identity=s['handoff']['plan']['quest_reentry']['quest_identity'],
        wave=1,turn=1,party=list(o['party_slots']),used_skills=s['used_actions'],effects=[],
        cards=[c['owner']+':'+c['color'] for c in o['cards']],party_generation=s['party_generation'],
        card_generation=s['card_generation'],captured_ms=h.clock()*1000,frame_id=o['frame_id'])
    return cp


class Lifecycle:
    def __init__(self,h):self.h=h;self.calls=[];self.present=False;self.fault=False
    def state(self):return dict(pids=['123'] if self.present else [])
    def app(self,action,before_dispatch):
        before_dispatch();self.calls.append(action);self.h.clock.tick()
        if self.fault:raise TimeoutError('synthetic launch return lost')
        return dict(errcode=0)


class RecoveryIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.h=Harness(self.tmp.name)
        for _ in range(10):self.h.step()
        self.h.step('failed');self.before=checkpoint(self.h)
        self.op=self.h.b.submit_decision(make_decision(self.h.b.preview_next_step()))
        self.life=Lifecycle(self.h)
        self.runner=RecoveryStepRunner(self.h.b,self.life,lambda:True,lambda:self.h.clock()*1000)

    def after(self):
        self.h.clock.tick();_,effect=FakeExecutor().dispatch(self.op,self.h.state(),self.h.clock)
        obs=enriched(effect['observation']);effect['observation']=obs
        cp=deepcopy(self.before)
        cp.update({k:obs[k] for k in ('frame_id','party_generation','card_generation','hp','np','cooldowns','party_slots')})
        cp['captured_ms']=self.h.clock()*1000
        return cp,effect

    def test_launch_is_not_restored_and_verified_recovery_resumes_next_group_only(self):
        r=self.runner.launch_pending(self.before)
        self.assertEqual(r['status'],'returned');self.assertEqual(self.h.state()['retry']['phase'],'restore')
        cp,effect=self.after();self.runner.confirm_recovered(self.op['operation_id'],cp,effect)
        s=self.h.state();self.assertEqual(s['cursor'],10);self.assertEqual(s['retry']['restart_count'],1)
        self.assertEqual(s['retry']['group_index'],1);self.assertEqual(s['retry']['sl_count'],0)
        self.assertEqual(self.life.calls,['launch'])
    def test_changed_hp_cooldown_and_progress_are_not_restored(self):
        self.runner.launch_pending(self.before);cp,effect=self.after();bad=deepcopy(cp);bad['hp']['member2']-=1
        with self.assertRaises(ValueError):self.runner.confirm_recovered(self.op['operation_id'],bad,effect)
        bad=deepcopy(cp);bad['cooldowns']={}
        with self.assertRaises(ValueError):self.runner.confirm_recovered(self.op['operation_id'],bad,effect)
        bad_effect=deepcopy(effect);bad_effect['observation']['cards'][0]['color']='B'
        with self.assertRaisesRegex(ValueError,'restore_cards_or_effects_disagree'):
            self.runner.confirm_recovered(self.op['operation_id'],cp,bad_effect)
        self.assertEqual(self.h.state()['retry']['phase'],'restore')
    def test_duplicate_launch_lost_return_and_stop_do_not_relaunch(self):
        self.life.fault=True;r=self.runner.launch_pending(self.before)
        self.assertEqual(r['status'],'uncertain')
        with self.assertRaises(ValueError):self.runner.launch_pending(self.before)
        self.assertEqual(self.life.calls,['launch'])
    def test_running_app_is_not_closed_or_restarted_implicitly(self):
        self.life.present=True;r=self.runner.launch_pending(self.before)
        self.assertEqual(r['status'],'uncertain');self.assertEqual(self.life.calls,[])
    def test_stop_before_launch_and_live_gate(self):
        self.h.b.stop_session()
        with self.assertRaises(ValueError):self.runner.launch_pending(self.before)
        self.assertEqual(self.life.calls,[])


if __name__=='__main__':unittest.main()
