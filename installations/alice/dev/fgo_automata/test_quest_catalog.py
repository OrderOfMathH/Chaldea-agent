"""Static quest version/provenance checks; no game process is used."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from quest_catalog import QuestCatalog, attach_quest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('build_quest_catalog', ROOT / 'tools' / 'build_quest_catalog.py')
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


class QuestCatalogTests(unittest.TestCase):
    def test_chinese_and_id_search_with_explicit_region(self):
        with QuestCatalog() as db:
            rows = db.search('94072598')['records']
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['quest_id'], 94072598)
            self.assertIn('大奥', rows[0]['name_cn'])
            self.assertGreater(db.search('大奥')['total'], 0)
            self.assertEqual(db.search('94072598', region='NA')['total'], 0)
            self.assertEqual(db.search("' OR 1=1 --")['total'], 0)

    def test_atlas_and_chaldea_sources_remain_separate(self):
        with QuestCatalog() as db:
            row = db.get('JP', 94072598)
        self.assertEqual({r['source']['kind'] for r in row['source_records']}, {'atlas', 'chaldea'})
        for item in row['source_records']:
            self.assertEqual(item['raw']['id'], 94072598)
            self.assertTrue(item['source']['file'])
            self.assertTrue(item['source']['version'])
        self.assertTrue(row['data_only'])

    def test_known_versions_are_not_all_claimed_cached(self):
        with QuestCatalog() as db:
            versions = db.phase_versions('JP', 94072598, 1)['versions']
            self.assertEqual(len(versions), 6)
            self.assertEqual(sum(v['cached'] for v in versions), 2)
            uncached = next(v['enemy_hash'] for v in versions if not v['cached'])
            self.assertIsNone(db.get_phase('JP', 94072598, 1, uncached))
            with self.assertRaises(ValueError):
                db.get_phase('JP', 94072598, 1, None)

    def test_exact_version_hp_shift_and_call_are_preserved(self):
        with QuestCatalog() as db:
            selected = db.get_phase('JP', 94072598, 1, '1_0483_5e12e66')
            other = db.get_phase('JP', 94072598, 1, '1_0495_077fad0')
        self.assertEqual([e['hp'] for e in selected['stages'][0]['enemies']],
                         [707526, 171875, 861336, 984384, 1161265])
        enemy = selected['stages'][0]['enemies'][0]
        self.assertEqual(enemy['enemy_script']['shift'], [94071983, 94071984, 94071985])
        self.assertEqual(enemy['enemy_script']['call'], [94071976])
        self.assertNotEqual(selected['raw'], other['raw'])
        self.assertFalse(selected['observed'])
        self.assertTrue(selected['data_only'])

    def test_full_phase_raw_and_ai_references_unchanged(self):
        path = ROOT / 'dev/fgo_automata/evidence/t1_quest_identity02_20261031/atlas-JP-94072598-1-hash3-current.json'
        raw = json.loads(path.read_text(encoding='utf-8'))
        with QuestCatalog() as db:
            result = db.get_phase('JP', raw['id'], raw['phase'], raw['enemyHash'])
        self.assertEqual(result['raw'], raw)
        self.assertEqual(result['stages'][0]['field_ai'], raw['stages'][0]['fieldAis'])
        self.assertEqual(result['stages'][0]['enemies'][0]['ai'], raw['stages'][0]['enemies'][0]['ai'])
        self.assertIn(855, result['stages'][0]['enemies'][0]['buff_ids'])
        self.assertTrue(result['limitations'])

    def test_binding_changes_only_reference_and_exposes_known_conflicts(self):
        plan = dict(title='unchanged', quest_reentry=dict(enabled=True, region='JP', quest_identity='玩家原导航'),
                    turns=[dict(wave=1)], enemies=[dict(enemy_id='original')])
        before = deepcopy(plan)
        result = attach_quest(plan, 'JP', 94072598, 1, '1_0483_5e12e66')
        self.assertEqual(plan, before)
        self.assertEqual({k: v for k, v in result.items() if k != 'quest_reference'}, before)
        self.assertFalse(result['quest_reference']['observed'])
        self.assertEqual(result['quest_reference']['navigation_quest_identity'], '玩家原导航')
        self.assertEqual(result['quest_reference']['navigation_match'], 'unverified')
        with self.assertRaises(ValueError):
            attach_quest(plan, 'CN', 94072598, 1)

    def test_duplicate_npc_ids_and_absent_compact_fields_are_not_invented(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.sqlite3'
            db = sqlite3.connect(str(path))
            BUILDER.create_schema(db)
            raw = dict(id=12, phase=1, enemyHash='version-a', stages=[dict(wave=1, enemies=[
                dict(npcId=4, hp=100, traits=[dict(id=2000)], classPassive=dict(addPassive=[
                    dict(id=5, functions=[dict(funcId=8), dict(funcId=9, funcType='addState')])])),
                dict(npcId=4, hp=200)])])
            BUILDER.add_phase(db, raw, dict(kind='chaldea', file='synthetic_test'))
            db.commit()
            db.close()
            with QuestCatalog(path) as catalog:
                result = catalog.get_phase('JP', 12, 1, 'version-a')
            enemies = result['stages'][0]['enemies']
            self.assertEqual([r['index'] for r in enemies], [0, 1])
            self.assertEqual([r['npc_id'] for r in enemies], [4, 4])
            self.assertEqual([r['hp'] for r in enemies], [100, 200])
            self.assertIsNone(enemies[1]['traits'])
            self.assertIsNone(enemies[0]['deck'])
            self.assertIsNone(result['stages'][0]['field_ai'])
            self.assertEqual(enemies[0]['missing_function_references'], [8])

    def test_invalid_ids_and_read_only_storage(self):
        with QuestCatalog() as db:
            for bad in (True, '94072598', 0, -1):
                with self.assertRaises(ValueError):
                    db.get('JP', bad)
            for kwargs in (dict(limit=0), dict(limit=True), dict(offset=-1)):
                with self.assertRaises(ValueError):
                    db.search(**kwargs)
            with self.assertRaises(sqlite3.OperationalError):
                db.db.execute('DELETE FROM quests')
        with self.assertRaises(ValueError):
            attach_quest({}, 'JP', True, 1)

    def test_chaldea_phase_reference_definitions_available(self):
        with QuestCatalog() as db:
            phase = db.get_phase('JP', 93000001, 3, '1_0301_2a84655')
            self.assertIsNotNone(phase)
            self.assertEqual(phase['source']['kind'], 'chaldea')
            self.assertIsNotNone(db.reference('skill', 1000))
            self.assertIsNotNone(db.reference('function', 181))
            self.assertIsNone(db.reference('skill', 1000, 'NA'))

    def test_compact_passive_resolves_function_and_buff_with_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.sqlite3'
            db = sqlite3.connect(str(path))
            BUILDER.create_schema(db)
            source = dict(kind='chaldea', file='synthetic_test')
            raw = dict(id=12, phase=1, enemyHash='compact', stages=[dict(wave=1, enemies=[
                dict(npcId=4, classPassive=dict(addPassive=[dict(id=15)]))])])
            BUILDER.add_phase(db, raw, source)
            for kind, rid, value in [('skill', 15, dict(id=15, functions=[dict(funcId=18)])),
                                      ('function', 18, dict(funcId=18, buffs=[dict(id=25)]))]:
                db.execute('INSERT INTO refs VALUES (?,?,?,?,?)',
                           ('JP', kind, rid, json.dumps(value), json.dumps(source)))
            db.commit()
            db.close()
            with QuestCatalog(path) as catalog:
                enemy = catalog.get_phase('JP', 12, 1, 'compact')['stages'][0]['enemies'][0]
            self.assertEqual(enemy['buff_ids'], [25])
            self.assertEqual(enemy['function_ids'], [18])
            self.assertEqual(enemy['skill_definitions'][0]['role'], 'passive')
            self.assertEqual(enemy['skill_definitions'][0]['source'], source)
            self.assertEqual(enemy['missing_function_references'], [])


if __name__ == '__main__':
    unittest.main()
