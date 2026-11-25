"""Original Store/entry/transport integration. Only explicit offline owners."""
import hashlib,json,unittest,uuid
from copy import deepcopy
from pathlib import Path
import test_team_formation01 as fixture
from execution_pages import digest
from execution_entry_reconcile import review_selection,commit_selection,SCHEMA
from execution_owned_runtime import OwnedRuntime
from owned_task_loop import record
from task_bootstrap import write

class LoginInterruptionTests(unittest.TestCase):
    def setUp(self):
        self.x=fixture.FormationTests();self.x.setUp();self.addCleanup(self.x.doCleanups)
        x=self.x;r=x.r;x.opened()
        a=r.prepare_team(x.frame('team_swap_slots'),'team_swap_slots')['action'];r.dispatch_entry(a['action_id'])
        r.observe_entry(x.frame(after=True))
        a=r.prepare_team(x.frame('team_confirm_formation',True),'team_confirm_formation')['action'];r.dispatch_entry(a['action_id'])
        raw=r.capture('synthetic-login-after-confirm')
        record(r,'team_after_input_captured',action=deepcopy(r.entry_session.state['pending']),frame=raw,effect_verified=False)
        self.prior_auth=deepcopy(r._state()['supervised_trial']['authorization'])
        self.task=r._state()['task_id'];self.service=x.x.service
        r.stop();r.session.disconnect();self.service.stop_task(self.task)
        write(self.service.directory/'session-host/state.json',dict(task_id=self.task,phase='stopped',owner_released=True,lease_held=False,device_connected=False))
        self.path=Path(r._state()['entry_session_path'])/'state.json';self.original=self.path.read_bytes()
        self.pending=json.loads(self.original)['pending'];self.rid=uuid.uuid4().hex
        self.request=self.service.request_entry_effect_reconciliation(self.task,self.rid,a['action_id'],digest(self.pending),
            'OFFLINE','SYNTHETIC-login',review_kind='login_interruption')
        self.owner=x.f.factory(install=str(x.f.c.root),instance=2,directory=self.service.path(self.task)/'login-review',command_timeout_seconds=5,
            binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1',deadline=None)
        self.frame=self.owner.capture();now=x.f.c.now();self.addCleanup(self.owner.disconnect)
        self.scope=dict(schema=SCHEMA,review_id=self.rid,task_binding=self.request['task_binding'],scope=r.scope,action_id=a['action_id'],
            entry_sha256=hashlib.sha256(self.original).hexdigest(),operator='OFFLINE',authorization_ref='SYNTHETIC-login',expires=dict(now,now_ms=now['now_ms']+30000))

    def reader(self,path,*args):
        sha=hashlib.sha256(Path(path).read_bytes()).hexdigest()
        return dict(source_png_sha256=sha,scene='login_bonus_popup',popup_kind='cumulative_login_bonus',
            evidence={k:dict(current_png_sha256=sha,roi=[1,2,3,4],method='SYNTHETIC') for k in ('scene','close_control')})

    def review(self,reader=None):
        return review_selection(self.x.r.bridge,self.owner,self.frame,self.scope,fixture_reader=reader or self.reader)

    def continue_notice(self):
        self.assertEqual(self.review()['status'],'interruption_verified')
        commit=commit_selection(self.x.r.bridge,self.rid);self.assertEqual(commit_selection(self.x.r.bridge,self.rid),commit)
        self.owner.disconnect();result=self.service.create_entry_continuation(self.task,self.rid,'login-continue')
        self.assertEqual(result['status'],'continuation_created',result)
        self.assertEqual(self.service.create_entry_continuation(self.task,self.rid,'login-continue')['target_task_id'],result['target_task_id'])
        return result['target_task_id']

    def test_original_confirmation_preserved_no_effect_generation_or_cost_commit(self):
        before=self.x.r._state();budget=self.service.family_budget(self.task)['used'];target=self.continue_notice()
        child=self.service._bridge(target).get_state();entry=json.loads((Path(child['entry_session_path'])/'state.json').read_bytes())
        self.assertEqual(entry['phase'],'entry_interrupted');self.assertIsNone(entry['pending']);self.assertEqual(entry['interrupted_pending'],self.pending)
        self.assertNotIn('observed_formation_slots',entry);self.assertFalse(entry['interruption']['formation_effect_verified'])
        self.assertEqual(self.path.read_bytes(),self.original);self.assertTrue(self.x.r.bridge.store.stop_file.exists())
        for k in ('session_id','quest_attempt_id','cursor','used_actions','party_generation','card_generation','game_actions','native_v2_dispatches'):
            self.assertEqual(child[k],before[k],k)
        self.assertEqual(self.service.family_budget(target)['used'],budget)
        self.assertFalse(child.get('team_formation_commits'));self.assertNotIn('owned_runtime',child)

    def test_unknown_popup_cannot_create_interruption_checkpoint(self):
        def wrong(*args):r=self.reader(*args);r['popup_kind']='paid_refill';return r
        self.assertEqual(self.review(wrong)['status'],'blocked')
        with self.assertRaisesRegex(ValueError,'verified_selection'):commit_selection(self.x.r.bridge,self.rid)
        self.assertEqual(self.path.read_bytes(),self.original)

    def test_new_STOP_during_reader_rejects(self):
        def stop(*args):r=self.reader(*args);self.x.r.bridge.store.stop();return r
        with self.assertRaisesRegex(ValueError,'new_STOP'):self.review(stop)

    def test_stale_reader_rejects(self):
        def slow(*args):r=self.reader(*args);self.x.f.c.ms+=1600;return r
        with self.assertRaisesRegex(ValueError,'expired'):self.review(slow)

    def runtime(self,task=None):
        target=task or self.continue_notice();b=self.service._bridge(target)
        owner=self.x.f.factory(install=str(self.x.f.c.root),instance=2,directory=self.service.path(target)/'notice-owner',command_timeout_seconds=5,
            binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1',deadline=None)
        self.addCleanup(owner.disconnect);r=OwnedRuntime(b,owner,self.x.r.scope,mode='offline')
        self.x.f.r=r;self.x.f.s=owner;self.x.f.h.b=b;self.x.f.h.state=lambda:r._state()
        a=deepcopy(self.prior_auth);now=owner.clock()
        a.update(owner=deepcopy(owner.lease.owner),device=deepcopy(owner.binding),task_binding=deepcopy(r.task_binding),
            max_inputs=1,leaf_limits={'dismiss_login_bonus':1},initial_scene='login_bonus_popup',expires_ms=now['now_ms']+30000,
            stop_at={'kind':'after_effect','action_ref':'dismiss_login_bonus'})
        from owned_team_loop import install
        install(r,dict(team_edits=[{'kind':'dismiss_login_bonus'}],trial=a))
        self.x.f.c.ms+=10
        from notice_contract01 import PURPOSES
        kind=r.entry_session.state['current_notice_kind']
        f=self.x.f.frame(scene='login_bonus_popup',changes=dict(purpose=PURPOSES[kind],
            popup_kind=kind,quest_identity=None,region='JP'))
        f['controls']=[dict(role='dismiss_login_bonus',enabled=True,frame_id=f['frame_id'],evidence_id='SYNTHETIC-title-and-button',rect=[10,20,30,40],
            binding=dict(popup_kind=kind,party_generation=r._state()['party_generation'],quest_attempt_id=r.task_binding['quest_attempt_id']))]
        return r,f

    def test_one_notice_leaf_original_transport_duplicate_never_repeats(self):
        r,f=self.runtime();before=sum('tap' in a for a in self.x.f.fake.calls)
        r.entry_session.state['recovery_started_ms']=r.session.clock()['now_ms']-200000
        action=r.prepare_entry_notice(f)['action'];r.dispatch_entry(action['action_id'])
        self.assertEqual(r.entry_session.state['pending']['dispatch_state'],'awaiting_effect')
        self.assertEqual(sum('tap' in a for a in self.x.f.fake.calls),before+1)
        with self.assertRaises(Exception):r.dispatch_entry(action['action_id'])
        self.assertEqual(sum('tap' in a for a in self.x.f.fake.calls),before+1)
        self.assertEqual(r.entry_session.state['interrupted_pending'],self.pending)
        st=r._state();self.assertEqual(st['cursor'],0);self.assertEqual(st['supervised_trial']['used'],1)
        self.assertFalse(any(st['supervised_trial']['costs_used'].values()))

    def test_wrong_popup_control_and_STOP_do_not_dispatch(self):
        r,f=self.runtime();f['controls'][0]['binding']['popup_kind']='paid_refill'
        with self.assertRaises(Exception):r.prepare_entry_notice(f)
        self.assertEqual(r._state()['supervised_trial']['used'],0)
        r.stop()
        with self.assertRaises(Exception):r.prepare_entry_notice(f)
        self.assertIsNone(r.entry_session.state['pending'])

    def test_notice_poststate_original_readonly_scope_preserves_both_tickets(self):
        from unittest.mock import patch
        from task_owner_host import capture_entry_poststate
        r,f=self.runtime();a=r.prepare_entry_notice(f)['action'];r.dispatch_entry(a['action_id'])
        post=r.capture('synthetic-notice-loading')
        record(r,'entry_notice_after_input_captured',action=deepcopy(r.entry_session.state['pending']),frame=post,effect_verified=False)
        task=r._state()['task_id'];r.stop();r.session.disconnect();self.service.stop_task(task)
        write(self.service.directory/'session-host/state.json',dict(task_id=task,phase='stopped',owner_released=True,lease_held=False,device_connected=False))
        path=Path(r._state()['entry_session_path'])/'state.json';raw=path.read_bytes();now=self.x.f.c.now()
        scope=deepcopy(self.x.f.scope);scope.update(scope_id=uuid.uuid4().hex,task_id=task,action_id=a['action_id'],
            entry_sha256=hashlib.sha256(raw).hexdigest(),binding=self.service.task_status(task)['binding'],
            issued=now,expires=dict(now,now_ms=now['now_ms']+30000),max_frames=1)
        out=self.x.f.c.root/'notice-poststate.json';write(out,scope);calls=sum('tap' in x for x in self.x.f.fake.calls)
        with patch('clock_contract.read_clock',side_effect=self.x.f.c.now):
            result=capture_entry_poststate(out,session_factory=self.x.f.factory)
        self.assertEqual(len(result['frames']),1);self.assertFalse(result['effect_verified']);self.assertFalse(result['input_allowed'])
        self.assertEqual(path.read_bytes(),raw);self.assertEqual(sum('tap' in x for x in self.x.f.fake.calls),calls)

    def transition(self,wrong=False,task=None):
        from notice_contract01 import next_kind
        r,f=self.runtime(task);before_kind=f['popup_kind'];after_kind=next_kind(before_kind)
        completed=len(r.entry_session.state.get('completed_entry_notice_effects',{}))
        a=r.prepare_entry_notice(f)['action'];r.dispatch_entry(a['action_id'])
        record(r,'entry_notice_after_input_captured',action=deepcopy(r.entry_session.state['pending']),frame=r.capture('synthetic-next-notice'),effect_verified=False)
        task=r._state()['task_id'];r.stop();r.session.disconnect();self.service.stop_task(task)
        write(self.service.directory/'session-host/state.json',dict(task_id=task,phase='stopped',owner_released=True,lease_held=False,device_connected=False))
        path=Path(r._state()['entry_session_path'])/'state.json';raw=path.read_bytes();pending=json.loads(raw)['pending'];rid=uuid.uuid4().hex
        request=self.service.request_entry_effect_reconciliation(task,rid,a['action_id'],digest(pending),'OFFLINE','SYNTHETIC-next-notice',review_kind='notice_transition')
        owner=self.x.f.factory(install=str(self.x.f.c.root),instance=2,directory=self.service.path(task)/'next-review',command_timeout_seconds=5,
            binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1',deadline=None)
        self.addCleanup(owner.disconnect);frame=owner.capture();now=self.x.f.c.now()
        scope=dict(self.scope,review_id=rid,task_binding=request['task_binding'],action_id=a['action_id'],entry_sha256=hashlib.sha256(raw).hexdigest(),
            authorization_ref='SYNTHETIC-next-notice',expires=dict(now,now_ms=now['now_ms']+30000))
        def reader(p,plan,reference):
            result=self.reader(p);result['popup_kind']=before_kind if wrong else after_kind
            result['transition']=dict(status='unknown' if wrong else 'candidate',before_frame_sha256=reference['selection_frame']['sha256'],after_frame_sha256=result['source_png_sha256'])
            return result
        review=review_selection(r.bridge,owner,frame,scope,fixture_reader=reader)
        if wrong:
            self.assertEqual(review['status'],'blocked')
            with self.assertRaisesRegex(ValueError,'verified_selection'):commit_selection(r.bridge,rid)
            self.assertEqual(path.read_bytes(),raw);return
        self.assertEqual(review['status'],'notice_transition_verified');before=r._state()
        commit_selection(r.bridge,rid);owner.disconnect()
        new=self.service.create_entry_continuation(task,rid,'next-specific-notice-'+rid)
        self.assertEqual(new['status'],'continuation_created',new)
        child=self.service._bridge(new['target_task_id']).get_state();entry=json.loads((Path(child['entry_session_path'])/'state.json').read_bytes())
        self.assertEqual(entry['phase'],'entry_interrupted');self.assertEqual(entry['current_notice_kind'],after_kind)
        self.assertEqual(entry['interrupted_pending'],self.pending);self.assertEqual(path.read_bytes(),raw)
        self.assertIsNone(entry['pending']);self.assertEqual(len(entry['completed_entry_notice_effects']),completed+1)
        for k in ('party_generation','card_generation','cursor','used_actions','quest_attempt_id','game_actions'):
            self.assertEqual(child[k],before[k],k)
        return new['target_task_id']

    def test_exact_next_notice_transition_commits_once_without_team_effect(self):self.transition()
    def test_same_notice_is_not_next_notice_and_never_retries(self):self.transition(wrong=True)
    def test_second_returned_notice_to_third_preserves_original_confirmation(self):
        target=self.transition();self.transition(task=target)
    def test_third_returned_notice_to_fourth_preserves_all_prior_receipts(self):
        target=self.transition();target=self.transition(task=target);self.transition(task=target)

if __name__=='__main__':unittest.main()
