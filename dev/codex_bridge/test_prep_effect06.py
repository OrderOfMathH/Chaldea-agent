"""06 contract substitutes only; never a visual or native effect acceptance."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from task_service import PREP_EFFECTS
from task_bootstrap import write
from test_entry_continuation06 import ContinuationTests


class PrepEffectTests(unittest.TestCase):
    def fixture(self,role='team_change_formation'):
        f=ContinuationTests();f.setUp();self.addCleanup(f.doCleanups)
        scene,phase=PREP_EFFECTS[role]
        f.pending.update(kind=role,after_scene=scene,next_phase=phase)
        f.entry.update(phase='team' if role=='team_change_formation' else 'team_preparation')
        with f.b.store.connect() as db:
            state=f.b.store.state(db)
            before={k:state[k] for k in ('party_generation','card_generation')}
        if role=='team_confirm_formation':f.entry['context']['identity_generation']=before['party_generation']
        write(f.entry_folder/'state.json',f.entry)
        with f.b.store.transaction() as db:
            st=f.b.store.state(db);st.update(game_actions=2,native_v2_dispatches=2);f.b.store.save(db,st)
        r=f.commit_fixture();r['outcome']='team_preparation_verified';r['evidence']['source']='owned_verified_team_preparation'
        r['verified_checkpoint']['entry_state']['phase']=phase
        if role=='team_confirm_formation':
            # Explicit offline substitute for 01's atomic confirmation commit.
            after={k:v+1 for k,v in before.items()}
            r['evidence']['review_sha256']='offline-confirm-review'
            r['verified_checkpoint']['entry_state']['context']['identity_generation']=after['party_generation']
            with f.b.store.transaction() as db:
                st=f.b.store.state(db);st.update(after)
                st['team_formation_commits']={f.pending['action_id']:dict(action=deepcopy(f.pending),
                    review_sha256=r['evidence']['review_sha256'],generations_before=before,generations_after=after)}
                f.b.store.save(db,st)
        self.save(f,r)
        return f,r
    def save(self,f,r):
        with f.b.store.transaction() as db:
            st=f.b.store.state(db);st['entry_effect_reconciliations']['effect-1']=deepcopy(r);f.b.store.save(db,st)
    def test_three_roles_continue_same_attempt_preserve_parent_and_counts(self):
        for role in PREP_EFFECTS:
            with self.subTest(role=role):
                f,r=self.fixture(role);raw=(f.entry_folder/'state.json').read_bytes()
                with patch.object(f.s.executor,'start_entry_continuation',side_effect=f.initializer_fixture):
                    a=f.create();self.assertTrue(a['task_created']);self.assertEqual(a['target_task_id'],f.create()['target_task_id'])
                self.assertEqual(f.calls,1);self.assertTrue(f.b.store.stop_file.exists())
                self.assertEqual(raw,(f.entry_folder/'state.json').read_bytes())
                v=f.s.task_status(a['target_task_id']);p=f.s.task_status(f.parent)
                self.assertEqual(v['progress']['quest_attempt_id'],p['progress']['quest_attempt_id'])
                self.assertEqual(v['progress']['game_actions'],2);self.assertEqual(v['shared_budget']['used'],p['shared_budget']['used'])
    def test_wrong_outcome_source_phase_and_action_rejected(self):
        f,original=self.fixture()
        for path,value in [('outcome','support_selected_team_verified'),('source','owned_verified_team'),('phase','team'),('action_id','other')]:
            r=deepcopy(original)
            if path=='source':r['evidence']['source']=value
            elif path=='phase':r['verified_checkpoint']['entry_state']['phase']=value
            else:r[path]=value
            self.save(f,r)
            with self.subTest(path=path),self.assertRaises(ValueError):f.create()
    def test_unknown_role_and_wrong_transition_rejected_at_request(self):
        for role in ('team_open_master_equipment','arbitrary_shell','team_swap_slots'):
            f=ContinuationTests();f.setUp();self.addCleanup(f.doCleanups)
            f.pending.update(kind=role,after_scene='team_confirmation',next_phase='team')
            write(f.entry_folder/'state.json',f.entry)
            with self.assertRaises(ValueError):f.request()
    def test_lost_reply_no_second_initializer(self):
        f,_=self.fixture()
        def lost(*args):f.initializer_fixture(*args);raise TimeoutError('offline reply lost')
        with patch.object(f.s.executor,'start_entry_continuation',side_effect=lost):
            a=f.create();f.create();self.assertEqual(f.calls,1)
        self.assertEqual(f.s.inspect_entry_continuation('continue-1')['target_task_id'],a['target_task_id'])
    def test_stale_evidence_and_new_STOP_rejected(self):
        f,r=self.fixture();frame=r['evidence']['frames'][0];frame['verified_at']=dict(frame['verified_at']);frame['verified_at']['now_ms']+=1501;self.save(f,r)
        with self.assertRaisesRegex(ValueError,'stale'):f.create()
        f,r=self.fixture();import os
        p=f.b.store.stop_file;st=p.stat();os.utime(p,ns=(st.st_atime_ns,st.st_mtime_ns+10000000))
        with self.assertRaisesRegex(ValueError,'STOP'):f.create()
    def test_original_initializer_unavailable_no_fake_target(self):
        f,_=self.fixture()
        with patch.object(f.s.executor,'start_entry_continuation',None):r=f.create()
        self.assertFalse(r['task_created']);self.assertEqual(r['status'],'blocked')

    def test_confirmation_rejects_missing_or_tampered_generation_commit(self):
        for change in ('missing','double','card_only','wrong_review','wrong_action'):
            with self.subTest(change=change):
                f,r=self.fixture('team_confirm_formation')
                with f.b.store.transaction() as db:
                    st=f.b.store.state(db);row=st['team_formation_commits'][f.pending['action_id']]
                    if change=='missing':st['team_formation_commits']={}
                    elif change=='double':
                        for k in ('party_generation','card_generation'):row['generations_after'][k]+=1;st[k]+=1
                    elif change=='card_only':row['generations_after']['party_generation']-=1;st['party_generation']-=1
                    elif change=='wrong_review':row['review_sha256']='other-review'
                    else:row['action']['action_id']='other-action'
                    f.b.store.save(db,st)
                with self.assertRaisesRegex(ValueError,'generation_changed'):f.create()

    def test_unrelated_prep_cannot_change_identity_context(self):
        f,r=self.fixture('team_swap_slots')
        r['verified_checkpoint']['entry_state']['context']['identity_generation']=123;self.save(f,r)
        with self.assertRaisesRegex(ValueError,'generation_changed'):f.create()

    def test_confirmation_child_cannot_increment_generations_twice(self):
        f,r=self.fixture('team_confirm_formation')
        def bad(*args):
            result=f.initializer_fixture(*args);b=f.s._bridge(args[1])
            with b.store.transaction() as db:
                st=b.store.state(db);st['party_generation']+=1;st['card_generation']+=1;b.store.save(db,st)
            return result
        with patch.object(f.s.executor,'start_entry_continuation',side_effect=bad):result=f.create()
        self.assertEqual(result['status'],'uncertain');self.assertIn('progress_changed',result['last_error'])

if __name__=='__main__':unittest.main()
