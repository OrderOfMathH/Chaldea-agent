import ast
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch
from PIL import Image

from catalog_picker import filter_servants, np_colors
from display_assets import AssetStore, permitted_url
from party_loadout import equipment_catalog, set_equipment, validate_condition, support_summary, loadout_issues
from visual_model import read_catalog, set_servant, video_sample
from turn_plan import new_plan, save_plan, load_plan
from plan_editor import PlanEditor
from loadout_dialogs import choose_equipment, support_dialog
from test_visual_workbench import button, widgets

ROOT=Path(__file__).parent


class UI05DataTests(unittest.TestCase):
    def setUp(self):
        self.catalog=read_catalog(ROOT)
        self.equips={r['id']:r for r in equipment_catalog(ROOT)['craft_essences']}

    def test_combined_filters_alias_id_np_unknown(self):
        rows=filter_servants(self.catalog,'棉被王','saber','5','B')
        self.assertIn(100100,[r['svt_id'] for r in rows])
        self.assertEqual(filter_servants(self.catalog,'棉被王','caster','5','B'),[])
        self.assertEqual([r['svt_id'] for r in filter_servants(self.catalog,'100100')],[100100])
        unknown=dict(self.catalog[100100],rarity=None,noble_phantasms=[])
        self.assertEqual(filter_servants({100100:unknown},rarity='未知',np_color='未知'),[unknown])
        for color in ('Q','A','B'):
            self.assertTrue(all(color in np_colors(r) for r in filter_servants(self.catalog,np_color=color)))

    def test_all_adopted_assets_hash_size_and_exact_references(self):
        manifest=json.loads((ROOT/'catalog/display-assets.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['conflicts'],[])
        for row in manifest['entries'].values():
            if not row.get('file'):continue
            path=ROOT/'catalog'/row['file'];raw=path.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),row['sha256'])
            with Image.open(io.BytesIO(raw)) as im:self.assertEqual(list(im.size),row['size'])
        for r in self.catalog.values():
            for asc,url in r['face_urls'].items():
                entry=manifest['entries'][url]
                self.assertIn(dict(svt_id=r['svt_id'],ascension=asc),entry['refs'])
                self.assertEqual(entry['region'],r['region']);self.assertTrue(entry['file'])

    def test_no_arbitrary_url_or_path(self):
        store=AssetStore(ROOT);self.addCleanup(setattr,store,'closed',True)
        for url in ('http://static.atlasacademy.io/JP/a.png','https://evil.test/JP/a.png',
                    'https://static.atlasacademy.io/JP/../a.png','https://static.atlasacademy.io/JP/a.png?secret=1'):
            self.assertFalse(permitted_url(url))
        with self.assertRaises(ValueError):store.path('../../outside.png')
        with self.assertRaises(ValueError):store.load('https://static.atlasacademy.io/JP/unknown.png',(40,40))

    def test_background_coalesces_and_offline_retry_and_invalid_images(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'catalog';path.mkdir()
            url='https://static.atlasacademy.io/JP/Faces/test.png'
            (path/'display-assets.json').write_text(json.dumps({'entries':{url:{'file':None}}}))
            stream=io.BytesIO();Image.new('RGB',(20,20),'red').save(stream,format='PNG')
            calls=[]
            class Response(io.BytesIO):
                def geturl(self):return url
            def opener(*a,**k):calls.append(threading.get_ident());time.sleep(.08);return Response(stream.getvalue())
            store=AssetStore(folder,opener);self.addCleanup(setattr,store,'closed',True);store.online=True
            started=time.monotonic()
            for _ in range(10):store.request(url,(40,40))
            store.request(url,(100,100))
            self.assertLess(time.monotonic()-started,.05)
            deadline=time.monotonic()+3
            while store.pending and time.monotonic()<deadline:store.drain();time.sleep(.02)
            self.assertFalse(store.pending);self.assertEqual(len(calls),1)
            self.assertNotEqual(calls[0],threading.get_ident())
            store.online=False;self.assertEqual(store.load(url,(30,30))[0].size,(30,30))
            store.online=True
            store.opener=lambda *a,**k:Response(b'not an image')
            with self.assertRaises(Exception):store.load(url,(30,30),refresh=True)
            self.assertEqual(store.load(url,(30,30))[0].size,(30,30)) # failed refresh keeps good file

    def test_roundtrip_unknowns_duplicates_six_turns_and_source_multislot(self):
        plan=video_sample(self.catalog)
        from turn_plan import resize_turns
        resize_turns(plan,6);before=deepcopy(plan['turns'])
        plan=set_servant(plan,'member3',self.catalog[605200],support=True)
        source={'equip1':{'id':123},'equip2':{'id':456},'equip3':{'id':789}}
        plan['party'][0]['source_chaldea']=source
        plan['future_extension']={'unknown':None}
        ce=next(iter(self.equips.values()))
        plan=set_equipment(plan,'member1',ce,None,None)
        self.assertNotIn('craft_essence',plan['party'][2]);self.assertEqual(plan['turns'],before)
        plan['support_conditions']={'mlb':{'mode':'unknown','value':None},'skill1':{'mode':'min','value':10},'np_level':{'mode':'any','value':None}}
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'plan.json';save_plan(plan,target);loaded=load_plan(target)
        self.assertEqual(loaded,plan);self.assertEqual(loaded['party'][0]['source_chaldea'],source)

    def test_equipment_bounds_support_modes_and_conflicts(self):
        plan=set_servant(new_plan(1),'member1',self.catalog[100100],support=True)
        ce=next(iter(self.equips.values()))
        for level in (0,ce['max_level']+1,True):
            with self.assertRaises(ValueError):set_equipment(plan,'member1',ce,level,None)
        for key,c in [('mlb',dict(mode='eq',value=0)),('skill1',dict(mode='min',value=11)),
                      ('np_level',dict(mode='unknown',value=0)),('servant_id',dict(mode='min',value=100100))]:
            with self.assertRaises(ValueError):validate_condition(key,c)
        plan['support_conditions']={'servant_id':dict(mode='eq',value=605200),'mlb':dict(mode='any',value=None)}
        self.assertTrue(any('冲突' in p for p in loadout_issues(plan)))
        self.assertIn('未接通',support_summary(plan,self.catalog,self.equips))

    def test_changed_identity_retains_actions_and_marks_review(self):
        plan=video_sample(self.catalog);before=deepcopy(plan['turns'])
        changed=set_servant(plan,'member2',self.catalog[100100])
        self.assertEqual(changed['turns'],before);self.assertTrue(changed['party'][1]['loadout_review_required'])

    def test_runtime_modules_parse_python36(self):
        for name in ('display_assets','catalog_picker','party_loadout','loadout_dialogs','visual_workbench','visual_model','turn_plan'):
            ast.parse((ROOT/(name+'.py')).read_text(encoding='utf-8'),feature_version=(3,6))


class UI05TkTests(unittest.TestCase):
    def setUp(self):
        self.offline=patch.dict(os.environ,{'FGO_UI_OFFLINE':'1'});self.offline.start()
        self.root=tk.Tk();self.root.withdraw();self.editor=PlanEditor(self.root,ROOT,video_sample(read_catalog(ROOT)))

    def tearDown(self):
        self.root.update_idletasks();self.root.destroy();self.offline.stop()

    def test_picker_no_results_paging_filter_and_unknown_support_preserved(self):
        p=self.editor.visual.choose('member1');self.assertEqual(p.selected_id,605200)
        p.query.set('impossible-unknown');p.search();self.assertEqual(len(p.tree.get_children()),0)
        self.assertEqual(str(p.use['state']),'disabled')
        p.clear();p.search();p.navigate(1);self.assertEqual(len(p.tree.get_children()),8)
        p.query.set('棉被王');p.class_name.set('saber');p.rarity.set('5');p.np_color.set('B');p.search()
        p.apply();self.assertEqual(self.editor.plan['party'][0]['data_ref']['svt_id'],100100)
        self.assertIsNone(self.editor.plan['party'][0]['is_support'])

    def test_ce_dialog_and_support_dialog_roundtrip(self):
        e=self.editor;p=choose_equipment(e.visual,'member1')
        # Default unknown level/MLB must remain unknown on saving a real record.
        p.apply();ce=e.plan['party'][0]['craft_essence'];self.assertIsNone(ce['level']);self.assertIsNone(ce['mlb'])
        d=support_dialog(e.visual)
        d['member'].set('member1 · 蛇女房')
        d['rows']['skill1'][0].set('至少');d['rows']['skill1'][1].set('10')
        d['rows']['mlb'][0].set('不限');d['preview']();d['apply']()
        self.assertTrue(e.plan['party'][0]['is_support']);self.assertEqual(e.plan['support_conditions']['skill1'],dict(mode='min',value=10))
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'roundtrip.json';save_plan(e.plan,target)
            self.assertEqual(load_plan(target),e.plan)

    def test_destroy_picker_during_background_load_and_next_dialog(self):
        p=self.editor.visual.choose('member1');p.query.set('a');p.win.destroy()
        for _ in range(15):self.root.update();time.sleep(.02)
        p=self.editor.visual.choose('member2');self.assertTrue(p.win.winfo_exists());p.win.destroy()


if __name__=='__main__':unittest.main()
