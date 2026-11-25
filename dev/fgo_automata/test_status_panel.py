from copy import deepcopy
import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
from plan_editor import PlanEditor
from turn_plan import load_plan
from status_editor import store_rule,blank_rule,remove_rule
from status_panel import BuffPicker
from status_rules import VERSION,VERSION2,diagnostics
from script_input import import_confirmation_valid
from test_enemy_retirement import enemy_plan

ROOT=Path(__file__).parent


class StatusPanelTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{'FGO_UI_OFFLINE':'1'});self.env.start()
        self.win=tk.Tk();self.win.withdraw();self.e=PlanEditor(self.win,ROOT,enemy_plan())
    def tearDown(self):self.win.destroy();self.env.stop()
    def load(self,relative):
        self.e.plan=load_plan(ROOT/relative);self.e.title_var.set(self.e.plan['title']);self.e.index=0;self.e.refresh_turns()
    def test_all_four_official_pending_drafts_edit_unchanged_no_loss(self):
        for path in ['plans/status-rule-drafts/case-%s.json'%c for c in 'abc']+['plans/enemy-target-examples/case-d-pending.json']:
            self.load(path);before=deepcopy(self.e.plan);d=self.e.status_panel.edit(0);d.apply();self.assertEqual(self.e.plan,before)
    def test_rule_forms_save_reload_undo_and_binding_not_confirmation(self):
        p=self.e.plan;before=deepcopy(p);d=self.e.status_panel.edit()
        f=d.forms[0];f.fields[('intent',)].set('离线：技能后保留关键状态')
        f.fields[('checkpoint','event','kind')].set('after_skill_effect · 技能结算后');d.event_phase()
        f.fields[('checkpoint','event','action_ref')].set('cast')
        f.fields[('target','side')].set('ally · 我方')
        f.fields[('target','role_ref')].set('member1 · guard')
        d.node_form.fields[('op',)].set('retained · 保留')
        d.forms[1].fields[('requirements','max_age_ms')].set('250')
        d.forms[2].fields[('recovery','budget','mode')].set('limited · 有限次数')
        d.forms[2].fields[('recovery','budget','limit')].set('3')
        d.forms[2].fields[('recovery','already_effective_action_refs')].set('[]')
        d.apply();r=self.e.plan['status_rules']['rules'][0]
        self.assertEqual(r['condition']['op'],'retained');self.assertEqual(r['checkpoint']['phase'],'skill_resolution')
        self.assertEqual(r['recovery']['budget']['limit'],3);self.assertEqual(r['recovery']['already_effective_action_refs'],[])
        self.e.undo(-1);self.assertEqual(self.e.plan,before);self.e.undo(1)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'status.json'
            with patch('plan_editor.filedialog.asksaveasfilename',return_value=str(path)):self.assertTrue(self.e.save(bind_enemy=True))
            saved=deepcopy(self.e.plan)
            with patch('plan_editor.filedialog.askopenfilename',return_value=str(path)):self.e.open()
            self.assertEqual(self.e.plan,saved);self.assertFalse(import_confirmation_valid(self.e.plan))
        self.assertFalse(any(d['code']=='status_plan_binding' for d in diagnostics(self.e.plan,'configuration')))
    def test_unknown_tree_and_metadata_survive_known_leaf_edit_and_cancel(self):
        r=blank_rule(self.e.plan,0);r['condition']=dict(condition_id='root',op='all',future={'retain':1},children=[
            dict(condition_id='known',op='retained',state=None),dict(condition_id='unknown',op='future_condition',future=[{'opaque':True}])])
        self.e.plan=store_rule(self.e.plan,r);self.e.show_turn();before=deepcopy(self.e.plan)
        d=self.e.status_panel.edit(0);d.tree.selection_set('root/1');d.select_node();self.assertIsNone(d.node_form)
        d.tree.selection_set('root/0');d.select_node();d.node_form.fields[('op',)].set('not_added · 未新增实例');d.apply()
        after=self.e.plan['status_rules']['rules'][0]['condition']
        self.assertEqual(after['children'][1],r['condition']['children'][1]);self.assertEqual(after['future'],{'retain':1})
        self.assertEqual(after['children'][0]['op'],'not_added')
        original=deepcopy(self.e.plan);d=self.e.status_panel.edit(0);d.forms[0].fields[('intent',)].set('cancelled');d.win.destroy();self.assertEqual(self.e.plan,original)
    def test_v2_explicit_upgrade_cancel_preserves_v1_and_party_leaf_fields(self):
        self.load('plans/status-rule-drafts/case-a.json');before=deepcopy(self.e.plan)
        with patch('status_panel.messagebox.askyesno',return_value=False):self.e.status_panel.upgrade()
        self.assertEqual(self.e.plan,before)
        r=deepcopy(before['status_rules']['rules'][0]);r['condition'].update(op='member_in_front',member_ref='pending-member',slot_policy='pending')
        with self.assertRaisesRegex(ValueError,'v2'):store_rule(before,r,0)
        with patch('status_panel.messagebox.askyesno',return_value=True):self.e.status_panel.upgrade()
        self.assertEqual(self.e.plan['status_rules']['schema_version'],VERSION2)
        self.e.plan=store_rule(self.e.plan,r,0);self.e.show_turn();d=self.e.status_panel.edit(0)
        self.assertEqual(d.node_form.maps[('slot_policy',)]['any · 明确不限槽'],'any')
        d.node_form.fields[('slot_policy',)].set('exact · 指定');d.node_form.fields[('slot',)].set('2');d.apply()
        self.assertEqual(self.e.plan['status_rules']['rules'][0]['condition']['slot'],2)
    def test_catalog_exact_and_shared_icon_candidates_reference_only(self):
        d=self.e.status_panel.edit();b=BuffPicker(d);self.assertTrue(b.records)
        b.rows.selection_set(0);b.preview();record=deepcopy(b.current());b.apply(False)
        state=d.node['state'];self.assertEqual(state['definition_id'],record['buff_id']);self.assertNotIn('live_buff_id',state)
        b=BuffPicker(d);b.rows.selection_set(0);b.apply(True)
        self.assertEqual(d.node['state']['kind'],'candidate');self.assertIsNone(d.node['state']['definition_id'])
        self.assertTrue(d.node['state']['candidates']);d.apply()
    def test_diagnostic_locates_requirement_field_and_legacy_no_mutation(self):
        self.load('plans/status-rule-drafts/case-a.json');panel=self.e.status_panel
        i=next(i for i,d in enumerate(panel.rows) if d['path'].endswith('requirements.max_age_ms'))
        panel.table.selection_set(str(i));dialog=panel.locate()
        self.assertEqual(dialog.tabs.tab(dialog.tabs.select(),'text'),'证据与时限')
        dialog.win.destroy();self.load('plans/alice-max-t1-test-1.0.json');before=deepcopy(self.e.plan)
        self.e.status_panel.reload();self.e.commit();self.assertEqual(self.e.plan,before)
    def test_copy_turn_remaps_rule_recovery_actions_and_enemy_state_scope(self):
        r=blank_rule(self.e.plan,0);r['recovery'].update(already_effective_action_refs=[],replay_action_refs=['cast'])
        r['recovery']['perturbation'].update(action_refs=['cast'],group_refs=[self.e.plan['turns'][0]['groups'][0]['group_id']])
        self.e.plan=store_rule(self.e.plan,r);self.e.show_turn();self.e.turn_operation('duplicate')
        copied=self.e.plan['status_rules']['rules'][1];t=self.e.plan['turns'][1]
        self.assertEqual(copied['recovery']['replay_action_refs'],[t['regular_actions'][0]['action_id']])
        self.assertEqual(copied['recovery']['perturbation']['group_refs'],[t['groups'][0]['group_id']])
        self.assertIsNone(copied['checkpoint']['checkpoint_id']);self.assertEqual(copied['recovery']['window_status'],'pending')

    def test_explicit_import_confirmation_binds_final_saved_revision_and_edits_invalidate(self):
        self.e.plan['script_input']=dict(requires_user_confirmation=True,source_text='offline input',review_status='applied_by_player')
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'confirmed.json'
            with patch('status_panel.messagebox.askyesno',return_value=True),patch('plan_editor.filedialog.asksaveasfilename',return_value=str(path)):
                self.assertTrue(self.e.status_panel.confirm())
            self.assertTrue(import_confirmation_valid(load_plan(path)))
            d=self.e.enemy_panel.edit_enemy('foe-a');d['name'].set('edited');d['apply']()
            self.assertFalse(import_confirmation_valid(self.e.plan))

    def test_unknown_party_op_in_legacy_v1_is_readonly_preserved_not_implicitly_interpreted(self):
        r=blank_rule(self.e.plan,0);r['condition']=dict(condition_id='future',op='member_retired',future_data={'preserve':1})
        p=deepcopy(self.e.plan);p['status_rules']=dict(schema_version=VERSION,plan_binding=None,rules=[r])
        self.e.plan=p;self.e.show_turn();before=deepcopy(p)
        d=self.e.status_panel.edit(0);self.assertIsNone(d.node_form);d.apply();self.assertEqual(self.e.plan,before)

if __name__=='__main__':unittest.main()
