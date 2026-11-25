"""Offline Buff reference integrity and ambiguity, never gameplay acceptance."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import unittest

from buff_catalog import BuffCatalog,DEFAULT

ROOT=Path(__file__).resolve().parents[2];DATA=DEFAULT.parent


class BuffCatalogTests(unittest.TestCase):
    def test_screenshot_examples_are_retrievable(self):
        with BuffCatalog() as catalog:
            for bid in (3506,3507,3510,3528,3534,3556,3560,3562,3563,3577):
                row=catalog.get('JP',bid)
                self.assertIsNotNone(row);self.assertEqual(row['atlas_raw']['id'],bid)
                self.assertEqual(row['chinese_name_exact'],bid!=3528)
                if bid==3528:self.assertIsNone(row['name_cn'])
                self.assertTrue(row['display_name'])
                self.assertEqual(row['observation']['status'],'reference_only')
                self.assertIsNone(row['observation']['live_buff_id'])

    def test_icon_does_not_uniquely_identify_buff(self):
        with BuffCatalog() as catalog:
            row=catalog.get('JP',126)
            candidates=catalog.for_icon('JP',row['icon_url'])
            self.assertGreater(len(candidates['candidates']),1)
            self.assertFalse(candidates['unique_catalog_match']);self.assertFalse(candidates['observed'])
            self.assertIsNone(candidates['live_buff_id']);self.assertIsNone(candidates['duration'])
            self.assertIsNone(candidates['stacks'])

    def test_regions_are_explicit_and_not_interchangeable(self):
        with BuffCatalog() as catalog:
            jp,cn=catalog.get('JP',126),catalog.get('CN',126)
            self.assertNotEqual(jp['record_key'],cn['record_key'])
            self.assertIn('/JP/',jp['icon_url']);self.assertIn('/CN/',cn['icon_url'])
            self.assertIsNone(catalog.get('unbound',126))

    def test_no_missing_id_or_icon_fallback(self):
        with BuffCatalog() as catalog:
            self.assertIsNone(catalog.get('JP',-99999999))
            self.assertEqual(catalog.for_icon('JP','unseen')['candidates'],[])
            self.assertFalse(catalog.for_icon('JP','unseen')['observed'])

    def test_local_icon_art_is_not_a_verified_template(self):
        with BuffCatalog() as catalog:
            row=catalog.get('JP',3506);asset=catalog.icon_asset(row['icon_url'])
            self.assertTrue(Path(asset['path']).is_file())
            self.assertTrue(asset['reference_art']);self.assertFalse(asset['recognition_verified'])
            self.assertIsNone(catalog.icon_asset('https://static.atlasacademy.io/JP/BuffIcons/bufficon_0.png'))

    def test_read_only_database(self):
        with BuffCatalog() as catalog:
            with self.assertRaises(sqlite3.OperationalError):catalog.db.execute('DELETE FROM buffs')

    def test_unicode_search_and_literal_percent(self):
        with BuffCatalog() as catalog:
            result=catalog.search('Buster',limit=5)
            self.assertGreater(result['total'],0);self.assertLessEqual(len(result['records']),5)
            self.assertTrue(all(r['region']=='JP' for r in result['records']))
            none=catalog.search("' OR 1=1 --",limit=5)
            self.assertEqual(none['total'],0)
            for args in [dict(limit=0),dict(limit=501),dict(offset=-1),dict(limit=True)]:
                with self.assertRaises(ValueError):catalog.search(**args)

    def test_type_filter_and_id_validation(self):
        with BuffCatalog() as catalog:
            result=catalog.search(buff_type='upAtk',limit=5)
            self.assertGreater(result['total'],100)
            self.assertTrue(all(r['buff_type']=='upAtk' for r in result['records']))
            with self.assertRaises(ValueError):catalog.get('JP',True)
            with self.assertRaises(ValueError):catalog.get('JP','126')

    def test_catalog_counts_match_raw_snapshots_without_field_loss(self):
        coverage=json.loads((DATA/'coverage.json').read_text(encoding='utf-8'))
        with BuffCatalog() as catalog:
            for region,info in coverage['regions'].items():
                self.assertEqual(catalog.search(region=region,limit=1)['total'],info['records'])
                raw=json.loads((ROOT/'research/buff_data_20261026'/('atlas-'+region+'-buffs.json')).read_text(encoding='utf-8'))
                for row in raw[::97]:self.assertEqual(catalog.get(region,row['id'])['atlas_raw'],row)

    def test_known_api_gaps_are_not_silenced(self):
        coverage=json.loads((DATA/'coverage.json').read_text(encoding='utf-8'))
        for region in coverage['regions'].values():
            self.assertEqual(set(region['failed_types']),{'upDefenceDamage','downDefenceDamage'})
            self.assertFalse(region['all_documented_types_queried'])
        self.assertFalse(coverage['recognition_verified'])

    def test_wiki_multiform_icons_and_revision_retained(self):
        rows=json.loads((DATA/'mooncell-statuses.json').read_text(encoding='utf-8'))
        self.assertEqual(len(rows),256)
        self.assertTrue(any(len(r['icons'])>1 for r in rows))
        self.assertTrue(any(r['has_strikethrough'] for r in rows))
        self.assertTrue(all(r['source_revision']==548162 for r in rows))
        self.assertTrue(all(r['mapping_method']=='exact_translated_name_candidates_only' for r in rows))


if __name__=='__main__':unittest.main()
