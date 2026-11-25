from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from plan_editor import PlanEditor
from enemy_editor import contexts,matching,set_target
from enemy_targets import diagnostics,bind_plan
from turn_plan import load_plan,new_plan,validate
from test_enemy_retirement import enemy_plan
from script_input import confirm_imported_draft,import_confirmation_valid

ROOT=Path(__file__).parent
BASE=ROOT/'plans/alice-max-t1-test-1.0.json'


class EnemyPanelTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.env=patch.dict(os.environ,{'FGO_UI_OFFLINE':'1','CHALDEA_TASK_ROOT':self.tmp.name});self.env.start()
        self.win=tk.Tk();self.win.withdraw();self.raw=BASE.read_bytes()
        self.e=PlanEditor(self.win,ROOT,enemy_plan());self.panel=self.e.enemy_panel
    def tearDown(self):
        self.win.destroy();self.env.stop();self.assertEqual(BASE.read_bytes(),self.raw)
    def context(self,purpose,ref=None):
        self.e.enemy_context(purpose,ref);return self.panel.context()

    def test_independent_radio_skill_attack_and_break_save_reload(self):
        e=self.e;self.context('skill','cast');self.panel.interaction.set('独立选人窗');self.panel.choose('foe-a')
        self.context('attack');self.panel.choose('foe-b')
        self.context('break_check');self.panel.choose('foe-b')
        tid=e.plan['turns'][0]['turn_id'];rows=e.plan['enemy_targets']['selections']
        self.assertEqual({s['purpose']:s['enemy_ref'] for s in rows},{'attack':'foe-b','skill':'foe-a','break_check':'foe-b'})
        self.assertTrue(e.plan['turns'][0]['result_requirements']['require_break']);self.assertIsNone(e.plan['turns'][0]['result_requirements']['break_target'])
        out=Path(self.tmp.name)/'saved.json'
        with patch('plan_editor.filedialog.asksaveasfilename',return_value=str(out)):self.assertTrue(e.save(bind_enemy=True))
        p=load_plan(out);self.assertEqual(p,e.plan);self.assertEqual(diagnostics(p,'configuration'),[])
        from execution_plan import plan_preflight
        from script_input import digest
        r=plan_preflight(p,dict(first_turn=1,last_turn=1,plan_sha256=digest(p)))
        self.assertTrue(any(d['code']=='enemy_targets_consumer_pending' for d in r['diagnostics']))

    def test_edit_cancel_undo_and_same_name_ids(self):
        before=deepcopy(self.e.plan);d=self.panel.edit_enemy('foe-a');d['name'].set('cancelled');d['window'].destroy();self.assertEqual(self.e.plan,before)
        d=self.panel.edit_enemy('foe-a');d['name'].set('foe-b');d['display_class'].set('Saber');d['apply']()
        self.assertEqual(self.e.plan['enemy_targets']['enemies'][0]['enemy_id'],'foe-a')
        self.assertEqual(self.e.plan['enemy_targets']['enemies'][0]['display_class'],'Saber')
        self.e.undo(-1);self.assertEqual(self.e.plan,before)

    def test_referenced_delete_lists_paths_and_cancel_keeps_plan(self):
        before=deepcopy(self.e.plan);self.panel.delete_enemy('foe-a')
        windows=[w for w in self.e.winfo_children() if isinstance(w,tk.Toplevel)]
        self.assertTrue(windows);self.assertIn('敌人仍被引用',windows[-1].title())
        windows[-1].destroy();self.assertEqual(self.e.plan,before)

    def test_new_document_default_one_old_loading_has_no_side_effects(self):
        old=load_plan(BASE);self.e.plan=deepcopy(old);self.e.title_var.set(old['title']);self.e.refresh_turns();self.e.commit();self.assertEqual(self.e.plan,old)
        self.e.saved=json.dumps(self.e.plan,sort_keys=True,ensure_ascii=False)
        d=self.e.new_document();d['count'].set('1');d['apply']()
        self.assertEqual(len(self.e.plan['enemy_targets']['enemies']),1)
        self.assertEqual(self.panel.choice_var.get(),'')

    def test_duplicate_turn_maps_skill_and_group_target_ids(self):
        e=self.e;g=e.plan['turns'][0]['groups'][0]['group_id'];c=('attack','attack',g)
        e.plan=set_target(e.plan,0,c,'foe-a');e.show_turn();source=deepcopy(e.plan['turns'][0])
        e.turn_operation('duplicate');new=e.plan['turns'][1]
        targets=[s for s in e.plan['enemy_targets']['selections'] if s['turn_id']==new['turn_id']]
        self.assertEqual(len(targets),3)
        self.assertEqual(next(s['scope']['action_ref'] for s in targets if s['purpose']=='skill'),new['regular_actions'][0]['action_id'])
        self.assertEqual(next(s['scope']['group_ref'] for s in targets if s['scope']['kind']=='attack'),new['groups'][0]['group_id'])
        self.assertNotEqual(source['regular_actions'][0]['action_id'],new['regular_actions'][0]['action_id'])
        e.undo(-1);self.assertEqual(len(e.plan['turns']),1)

    def test_wave_change_keeps_reference_and_blocks_mismatch(self):
        self.e.wave_var.set('2');self.e.commit();self.e.show_turn()
        self.assertEqual(self.e.plan['enemy_targets']['selections'][0]['enemy_ref'],'foe-b')
        self.assertTrue(any(d['path'].endswith('wave') for d in diagnostics(self.e.plan,'configuration')))

    def test_pending_skill_interaction_and_all_effect_do_not_guess(self):
        self.context('skill','cast');self.panel.interaction.set('待确认');self.panel.choose('foe-a')
        self.assertIsNone(matching(self.e.plan,0,self.panel.context())[0]['interaction'])
        self.panel.effect.set('全体');self.panel.apply_mode();s=matching(self.e.plan,0,self.panel.context())[0]
        self.assertIsNone(s['enemy_ref']);self.assertEqual(s['interaction'],'no_target')
        self.context('attack');self.assertEqual(self.panel.choice_var.get(),'foe-b')

    def test_import_confirmation_invalidates_on_edit_and_never_auto_confirms(self):
        p=deepcopy(self.e.plan);p['script_input']=dict(requires_user_confirmation=True,source_text='synthetic',review_status='applied_by_player')
        self.e.plan=confirm_imported_draft(bind_plan(p));self.e.show_turn();self.assertTrue(import_confirmation_valid(self.e.plan))
        self.context('attack');self.panel.choose('foe-a');self.assertFalse(import_confirmation_valid(self.e.plan))
        out=Path(self.tmp.name)/'review.json'
        with patch('plan_editor.filedialog.asksaveasfilename',return_value=str(out)):self.e.save(bind_enemy=True)
        self.assertFalse(import_confirmation_valid(self.e.plan))

    def test_retirement_entry_is_pending_current_turn_and_not_prediction(self):
        d=self.panel.retirement();d['retire'].set('guard · member1')
        d['enter'].set('caster · member2');d['apply']()
        r=self.e.plan['status_rules']['rules'][-1]
        self.assertEqual(r['checkpoint']['turn_id'],self.e.plan['turns'][0]['turn_id']);self.assertIsNone(r['enabled'])
        self.assertIsNone(r['recovery']['checkpoint_ref']);self.assertEqual(r['condition']['children'][1]['slot_policy'],'pending')
        self.assertEqual(self.e.plan['status_rules']['schema_version'],'automata-status-rules-2')
        validate(self.e.plan)

    def test_six_second_row_and_other_wave_independent_targets(self):
        from enemy_targets import add_enemy
        p=self.e.plan
        for i in range(3,7):p=add_enemy(p,'同名怪',1,'initial')
        p=add_enemy(p,'Wave2',2,'initial');p=add_enemy(p,'增援',1,'later')
        self.e.plan=p;self.e.show_turn();panel=self.panel;panel.show_other.set(True);panel.reload()
        ids=[r['enemy_id'] for r in p['enemy_targets']['enemies']]
        self.assertEqual(panel.layout_count,6)
        self.assertEqual(panel.radio_buttons[ids[5]].master.grid_info()['row'],1)
        self.assertEqual(panel.radio_buttons[ids[6]].cget('state'),'disabled')
        self.context('skill','cast');panel.interaction.set('独立选人窗');panel.choose(ids[3])
        self.context('attack');panel.choose(ids[4])
        self.context('break_check');panel.choose(ids[5])
        self.assertEqual({s['purpose']:s['enemy_ref'] for s in self.e.plan['enemy_targets']['selections']},dict(skill=ids[3],attack=ids[4],break_check=ids[5]))
        panel.batch.set('later');panel.reload();self.assertEqual(panel.layout_count,1)
        self.assertEqual(panel.radio_buttons[ids[0]].cget('state'),'disabled')
        before=deepcopy(self.e.plan)
        with patch.object(self.e,'error'):panel.choose(ids[0])
        self.assertEqual(self.e.plan,before)

    def test_single_unique_policy_is_explicit_and_over_six_blocks(self):
        from enemy_targets import add_enemy
        self.context('attack');self.panel.policy.set('仅现场可靠唯一时免索敌');self.panel.choose('foe-b')
        self.assertEqual(matching(self.e.plan,0,self.panel.context())[0]['policy'],'game_auto_unique')
        # Policy is an intent requiring live uniqueness, never inferred from list size.
        p=self.e.plan
        for i in range(5):p=add_enemy(p,'extra',1,'initial')
        self.e.plan=p;self.e.show_turn();before=deepcopy(p)
        with patch.object(self.e,'error') as error:self.panel.choose('foe-a');self.assertTrue(error.called)
        self.assertEqual(self.e.plan,before)

    def test_state_target_on_sixth_enemy_does_not_override_attack_skill_or_break(self):
        from enemy_targets import add_enemy
        from status_editor import blank_rule,store_rule
        p=self.e.plan
        for i in range(4):p=add_enemy(p,'same',1,'initial')
        ident=p['enemy_targets']['enemies'][-1]['enemy_id'];r=blank_rule(p,0)
        r['target']=dict(side='enemy',role_ref=ident,entity_ref=None)
        p=store_rule(p,r);self.e.plan=p;self.e.show_turn()
        self.context('break_check');self.panel.choose('foe-b')
        before=deepcopy(self.e.plan['enemy_targets']['selections'])
        self.context('status_check',r['rule_id']);self.panel.choose(ident)
        after=self.e.plan['enemy_targets']['selections']
        self.assertEqual([s for s in after if s['purpose']!='status_check'],before)
        self.assertEqual(next(s for s in after if s['purpose']=='status_check')['enemy_ref'],ident)


if __name__=='__main__':unittest.main()
