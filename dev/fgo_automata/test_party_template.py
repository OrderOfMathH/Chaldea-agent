from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest
from party_template import build
from party_loadout import equipment_catalog, sync_support_equipment
from turn_plan import load_plan, save_plan
import test_ui05
from loadout_dialogs import support_dialog, choose_equipment

ROOT=Path(__file__).parent


class TemplateTests(unittest.TestCase):
    def test_template_preserves_02_actions_and_original_file(self):
        path=ROOT/'plans/alice-max-t1-test-1.0.json';raw=path.read_bytes()
        source=load_plan(path);plan=build(ROOT)
        self.assertEqual(path.read_bytes(),raw)
        self.assertEqual(plan['ui_template_source']['sha256'],hashlib.sha256(raw).hexdigest())
        for key in source:
            if key not in ('plan_id','title','party','support_conditions','review_notes'):
                self.assertEqual(plan[key],source[key],key)
        self.assertEqual([m['data_ref']['svt_id'] for m in plan['party']],
                         [605200,505500,1001800,205400,106500,1102200])
        for old,new in zip(source['party'],plan['party']):
            self.assertEqual({k:v for k,v in new.items() if k!='craft_essence'},
                             {k:v for k,v in old.items() if k!='craft_essence'})
        ce=plan['party'][3]['craft_essence']
        self.assertEqual(ce['id'],9402100);self.assertIs(ce['mlb'],True)
        self.assertIsNone(ce['level']);self.assertIsNone(ce['bbc_ref'])
        rules=plan['support_conditions']
        self.assertEqual(rules['np_level'],dict(mode='min',value=5))
        self.assertEqual(rules['servant_level'],dict(mode='min',value=70))
        self.assertEqual(rules['relation'],dict(mode='eq',value='friend'))
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'saved.json';save_plan(plan,target)
            self.assertEqual(load_plan(target),plan)

    def test_sync_preserves_level_only_for_same_equipment(self):
        records={r['id']:r for r in equipment_catalog(ROOT)['craft_essences']}
        plan=build(ROOT);plan['party'][3]['craft_essence']['level']=80
        self.assertEqual(sync_support_equipment(plan,records)['party'][3]['craft_essence']['level'],80)
        plan['support_conditions']['mlb']=dict(mode='unknown',value=None)
        self.assertIsNone(sync_support_equipment(plan,records)['party'][3]['craft_essence']['mlb'])
        plan['support_conditions']['craft_essence_id']=dict(mode='any',value=None)
        self.assertEqual(sync_support_equipment(plan,records),plan)
        other=next(i for i in records if i!=9402100)
        plan['support_conditions']['craft_essence_id']=dict(mode='eq',value=other)
        self.assertIsNone(sync_support_equipment(plan,records)['party'][3]['craft_essence']['level'])


class TemplateTkTests(unittest.TestCase):
    setUp=test_ui05.UI05TkTests.setUp
    tearDown=test_ui05.UI05TkTests.tearDown
    def test_support_dialog_binds_equipment_and_alias_picker(self):
        e=self.editor;e.plan=build(ROOT);before=deepcopy(e.plan['turns']);e.show_turn()
        dialog=support_dialog(e.visual)
        self.assertEqual(dialog['rows']['np_level'][1].get(),'5')
        self.assertEqual(dialog['rows']['relation'][1].get(),'好友')
        dialog['apply']()
        self.assertEqual(e.plan['party'][3]['craft_essence']['id'],9402100)
        self.assertIs(e.plan['party'][3]['craft_essence']['mlb'],True)
        picker=choose_equipment(e.visual,'member4');picker.query.set('天堂之孔');picker.search()
        self.assertEqual(len(picker.tree.get_children()),1)
        picker.apply();self.assertEqual(e.plan['turns'],before)
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'saved.json';save_plan(e.plan,target)
            self.assertEqual(load_plan(target),e.plan)


if __name__=='__main__':unittest.main()
