"""Current-scene semantic fixture only, not pixels or MuMu acceptance."""
import unittest
import json,hashlib,uuid
from pathlib import Path
from copy import deepcopy
from test_entry_reconcile01 import EntryReconcileTests
from reentry_native import formation_binding

class FormationTests(unittest.TestCase):
    def setUp(self):
        self.x=EntryReconcileTests();self.x.setUp();self.addCleanup(self.x.doCleanups)
        self.r,self.initial=self.x.team_runtime('team_change_formation',all_team_leaves=True)
        self.f=self.x.f

    def frame(self,role=None,after=False,scene='team_formation_configuration'):
        self.f.c.ms+=10
        ids=[605200,505500,1001800,205400,106500,1102200] if after else [505500,605200,1001800,205400,106500,1102200]
        frame=self.f.frame(scene=scene,changes=dict(team_slots=[dict(slot=i+1,svt_id=v,is_support=i==3) for i,v in enumerate(ids)],
            quest_identity=self.f.plan['quest_reentry']['quest_identity'],region='JP',purpose='team_preparation_only_no_entry_or_battle_commit'))
        if role:
            b=formation_binding(frame,role,self.r._state()['party_generation'],self.r.task_binding['quest_attempt_id'])
            b={k:b[k] for k in ('party_generation','quest_attempt_id')}
            b['quest_identity']=frame['quest_identity']
            c=dict(role=role,binding=b,frame_id=frame['frame_id'],evidence_id='SYNTHETIC-portrait',enabled=True,rect=[10,20,30,40])
            if role=='team_swap_slots':c.update(destination_rect=[50,20,70,40],source_layer='servant_portrait',destination_layer='servant_portrait',
                gesture=dict(kind='drag',start=[20.,30.],end=[60.,30.],duration_ms=600))
            frame['controls']=[c]
        return frame

    def opened(self):
        a=self.r.prepare_team(self.initial,'team_change_formation')['action'];self.r.dispatch_entry(a['action_id'])
        self.r.observe_entry(self.frame());self.assertEqual(self.r.entry_session.state['phase'],'team_preparation')

    def test_drag_then_confirm_commits_one_party_generation_without_new_attempt(self):
        before=self.r._state();self.opened()
        a=self.r.prepare_team(self.frame('team_swap_slots'),'team_swap_slots')['action'];self.r.dispatch_entry(a['action_id'])
        self.assertEqual(self.r.entry_session.state['pending']['dispatch_state'],'awaiting_effect')
        self.r.observe_entry(self.frame(after=True));self.assertEqual(self.r._state()['party_generation'],before['party_generation'])
        a=self.r.prepare_team(self.frame('team_confirm_formation',True),'team_confirm_formation')['action'];self.r.dispatch_entry(a['action_id'])
        self.r.observe_entry(self.frame(after=True,scene='team_confirmation'))
        after=self.r._state();self.assertEqual(after['party_generation'],before['party_generation']+1)
        self.assertEqual(after['card_generation'],before['card_generation']+1)
        for k in ('quest_attempt_id','session_id','cursor','used_actions','retry'):self.assertEqual(after[k],before[k])
        self.assertEqual(len(after['team_formation_commits']),1);self.assertIsNone(self.r.event);self.assertFalse(self.r.frames)
        receipt=next(iter(after['team_formation_commits'].values()))
        self.assertEqual(receipt['verified_checkpoint']['entry_state']['phase'],'team')
        self.assertEqual(receipt['verified_checkpoint']['entry_state']['context']['identity_generation'],after['party_generation'])
        self.assertFalse(receipt['input_retry_allowed'])
        self.assertEqual(after['supervised_trial']['used'],3)
        self.assertFalse(any(after['supervised_trial']['costs_used'].values()))

    def test_wrong_slot_identity_or_non_drag_never_dispatches(self):
        self.opened();f=self.frame('team_swap_slots');f['team_slots'][1]['svt_id']=1001600
        with self.assertRaisesRegex(ValueError,'formation_identity'):self.r.prepare_team(f,'team_swap_slots')
        f=self.frame('team_swap_slots');f['controls'][0]['gesture']['kind']='tap'
        a=self.r.prepare_team(f,'team_swap_slots')['action'];self.r.dispatch_entry(a['action_id'])
        self.assertEqual(self.r._state()['supervised_trial']['used'],1)
        self.assertEqual(self.r.entry_session.state['pending']['dispatch_state'],'uncertain')

    def test_configuration_navigation_context_has_no_battle_identity(self):
        from owned_team_loop import bind_team_event
        self.opened();bind_team_event(self.r,'team_formation_configuration')
        self.assertIsNone(self.r.event['turn_id']);self.assertEqual(self.r.event['entities'],{})
        wrong=deepcopy(self.r.event);wrong['entities']={'actor':'member1'}
        with self.assertRaisesRegex(Exception,'navigation_context_cannot_claim_battle_identity'):
            self.r.bind_event(wrong)

    def test_local_loop_drag_fresh_effect_confirm_fresh_effect_then_stop(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        import threading
        from owned_team_loop import run_formation
        self.opened();capture=self.r.capture;frames={};order=[]
        specs=[('team_swap_slots',False,'team_formation_configuration'),
            (None,True,'team_formation_configuration'),('team_confirm_formation',True,'team_formation_configuration'),
            (None,True,'team_confirmation')]
        def next_frame(*args):
            i=len(order);self.assertLess(i,len(specs));role,after,scene=specs[i]
            with patch.object(self.r,'capture',capture):f=self.frame(role,after,scene)
            frames[f['frame_id']]=f;order.append((role,f['frame_id']))
            return f['owned_frame']
        def project(runtime,raw,reader,**kwargs):
            self.assertEqual(frames[raw['frame_id']]['controls'][0]['role'],kwargs['role'])
            return frames[raw['frame_id']]
        host=SimpleNamespace(stopping=threading.Event(),phase='active',reasons=[])
        def pause(reason,**kwargs):host.reasons.append(reason);host.phase='stopped';self.r.stop()
        host._pause=pause
        # Only synthetic recognizer and external scope setup are substituted;
        # real original entry, dispatch, injected owner and effect cursor run.
        with patch('task_bootstrap.prepare_local_grants',return_value={'post_edit_frames':2}), \
                patch('task_bootstrap.validate_scope'),patch('owned_team_loop.install'), \
                patch('team_formation03_v1.project_owned_formation',side_effect=project), \
                patch('owned_team_loop.formation_effect',side_effect=lambda r,f,*args:frames[f['frame_id']]), \
                patch.object(self.r,'capture',side_effect=next_frame):
            run_formation(self.r,host,self.x.service,self.r._state()['task_id'],{'max_frames':6},lambda *args,**kw:None,
                object(),{'code_sha256':'SYNTHETIC','assets_sha256':'SYNTHETIC'})
        self.assertEqual(host.reasons,['team_layout_corrected_no_entry'])
        self.assertEqual(len(order),4);self.assertEqual(len({x[1] for x in order}),4)
        st=self.r._state();self.assertEqual(st['cursor'],0);self.assertEqual(len(st['team_formation_commits']),1)
        self.assertEqual(st['supervised_trial']['leaves']['team_swap_slots'],1)
        self.assertEqual(st['supervised_trial']['leaves']['team_confirm_formation'],1)

    def test_unchanged_drag_poststate_not_success_and_STOP_blocks_confirmation(self):
        self.opened();a=self.r.prepare_team(self.frame('team_swap_slots'),'team_swap_slots')['action'];self.r.dispatch_entry(a['action_id'])
        self.r.observe_entry(self.frame(after=False))
        self.assertEqual(self.r.entry_session.state['phase'],'paused')
        self.assertIsNotNone(self.r.entry_session.state['pending'])
        self.r.stop()
        with self.assertRaises(Exception):self.r.prepare_team(self.frame('team_confirm_formation',True),'team_confirm_formation')

    def test_verified_drag_checkpoint_grants_only_confirmation(self):
        from unittest.mock import patch
        from owned_team_loop import install
        self.opened()
        self.r.entry_session.state['observed_formation_slots']=self.frame(after=True)['team_slots']
        a=deepcopy(self.r._state()['supervised_trial']['authorization'])
        a.update(leaf_limits={'team_confirm_formation':1},max_inputs=1)
        grants=dict(team_edits=[{'kind':'swap_slots','slots':[1,2]}],trial=a)
        with patch.object(self.r,'authorize_trial') as authorize:
            install(self.r,grants);authorize.assert_called_once_with(a)
            a['leaf_limits']['team_swap_slots']=1;a['max_inputs']=2
            with self.assertRaisesRegex(ValueError,'exact_remaining'):install(self.r,grants)
            self.assertEqual(authorize.call_count,1)

    def test_stopped_open_effect_original_request_commit_and_same_attempt_continuation(self):
        self.stopped_effect('team_change_formation')

    def test_stopped_drag_checkpoint_continues_to_confirmation_without_drag_replay(self):
        self.stopped_effect('team_swap_slots')

    def test_stopped_confirmation_advances_generations_once_preserves_parent(self):
        self.stopped_effect('team_confirm_formation')

    def stopped_effect(self,kind):
        from owned_task_loop import record
        from task_bootstrap import write
        from execution_pages import digest
        from execution_entry_reconcile import review_selection,commit_selection,SCHEMA
        if kind in ('team_swap_slots','team_confirm_formation'):self.opened()
        if kind=='team_confirm_formation':
            drag=self.r.prepare_team(self.frame('team_swap_slots'),'team_swap_slots')['action'];self.r.dispatch_entry(drag['action_id'])
            self.r.observe_entry(self.frame(after=True))
        f=self.frame(kind,after=kind=='team_confirm_formation') if kind!='team_change_formation' else self.initial
        a=self.r.prepare_team(f,kind)['action'];self.r.dispatch_entry(a['action_id'])
        post=self.r.capture('fake-configuration-after-open')
        record(self.r,'team_after_input_captured',action=self.r.entry_session.state['pending'],frame=post,effect_verified=False)
        task=self.r._state()['task_id'];self.r.stop();self.r.session.disconnect();self.x.service.stop_task(task)
        write(self.x.service.directory/'session-host/state.json',dict(task_id=task,phase='stopped',owner_released=True,lease_held=False,device_connected=False))
        st=self.r._state();path=Path(st['entry_session_path'])/'state.json';raw=path.read_bytes();pending=json.loads(raw)['pending'];rid=uuid.uuid4().hex
        request=self.x.service.request_entry_effect_reconciliation(task,rid,a['action_id'],digest(pending),'OFFLINE','SYNTHETIC-preparation')
        owner=self.f.factory(install=str(self.f.c.root),instance=2,directory=self.x.service.path(task)/'review-current',command_timeout_seconds=5,
            binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1',deadline=None)
        frame=owner.capture();now=self.f.c.now()
        scope=dict(schema=SCHEMA,review_id=rid,task_binding=request['task_binding'],scope=self.r.scope,action_id=a['action_id'],
            entry_sha256=hashlib.sha256(raw).hexdigest(),operator='OFFLINE',authorization_ref='SYNTHETIC-preparation',expires=dict(now,now_ms=now['now_ms']+30000))
        def reader(path,plan,reference):
            sha=hashlib.sha256(Path(path).read_bytes()).hexdigest()
            ids=[605200,505500,1001800,205400,106500,1102200] if kind!='team_change_formation' else [505500,605200,1001800,205400,106500,1102200]
            return dict(source_png_sha256=sha,scene='team_confirmation' if kind=='team_confirm_formation' else 'team_formation_configuration',team_slots=[dict(slot=i+1,svt_id=v,is_support=True if i==3 else None)
                for i,v in enumerate(ids)],evidence={k:dict(current_png_sha256=sha,roi=[1,2,3,4],method='SYNTHETIC') for k in ('scene','team_slots')})
        self.assertEqual(review_selection(self.r.bridge,owner,frame,scope,fixture_reader=reader)['status'],'effect_verified')
        receipt=commit_selection(self.r.bridge,rid)
        self.assertEqual(receipt['after_state']['phase'],'team' if kind=='team_confirm_formation' else 'team_preparation')
        self.assertEqual(commit_selection(self.r.bridge,rid),receipt)
        self.assertEqual(path.read_bytes(),raw);owner.disconnect()
        result=self.x.service.create_entry_continuation(task,rid,'continue-config')
        self.assertEqual(result['status'],'continuation_created',result)
        child=self.x.service._bridge(result['target_task_id']).get_state()
        self.assertEqual(child['quest_attempt_id'],st['quest_attempt_id']);self.assertEqual(child['cursor'],0)
        if kind=='team_swap_slots':
            entry=json.loads((Path(child['entry_session_path'])/'state.json').read_bytes())
            self.assertEqual([r['svt_id'] for r in entry['observed_formation_slots']][:2],[605200,505500])
            self.assertEqual(child['party_generation'],st['party_generation'])
        if kind=='team_confirm_formation':
            self.assertEqual(child['party_generation'],st['party_generation']+1)
            self.assertEqual(child['card_generation'],st['card_generation']+1)
            self.assertEqual(len(child['team_formation_commits']),1)
            from execution_entry_reconcile import checkpoint_context_matches
            committed=self.r.bridge.get_state();r=committed['entry_effect_reconciliations'][rid]
            wrong=deepcopy(r);wrong['verified_checkpoint']['entry_state']['context']['identity_generation']+=1
            self.assertFalse(checkpoint_context_matches(committed,json.loads(raw),wrong))

if __name__=='__main__':unittest.main()
