"""Synthetic original-owner transitions: support -> equipment -> entry."""
from copy import deepcopy
from unittest.mock import Mock,patch
import unittest
import test_owned_task_loop as fixtures
import test_field_integration01 as integration
from owned_task_loop import consume_native,current_team_continuity,project_current_team,project_support


class SelectionEquipmentTests(unittest.TestCase):
    setUp=fixtures.LocalTests.setUp;tearDown=fixtures.LocalTests.tearDown
    session=fixtures.LocalTests.session;build=fixtures.LocalTests.build
    bind=fixtures.LocalTests.bind;frame=fixtures.LocalTests.frame;nav=fixtures.LocalTests.nav
    good=fixtures.LocalTests.good;authorization=fixtures.LocalTests.authorization
    start_entry=fixtures.LocalTests.start_entry

    def now(self):return dict(fixtures.LocalTests.now(self),source='synthetic-clock')

    def selected_team(self,historical_parent=False):
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        if historical_parent:
            with self.r.bridge.store.transaction() as db:
                state=self.r.bridge.store.state(db);state['continuation_parent']={'task_id':'previous-owner'}
                state.pop('continuation_checkpoint',None);self.r.bridge.store.save(db,state)
        consume_native(self.r,self.nav('support_list','select_support'))
        action=deepcopy(self.r.entry_session.state['pending']);selected=self.good()
        f=self.nav('team_confirmation',mystic_code=None)
        slots=[dict(slot=m['initial_slot'],atlas_id=m['data_ref']['svt_id'],
            support=m['data_ref']['svt_id']==selected['values']['servant_id'],
            class_name=selected['values'].get('class_name')) for m in self.plan['party']]
        support=next(row for row in slots if row['support'])
        f['team_report']=dict(version='synthetic-Team-reader',scene='team_confirmation',slots=slots,
            frame_sha256=f['owned_frame']['sha256'],start_control=dict(value=True,box=[900,600,200,80]))
        pixel_selected=deepcopy(selected)
        pixel_selected['values']={k:selected['values'].get(k) for k in ('servant_id','class_name')}
        pixel_selected['field_evidence_ids']={k:f['owned_frame']['sha256'] for k in pixel_selected['values']}
        f['selection_continuity']=dict(status='candidate',selected_support=pixel_selected,
            action_id=action['action_id'],team_slot=support['slot'],policy_at_selection=dict(row=selected,
            source_frame_id=action['frame_id'],select_action_id=action['action_id'],
            semantics='synthetic original selected-row fields; not current Team pixels'))
        result=consume_native(self.r,f)
        self.assertEqual(result['result']['reason'],'mystic_code_observation_required')
        return f

    def equipment_frame(self,scene,role=None):
        f=self.nav(scene,mystic_code=None if scene=='team_confirmation' and role else
            {k:self.plan['mystic_code'][k] for k in ('id','level')})
        if role:
            f['purpose']='team_preparation_only_no_entry_or_battle_commit'
            f['controls']=[dict(role=role,frame_id=f['frame_id'],rect=[10,20,30,40],
                evidence_id='synthetic-caption',enabled=True,
                binding=dict(quest_identity=f['quest_identity'],party_generation=self.r._state()['party_generation'],
                    quest_attempt_id=self.r.task_binding['quest_attempt_id']))]
        if f['mystic_code'] is not None:f.setdefault('field_evidence',{})['mystic_code']=f['frame_id']
        return f
    def test_selected_team_waits_for_equipment_without_pausing_or_entering(self):
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        consume_native(self.r,self.nav('support_list','select_support'))
        result=consume_native(self.r,self.nav('team_confirmation','enter_quest',mystic_code=None))
        self.assertEqual(result['result']['reason'],'mystic_code_observation_required')
        self.assertEqual(self.r.entry_session.state['phase'],'team')
        self.assertIsNone(self.r.entry_session.state['pending'])
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_wrong_equipment_still_pauses(self):
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        consume_native(self.r,self.nav('support_list','select_support'))
        result=consume_native(self.r,self.nav('team_confirmation','enter_quest',mystic_code=dict(id=1,level=1)))
        self.assertEqual(result['result']['reason'],'mystic_code_not_verified')
        self.assertEqual(self.r.entry_session.state['phase'],'paused')
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_same_owner_selected_team_can_open_equipment_without_new_task(self):
        self.selected_team()
        result=consume_native(self.r,self.equipment_frame('team_confirmation','team_open_master_equipment'))
        self.assertEqual(result['stage'],'master_open')
        self.assertEqual(self.r.entry_session.state['pending']['dispatch_state'],'awaiting_effect')
        self.assertEqual(sum('tap' in c for c in self.fake.calls),2)

    def test_current_owner_selection_allows_equipment_despite_historical_parent(self):
        self.selected_team(historical_parent=True)
        result=consume_native(self.r,self.equipment_frame('team_confirmation','team_open_master_equipment'))
        self.assertEqual(result['stage'],'master_open')
        self.assertEqual(sum('tap' in c for c in self.fake.calls),2)

    def test_last_support_alone_and_other_owner_proof_cannot_authorize_equipment(self):
        self.selected_team();proof=deepcopy(self.r._state()['entry_selected_team'])
        for change in ('missing','owner','context'):
            with self.subTest(change=change),self.r.bridge.store.transaction() as db:
                state=self.r.bridge.store.state(db);p=deepcopy(proof)
                if change=='missing':state.pop('entry_selected_team')
                else:
                    if change=='owner':p['owner']={'different-owner':True}
                    else:p['entry_context']['quest_attempt_id']='different-attempt'
                    state['entry_selected_team']=p
                self.r.bridge.store.save(db,state)
            with self.assertRaisesRegex(ValueError,'verified_continuation_required'):
                consume_native(self.r,self.equipment_frame('team_confirmation','team_open_master_equipment'))
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_wrong_candidate_without_equipment_cannot_become_completed_selection(self):
        self.build();self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        consume_native(self.r,self.nav('support_list','select_support'))
        other=self.good();other['candidate_id']='other-friend'
        result=consume_native(self.r,self.nav('team_confirmation',mystic_code=None,selected_support=other))
        self.assertEqual(result['result']['reason'],'borrowed_candidate_changed')
        self.assertNotIn('entry_selected_team',self.r._state())
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)

    def test_master_return_keeps_original_proof_and_current_team_can_prepare_entry(self):
        original=self.selected_team(historical_parent=True);proof=deepcopy(self.r._state()['entry_selected_team'])
        consume_native(self.r,self.equipment_frame('team_confirmation','team_open_master_equipment'))
        consume_native(self.r,self.equipment_frame('team_master_equipment_details'))
        consume_native(self.r,self.equipment_frame('team_master_equipment_details','team_return_master_equipment'))
        result=consume_native(self.r,self.equipment_frame('team_confirmation'))
        self.assertEqual(result['result']['reason'],'team_preparation_effect_verified_no_automatic_entry')
        self.assertIsNone(self.r.entry_session.state['pending'])
        self.assertEqual(self.r._state()['entry_selected_team'],proof)
        f=self.equipment_frame('team_confirmation');raw=f['owned_frame'];report=deepcopy(original['team_report'])
        report['frame_sha256']=raw['sha256']
        reader=Mock();reader.analyze.return_value=report
        with patch('execution_entry_reconcile.load_reader',return_value=(reader,{'source':'synthetic-reader'})),\
                patch('team_native_projection03_v1.native_source_evidence',return_value={'source':'synthetic-native'}):
            current=project_current_team(self.r,raw)
        self.assertEqual(current['selected_support']['candidate_id'],self.good()['candidate_id'])
        self.assertEqual(current['selected_support']['values'],self.good()['values'])
        self.assertEqual(current['selection_continuity']['verified_selection_frame_id'],original['frame_id'])
        self.assertEqual(current['selection_continuity']['current_team_frame_id'],raw['frame_id'])
        self.assertFalse(current['mystic_code_basis']['current_pixels'])
        self.assertEqual(current['controls'][0]['role'],'enter_quest')
        # Only model an already checked registry permission here; do not spend
        # resources or dispatch entry from synthetic AP/quest evidence.
        current.update(quest_identity=f['quest_identity'],source='synthetic_test_double')
        with patch('execution_trial.normal_entry_authority',return_value={'authorization_id':'synthetic-registry'}):
            ready=self.r.observe_entry(current)
        self.assertEqual(ready['action']['kind'],'enter_quest')
        self.assertEqual(sum('tap' in c for c in self.fake.calls),3)

    def test_current_team_requires_same_unique_support_identity_slot_and_owner(self):
        original=self.selected_team();f=self.equipment_frame('team_confirmation');raw=f['owned_frame']
        report=deepcopy(original['team_report']);report['frame_sha256']=raw['sha256']
        good=current_team_continuity(self.r,report,raw)
        self.assertEqual(good['status'],'candidate')
        for change in ('identity','slot','duplicate','missing','device','time','pixel-proof'):
            with self.subTest(change=change):
                current=deepcopy(report);frame=deepcopy(raw)
                row=next(r for r in current['slots'] if r['support'])
                if change=='identity':row['atlas_id']=-1
                elif change=='slot':row['slot']+=1
                elif change=='duplicate':current['slots'].append(deepcopy(row))
                elif change=='missing':row['support']=None
                elif change=='device':frame['binding']['serial']='other-device'
                elif change=='time':frame['capture_started']=deepcopy(original['owned_frame']['capture_started'])
                else:
                    with self.r.bridge.store.transaction() as db:
                        state=self.r.bridge.store.state(db)
                        state['entry_selected_team']['native_observation'].pop('selection_continuity')
                        self.r.bridge.store.save(db,state)
                result=current_team_continuity(self.r,current,frame)
                self.assertEqual(result['status'],'unknown');self.assertIsNone(result['selected_support'])
        self.assertIsNone(self.r.entry_session.state['pending'])
        self.assertEqual(sum('tap' in c for c in self.fake.calls),1)


