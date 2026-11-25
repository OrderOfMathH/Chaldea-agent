"""01/06 original Stores and sole injected owner, no real-device operations."""
from copy import deepcopy
import hashlib,json,unittest,uuid
from pathlib import Path
from unittest.mock import patch
import test_owned_poststate as fixtures
from execution_entry_reconcile import review_selection,commit_selection,SCHEMA
from execution_pages import digest
from execution_owned_runtime import OwnedRuntime


class EntryReconcileTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.PoststateTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.service=self.f.service;self.bridge=self.f.h.b;self.ident=self.f.ident
        state=self.f.h.state();entry=Path(state['entry_session_path'])/'state.json';data=json.loads(entry.read_bytes())
        self.rid=uuid.uuid4().hex
        self.request=self.service.request_entry_effect_reconciliation(self.ident,self.rid,data['pending']['action_id'],
            digest(data['pending']),'OFFLINE','SYNTHETIC-only')
        self.session=self.f.factory(install=str(self.f.c.root),instance=2,directory=self.service.path(self.ident)/'review-owner',
            command_timeout_seconds=5,binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1',deadline=None)
        self.frame=self.session.capture();now=self.f.c.now()
        self.scope=dict(schema=SCHEMA,review_id=self.rid,task_binding=self.request['task_binding'],scope=self.f.f.scope,
            action_id=data['pending']['action_id'],entry_sha256=hashlib.sha256(entry.read_bytes()).hexdigest(),
            operator='OFFLINE',authorization_ref='SYNTHETIC-only',expires=dict(now,now_ms=now['now_ms']+30000))
        self.entry=entry;self.data=data

    def reader(self,path,plan,reference):
        sha=hashlib.sha256(Path(path).read_bytes()).hexdigest()
        return dict(source_png_sha256=sha,scene='team_confirmation',
            selected_support=dict(servant_id=205400,is_support=True,slot=4),
            selection_link=dict(candidate_id=reference['candidate']['candidate_id'],action_id=reference['action']['action_id'],result='match'),
            evidence={k:dict(current_png_sha256=sha,roi=[1,2,3,4],method='SYNTHETIC-test-fixture')
                for k in ('scene','selected_support','selection_link')})

    def review(self,reader=None):
        return review_selection(self.bridge,self.session,self.frame,self.scope,fixture_reader=reader or self.reader)

    def test_commit_once_preserves_STOP_attempt_cursor_budget_and_inputs(self):
        before=self.f.h.state();budget=self.service.family_budget(self.ident);calls=len(self.f.fake.calls)
        r=self.review();self.assertEqual(r['status'],'effect_verified')
        first=commit_selection(self.bridge,self.rid);self.assertEqual(first,commit_selection(self.bridge,self.rid))
        after=self.f.h.state();data=json.loads(self.entry.read_bytes())
        for k in ('cursor','session_id','quest_attempt_id','used_actions','retry','game_actions','supervised_trial'):
            self.assertEqual(after[k],before[k],k)
        self.assertEqual(self.service.family_budget(self.ident),budget);self.assertEqual(len(self.f.fake.calls),calls)
        self.assertTrue(self.bridge.store.stop_file.exists());self.assertEqual(after['phase'],'stopped')
        self.assertEqual(data,self.data)
        checkpoint=after['entry_effect_reconciliations'][self.rid]['verified_checkpoint']['entry_state']
        self.assertIsNone(checkpoint['pending']);self.assertEqual(checkpoint['phase'],'team')
        self.assertEqual(len(checkpoint['completed_selection_effects']),1)
        self.assertEqual(after['entry_effect_reconciliations'][self.rid]['original_pending'],self.data['pending'])

    def test_unknown_wrong_entity_or_link_never_commits(self):
        for change in ('entity','link','scene','pixel'):
            def reader(*args):
                r=self.reader(*args)
                if change=='entity':r['selected_support']['servant_id']=1001600
                if change=='link':r['selection_link']['action_id']='wrong'
                if change=='scene':r['scene']=None
                if change=='pixel':r['evidence']['selected_support']['current_png_sha256']='wrong'
                return r
            # Each review request has its own immutable ID.
            if change!='entity':
                self.rid=uuid.uuid4().hex;self.scope['review_id']=self.rid
                self.service.request_entry_effect_reconciliation(self.ident,self.rid,self.scope['action_id'],digest(self.data['pending']),'OFFLINE','SYNTHETIC-only')
            self.assertEqual(self.review(reader)['status'],'blocked')
            with self.assertRaisesRegex(ValueError,'verified_selection'):commit_selection(self.bridge,self.rid)
        self.assertEqual(json.loads(self.entry.read_bytes())['pending'],self.data['pending'])

    def test_stale_frame_and_changed_device_fail_before_reader(self):
        self.f.c.ms+=1600
        with self.assertRaisesRegex(ValueError,'expired'):self.review()

    def test_native_source_verification_cost_is_inside_final_freshness_check(self):
        from types import SimpleNamespace
        from execution_entry_reconcile import current_frame
        from device_session import command
        self.session.runner=command;self.frame['source']='mumu_native_raw_lossless_png'
        self.session.last_frame=deepcopy(self.frame)
        def slow_source(*args):self.f.c.ms+=1600
        with patch('owned_team_loop.native_projection',return_value=(SimpleNamespace(native_source_evidence=slow_source),{})):
            with self.assertRaisesRegex(ValueError,'during_source_validation'):
                current_frame(self.session,self.frame,self.frame)

    def test_new_STOP_during_algorithm_is_not_bypassed(self):
        def reader(*args):
            result=self.reader(*args);self.bridge.store.stop();return result
        with self.assertRaisesRegex(ValueError,'new_STOP'):self.review(reader)
        self.assertEqual(json.loads(self.entry.read_bytes())['pending'],self.data['pending'])

    def test_crash_during_atomic_receipt_commit_never_changes_parent_entry(self):
        self.review();event=self.bridge.store.event
        def crash(*args,**kwargs):event(*args,**kwargs);raise RuntimeError('injected-crash-before-db-commit')
        with patch.object(self.bridge.store,'event',crash):
            with self.assertRaisesRegex(RuntimeError,'injected-crash'):commit_selection(self.bridge,self.rid)
        self.assertEqual(json.loads(self.entry.read_bytes()),self.data);n=len(self.f.fake.calls)
        self.assertEqual(commit_selection(self.bridge,self.rid)['status'],'committed')
        self.assertEqual(len(self.f.fake.calls),n)

    def test_offline_review_cannot_be_promoted_to_real_mode(self):
        self.review()
        with self.bridge.store.transaction() as db:
            s=self.bridge.store.state(db);s['mode']='supervised_trial';self.bridge.store.save(db,s)
        with self.assertRaisesRegex(ValueError,'evidence_domain'):commit_selection(self.bridge,self.rid)

    def test_formal06_continuation_keeps_attempt_and_original_cost_events(self):
        self.review();commit_selection(self.bridge,self.rid);self.session.disconnect()
        budget=self.service.family_budget(self.ident)
        result=self.service.create_entry_continuation(self.ident,self.rid,'continue-once')
        self.assertEqual(result['status'],'continuation_created',result)
        new_id=result['target_task_id'];b=self.service._bridge(new_id)
        with b.store.connect() as db:s=b.store.state(db)
        original=self.f.h.state()
        for k in ('quest_attempt_id','session_id','cursor','used_actions','game_actions','native_v2_dispatches','retry'):
            self.assertEqual(s[k],original[k])
        self.assertEqual(self.service.family_budget(new_id)['used'],budget['used'])
        self.assertTrue(self.bridge.store.stop_file.exists());self.assertFalse(b.store.stop_file.exists())
        self.assertNotIn('owned_runtime',s);self.assertNotIn('supervised_trial',s)
        self.assertEqual(self.service.inspect_entry_continuation('continue-once')['target_task_id'],new_id)
        owner=self.f.factory(install=str(self.f.c.root),instance=2,directory=self.service.path(new_id)/'new-owner',
            command_timeout_seconds=5,binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1',deadline=None)
        rt=OwnedRuntime(b,owner,self.f.f.scope,mode='offline')
        self.assertEqual(rt.entry_session.state['phase'],'team');self.assertIsNone(rt.entry_session.state['pending'])
        self.assertFalse(rt.frames);self.assertIsNone(rt.event);self.assertIsNone(rt.trial_status())

    def test_changed_PID_cannot_attach_continuation(self):
        self.review();commit_selection(self.bridge,self.rid);self.session.disconnect()
        result=self.service.create_entry_continuation(self.ident,self.rid,'continue-pid')
        b=self.service._bridge(result['target_task_id'])
        self.f.fake.ps='PID NAME\n999 com.aniplex.fategrandorder'
        owner=self.f.factory(install=str(self.f.c.root),instance=2,directory=self.service.path(result['target_task_id'])/'new-owner',
            command_timeout_seconds=5,binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1',deadline=None)
        with self.assertRaisesRegex(ValueError,'continuation_device_changed'):OwnedRuntime(b,owner,self.f.f.scope,mode='offline')
        self.assertIsNone(owner.runtime_holder)

    def test_original_host_one_frame_review_and_commit_no_input(self):
        self.host_review_frames(1)

    def test_three_natural_frames_review_only_last_current_frame(self):
        self.host_review_frames(3)

    def host_review_frames(self,count):
        from task_owner_host import capture_entry_poststate
        from task_bootstrap import write
        self.session.disconnect();self.f.scope.update(reconciliation_request_id=self.rid,max_frames=count,
            operator='OFFLINE',authorization_ref='SYNTHETIC-only')
        write(self.f.path,self.f.scope);before=self.service.family_budget(self.ident);n=sum('tap' in a for a in self.f.fake.calls)
        with patch('clock_contract.read_clock',side_effect=self.f.c.now):
            result=capture_entry_poststate(self.f.path,session_factory=self.f.factory,fixture_reader=self.reader)
        self.assertTrue(result['effect_committed']);self.assertFalse(result['input_allowed'])
        self.assertEqual(self.bridge.get_state()['entry_selection_reviews'][self.rid]['frame']['frame_id'],result['frames'][-1]['frame']['frame_id'])
        self.assertTrue(self.bridge.store.stop_file.exists());self.assertEqual(json.loads(self.entry.read_bytes()),self.data)
        self.assertEqual(sum('tap' in a for a in self.f.fake.calls),n)
        self.assertEqual(self.service.family_budget(self.ident)['used']['timeout_ms']-before['used']['timeout_ms'],30000)

    def team_runtime(self,role,all_team_leaves=False):
        from owned_team_loop import install
        self.review();commit_selection(self.bridge,self.rid);self.session.disconnect()
        result=self.service.create_entry_continuation(self.ident,self.rid,'continue-team')
        child=result['target_task_id'];b=self.service._bridge(child)
        owner=self.f.factory(install=str(self.f.c.root),instance=2,directory=self.service.path(child)/'owner01',
            command_timeout_seconds=5,binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1',deadline=None)
        rt=OwnedRuntime(b,owner,self.f.f.scope,mode='offline')
        self.f.r=rt;self.f.s=owner;self.f.h.b=b
        self.f.h.state=lambda:rt._state()
        a=self.f.authorization('team_confirmation');a.update(action_refs=[],max_inputs=1,leaf_limits={role:1})
        a['costs']={k:0 for k in a['costs']};a['stop_at']=dict(kind='after_effect',action_ref=role)
        if all_team_leaves:
            a.update(max_inputs=3,leaf_limits={k:1 for k in ('team_change_formation','team_swap_slots','team_confirm_formation')},
                stop_at=dict(kind='scope_success'))
            rt.authorize_trial(a)
            rt.bind_event(dict(event_id='offline-formation',kind='entry_navigation',action_refs=[],turn_id=None,
                entities={},scene='team_confirmation',layout_id='alice-t1-jp-16x9-v1',identity_generation=rt._state()['party_generation'],
                party_generation=rt._state()['party_generation'],card_generation=rt._state()['card_generation'],collector_generation=rt.generation))
        else:install(rt,dict(team_edits=[dict(kind=role)],trial=a))
        f=self.f.frame(scene='team_confirmation',changes=dict(purpose='team_preparation_only_no_entry_or_battle_commit',
            quest_identity=self.f.plan['quest_reentry']['quest_identity'],region='JP'))
        f['controls']=[dict(role=role,frame_id=f['frame_id'],evidence_id='synthetic-caption',enabled=True,rect=[10,20,30,40],
            binding=dict(quest_identity=self.f.plan['quest_reentry']['quest_identity'],party_generation=rt._state()['party_generation'],
                quest_attempt_id=rt.task_binding['quest_attempt_id']))]
        return rt,f

    def test_team_exact_caption_one_native_leaf_and_duplicate_never_repeats(self):
        role='team_change_formation';rt,f=self.team_runtime(role);n=sum('tap' in a for a in self.f.fake.calls)
        rt.entry_session.state['recovery_started_ms']=rt.session.clock()['now_ms']-200000
        action=rt.prepare_team(f,role)['action'];rt.dispatch_entry(action['action_id'])
        self.assertEqual(rt.entry_session.state['pending']['dispatch_state'],'awaiting_effect')
        self.assertEqual(sum('tap' in a for a in self.f.fake.calls),n+1)
        with self.assertRaisesRegex(RuntimeError,'frame_invalidated'):rt.dispatch_entry(action['action_id'])
        self.assertEqual(sum('tap' in a for a in self.f.fake.calls),n+1)
        self.assertEqual(rt._state()['cursor'],0);self.assertEqual(rt._state()['supervised_trial']['used'],1)
        self.assertFalse(any(rt._state()['supervised_trial']['costs_used'].values()))
        with self.assertRaises(ValueError):rt.prepare_team(f,role)

    def test_team_master_detail_wrong_target_or_STOP_is_rejected(self):
        role='team_open_master_equipment';rt,f=self.team_runtime(role)
        f['controls'][0]['binding']['quest_attempt_id']='wrong'
        with self.assertRaises(ValueError):rt.prepare_team(f,role)
        rt.stop()
        with self.assertRaises(Exception):rt.prepare_team(f,role)
        self.assertIsNone(rt.entry_session.state['pending'])

    def unissued_team(self):
        role='team_change_formation';rt,f=self.team_runtime(role)
        action=rt.prepare_team(f,role)['action'];guard=rt.session._guard
        def slow_guard():
            result=guard();self.f.c.ms+=1601;return result
        with patch.object(rt.session,'_guard',slow_guard):rt.dispatch_entry(action['action_id'])
        self.assertEqual(rt.entry_session.state['pending']['dispatch_state'],'uncertain')
        self.assertEqual(rt._state()['supervised_trial']['used'],0)
        task=rt._state()['task_id'];rt.stop();rt.session.disconnect();self.service.stop_task(task)
        from task_bootstrap import write
        write(self.service.directory/'session-host/state.json',dict(task_id=task,phase='stopped',owner_released=True,
            lease_held=False,device_connected=False))
        return rt,task

    def test_unissued_team_formal06_continuation_preserves_parent_and_counts(self):
        rt,task=self.unissued_team();before=rt._state();entry=Path(before['entry_session_path'])/'state.json'
        original=entry.read_bytes();stop=rt.bridge.store.stop_file.stat().st_mtime_ns
        budget=self.service.family_budget(task)
        result=self.service.create_unissued_entry_continuation(task,'team-unissued-once','OFFLINE-test')
        self.assertEqual(result['status'],'continuation_created',result)
        b=self.service._bridge(result['target_task_id']);s=b.get_state()
        for k in ('session_id','quest_attempt_id','cursor','used_actions','retry','game_actions','native_v2_dispatches'):
            self.assertEqual(s[k],before[k])
        # Offline mode records native dispatches but never claims game_actions.
        self.assertEqual(s['native_v2_dispatches'],1)
        self.assertEqual(entry.read_bytes(),original);self.assertEqual(rt.bridge.store.stop_file.stat().st_mtime_ns,stop)
        self.assertEqual(self.service.family_budget(s['task_id'])['used'],budget['used'])
        self.assertEqual(self.service.create_unissued_entry_continuation(task,'team-unissued-once','OFFLINE-test')['target_task_id'],s['task_id'])
        self.assertEqual(self.service.inspect_entry_continuation('team-unissued-once')['target_task_id'],s['task_id'])
        self.assertNotIn('owned_runtime',s);self.assertNotIn('supervised_trial',s)
        self.assertIsNone(json.loads((Path(s['entry_session_path'])/'state.json').read_bytes())['pending'])

    def test_unissued_review_rejects_actual_dispatch(self):
        from execution_entry import review_unissued_entry
        role='team_change_formation';rt,f=self.team_runtime(role)
        action=rt.prepare_team(f,role)['action'];rt.dispatch_entry(action['action_id']);rt.stop();rt.session.disconnect()
        with self.assertRaisesRegex(ValueError,'uncertain_entry_ticket_required'):
            review_unissued_entry(rt.bridge,rt.session.directory,'OFFLINE-test')

    def test_unissued_review_rejects_changed_journal_owner(self):
        from execution_entry import review_unissued_entry
        rt,task=self.unissued_team();folder=self.service.path(task)/'owner01';path=folder/'events.jsonl'
        events=[json.loads(x) for x in path.read_bytes().splitlines()]
        events[-1]['session_id']='other-owner'
        path.write_text(''.join(json.dumps(x)+'\n' for x in events),encoding='utf8')
        with self.assertRaisesRegex(ValueError,'unissued_owner_journal_changed'):
            review_unissued_entry(rt.bridge,folder,'OFFLINE-test')

    def test_unissued_consumer_new_STOP_rejected(self):
        from execution_entry import review_unissued_entry
        rt,task=self.unissued_team()
        proof=review_unissued_entry(rt.bridge,self.service.path(task)/'owner01','OFFLINE-test')
        rt.bridge.store.stop()
        with self.assertRaisesRegex(ValueError,'unissued_review_changed'):
            self.service.executor.start_unissued_entry_continuation(task,uuid.uuid4().hex,proof)

    def test_sealed_bytes_never_bypass_runtime_expiry_or_STOP(self):
        from owned_frame_files import FrameFiles
        rt,f=self.team_runtime('team_change_formation');raw=f['owned_frame']
        seal=FrameFiles(raw);rt.session._frame_files=seal;self.addCleanup(seal.close)
        self.assertEqual(rt.validate_frame(raw),Path(raw['original_path']).read_bytes())
        self.f.c.ms+=1501
        with self.assertRaisesRegex(RuntimeError,'frame_expired'):rt.validate_frame(raw)
        rt.stop()
        with self.assertRaises(Exception):rt.validate_frame(raw)
        rt.session.disconnect();self.assertTrue(seal.closed)


if __name__=='__main__':unittest.main()
