"""Original enter commit and explicit synthetic MC pixels; no live claims."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import tempfile,unittest
from unittest.mock import patch
import test_basic_demo01 as basic
import test_current_modal_fields01 as modal
from current_t1_fields03 import original_entry_master
from current_t1_events01 import _pixel
from t1_event_evidence03 import master_identity


class EnteredMasterTests(unittest.TestCase):
    def setUp(self):
        folder=Path(basic.__file__).parent/'evidence/battleprepare01/tmp';folder.mkdir(parents=True,exist_ok=True)
        p=patch.object(tempfile,'tempdir',str(folder.resolve()));p.start();self.addCleanup(p.stop)

    def test_original_enter_carries_equipment_after_entry_session_is_released(self):
        from quest_reentry import ReentrySession
        case=basic.BasicTests();case.setUp();self.addCleanup(case.doCleanups)
        original=ReentrySession.create_initial
        def prepared(*args,**kwargs):
            entry=original(*args,**kwargs)
            entry.state['observed_mystic_code']=dict(id=210,level=10);entry.save()
            return entry
        with patch.object(ReentrySession,'create_initial',side_effect=prepared):
            case.test_public_initial_support_team_entry_no_recovery()
        self.assertIsNone(case.r.entry_session)
        state=case.h.state();fact=original_entry_master(case.r,state)
        self.assertEqual(fact['value'],dict(id=210,level=10))
        self.assertEqual(fact['provenance'],'original_committed_entry_handoff')
        self.assertFalse(fact['current_pixels'])
        self.assertEqual(fact['entry_context']['quest_attempt_id'],state['quest_attempt_id'])
        self.assertNotEqual(fact['source_entry_context']['quest_attempt_id'],state['quest_attempt_id'])

    def fixture(self):
        f=modal.JoinTests().fixture('master_menu',{'master.skill.1.ready':True,'master.skill.1.enabled':True,'master.skill.1.control':True})
        state=f[2];state['turn_id']='fixture-turn'
        context={k:state[k] for k in ('session_id','plan_sha256','quest_attempt_id','party_generation','card_generation','wave','turn','turn_id')}
        old=dict(run_id=state['session_id'],quest_attempt_id='original-entry-attempt',identity_generation=2)
        state['battle_entry_handoff']=dict(status='prepared',after_context=context,
            entry_effect=dict(effect_verified=True,after_context=deepcopy(context),action=dict(kind='enter_quest',action_id='original-enter',context=old)),
            master_equipment=dict(value={'id':210,'level':10},current_pixels=False,basis='original_verified_entry_equipment',source_entry_context=old))
        return f

    def test_same_attempt_master_menu_and_effect_view_use_semantics_not_name_pixels(self):
        f=self.fixture();packet=modal.JoinTests().join(f)
        self.assertEqual(packet['fields']['mystic_code']['value']['id'],210)
        self.assertTrue(packet['fields']['skills']['value']['basic-skill-07']['available'])
        self.assertNotIn('master.id',packet['diagnostics']['calibrated_pixel']['values'])
        event=_pixel(packet,None)
        self.assertNotIn('master.id',event['values']);self.assertEqual(master_identity(event),210)
        self.assertEqual(event['semantic_facts']['mystic_code']['source']['provenance'],'original_committed_entry_handoff')
        # Party generations can change inside this quest; equipment was not changed.
        f[2]['party_generation']+=1
        self.assertEqual(original_entry_master(f[1],f[2])['value']['id'],210)

    def test_wrong_attempt_uncommitted_or_conflicting_visible_code_never_supply_master(self):
        for bad in ('attempt','uncommitted','source','visible'):
            f=self.fixture()
            if bad=='attempt':f[2]['quest_attempt_id']='other'
            elif bad=='uncommitted':f[2]['battle_entry_handoff']['entry_effect']['effect_verified']=False
            elif bad=='source':f[2]['battle_entry_handoff']['master_equipment']['source_entry_context']={'run_id':'wrong'}
            else:
                pixel=f[3]['diagnostics']['calibrated_pixel'];pixel['values']['master.id']=1
                pixel['evidence']['master.id']=deepcopy(pixel['evidence']['scene'])
            try:packet=modal.JoinTests().join(f)
            except ValueError as exc:
                self.assertEqual(bad,'visible');self.assertIn('conflicts',str(exc))
            else:self.assertIsNone(packet['fields']['mystic_code']['value'],bad)