class EquipmentOpenTests(unittest.TestCase):
    setUp=integration.PublicMasterReturn.setUp
    frame=integration.PublicMasterReturn.frame

    def test_host_opens_equipment_once_then_waits_for_its_effect(self):
        before=self.r._state();n=sum('tap' in c for c in self.f.fake.calls)
        result=consume_native(self.r,self.initial)
        self.assertEqual(result['stage'],'master_open')
        self.assertEqual(self.r.entry_session.state['pending']['kind'],'team_open_master_equipment')
        self.assertEqual(sum('tap' in c for c in self.f.fake.calls),n+1)
        effect=consume_native(self.r,self.frame('team_master_equipment_details'))
        self.assertEqual(effect['result']['reason'],'team_preparation_effect_verified_no_automatic_entry')
        self.assertEqual(sum('tap' in c for c in self.f.fake.calls),n+1)
        self.assertEqual(self.r._state()['cursor'],before['cursor'])
        self.assertEqual(self.r._state()['used_actions'],before['used_actions'])

    def test_equipment_projection_uses_existing_fixed_preparation_reader(self):
        with patch('current_t1_publication01.route',return_value=('team',None)),patch('current_t1_publication01.publish') as publication,\
                patch('owned_team_loop.reader',return_value=('fixed-reader','fixed-pins')),\
                patch('owned_team_loop.preparation_projection',return_value='projected') as project:
            result=project_support(self.r,{'frame_id':'fixture'},'mumu_native_rgba_v1',{})
        self.assertEqual(result,'projected')
        publication.assert_not_called()
        project.assert_called_once_with(self.r,{'frame_id':'fixture'},'fixed-reader','fixed-pins','team_open_master_equipment')

    def test_known_equipment_team_uses_original_team_projection_only(self):
        self.r.entry_session.state['observed_mystic_code']={'id':210,'level':10}
        with patch('current_t1_publication01.route',return_value=('team',None)),\
                patch('current_t1_publication01.publish') as publication,\
                patch('owned_task_loop.project_current_team',return_value='current-team') as project:
            result=project_support(self.r,{'frame_id':'fixture'},'mumu_native_rgba_v1',{})
        self.assertEqual(result,'current-team');publication.assert_not_called()
        project.assert_called_once_with(self.r,{'frame_id':'fixture'})

    def test_preparation_reader_loads_without_mocking_its_interface(self):
        from owned_team_loop import reader,native_preparation_projection
        from team_preparation03_v1 import TeamPreparation03
        vision,pins=reader();projection,native_pins=native_preparation_projection()
        self.assertIs(type(vision),TeamPreparation03)
        self.assertEqual(vision.assets_sha256,pins['assets_sha256'])
        self.assertEqual(projection.ROLES[0],'team_open_master_equipment')

    def test_stop_prevents_opening(self):
        self.r.stop();n=sum('tap' in c for c in self.f.fake.calls)
        with self.assertRaises(Exception):consume_native(self.r,self.initial)
        self.assertEqual(sum('tap' in c for c in self.f.fake.calls),n)

    def test_formal_review_checkpoint_retains_selection_pixels_after_master_return(self):
        checkpoint=deepcopy(self.r._state()['continuation_checkpoint'])
        completed=checkpoint['verified_checkpoint']['entry_state']['completed_selection_effects']
        proof=next(iter(completed.values()))['selection_proof']
        self.assertEqual(proof['evidence_kind'],'synthetic_test_double')
        consume_native(self.r,self.initial)
        consume_native(self.r,self.frame('team_master_equipment_details'))
        consume_native(self.r,self.frame('team_master_equipment_details',True))
        consume_native(self.r,self.frame('team_confirmation'))
        raw=self.frame('team_confirmation')['owned_frame'];support=proof['report']['selected_support']
        report=dict(frame_sha256=raw['sha256'],slots=[dict(support=True,slot=support['slot'],
            atlas_id=support['servant_id'],class_name=None)])
        result=current_team_continuity(self.r,report,raw)
        self.assertEqual(result['status'],'candidate')
        self.assertEqual(result['reason'],'current_SUPPORT_matches_formally_committed_selection')
        self.assertEqual(result['verified_selection_frame_id'],proof['frame']['frame_id'])
        self.assertEqual(result['policy_at_selection']['row'],self.r.entry_session.state['last_support'])
        self.assertEqual(self.r._state()['continuation_checkpoint'],checkpoint)
        report['slots'][0]['slot']+=1
        self.assertIsNone(current_team_continuity(self.r,report,raw)['selected_support'])
        self.assertIsNone(self.r.entry_session.state['pending'])

    def test_general_host_saves_returned_master_poststate_before_projection_failure(self):
        import threading
        from types import SimpleNamespace
        from owned_task_loop import run
        consume_native(self.r,self.initial);pending=deepcopy(self.r.entry_session.state['pending'])
        n=sum('tap' in c for c in self.f.fake.calls)
        host=SimpleNamespace(stopping=threading.Event(),phase='active',_pause=Mock())
        scope=dict(permission='supervised_native_steps',max_frames=1)
        with patch('task_bootstrap.prepare_local_grants',return_value={'trial':{}}),patch('task_bootstrap.validate_scope'),\
                patch('owned_task_loop.setup'),patch('owned_task_loop.capture_context_reason',return_value=None),\
                patch('owned_task_loop.project_support',side_effect=ValueError('current_fields_unknown')):
            with self.assertRaisesRegex(ValueError,'current_fields_unknown'):
                run(self.r,host,None,'offline-task',scope,Mock())
        receipt=self.r._state()['local_execution_receipt']
        self.assertEqual(receipt['event'],'team_after_input_captured')
        self.assertEqual(receipt['action'],pending);self.assertFalse(receipt['effect_verified'])
        self.assertEqual(receipt['post_frame_number'],1)
        self.assertEqual(self.r.entry_session.state['pending'],pending)
        self.assertEqual(sum('tap' in c for c in self.f.fake.calls),n)


if __name__=='__main__':unittest.main()
