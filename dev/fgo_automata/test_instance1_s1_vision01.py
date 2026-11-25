"""Offline S1 row and original-frame poststate counterexamples; no device I/O."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import instance1_s1_vision01 as vision


def fixture():
    frame = dict(frame_id='owner-1', sha256='before-sha', resolution=[2560, 1440])
    row = dict(row_id='generation:before:0', candidate_id='hit', selection_evidence_id='hit',
               box=[24, 193, 1185, 184], selection_rect=[1110, 270, 16, 16], selectable=True,
               id_namespaces=dict(servant_id='atlas_svt_id', craft_essence_id='atlas_equip_id'),
               field_evidence_ids={k: k for k in vision.WANTED}, values=copy.deepcopy(vision.WANTED))
    evidence = {field: dict(frame_id='before-sha', list_generation='generation', row_id=row['row_id'],
                            field=field, value=value, box=[120, 220, 42, 26])
                for field, value in vision.WANTED.items()}
    evidence['hit'] = dict(frame_id='before-sha', list_generation='generation', row_id=row['row_id'],
                           field='selectable', value=True, box=row['selection_rect'])
    row.update(skill_panel='owned', diagnostics={}, regions={k:evidence[k]['box'] for k in ('skill1','skill2','skill3')})
    row['regions'].update(craft_essence_id=[34,326,190,59], mlb=[34,326,190,51])
    for k in ('craft_essence_id','mlb'):
        evidence[k]['box'] = row['regions']['mlb']
    report = dict(scene='support_list', frame_id='before-sha', frame_sha256='before-sha',
                  list_generation='generation', normalized_size=[1280, 720], original_size=[2560, 1440],
                  coordinate_space='normalized_image_pixels_not_device_clicks',
                  navigation03=dict(refresh=dict(present=True)), row_coverage=[dict(box=row['box'], complete=True)],
                  support_rows=[row], evidence=evidence)
    return frame, report, row


class SelectionTest(unittest.TestCase):
    def test_selected_rect_is_same_row_scaled_once(self):
        frame, report, row = fixture()
        selection = vision.select_row(report, frame, 'generation')
        self.assertEqual(selection['rect'], [2220, 540, 2252, 572])
        self.assertEqual(selection['values'], vision.WANTED)
        self.assertEqual(selection['row_id'], row['row_id'])
        self.assertEqual(selection['selection_evidence_id'], 'hit')

    def test_foreign_field_binding(self):
        for key, value in [('row_id', 'other'), ('frame_id', 'stale'), ('list_generation', 'stale'),
                           ('field', 'skill3'), ('value', True), ('box', [120, 440, 42, 26])]:
            with self.subTest(key=key):
                frame, report, row = fixture()
                report['evidence']['np_level'][key] = value
                with self.assertRaises(ValueError):
                    vision.select_row(report, frame, 'generation')

    def test_every_required_value_and_reference(self):
        for field in vision.WANTED:
            for target in ('values', 'field_evidence_ids'):
                with self.subTest(field=field, target=target):
                    frame, report, row = fixture()
                    del row[target][field]
                    with self.assertRaises(ValueError):
                        vision.select_row(report, frame, 'generation')
        frame, report, row = fixture()
        row['values']['mlb'] = 1
        with self.assertRaises(ValueError):
            vision.select_row(report, frame, 'generation')

    def test_wrong_identity_and_ce(self):
        for field, value in [('servant_id', 205401), ('class_name', 'caster'), ('np_level', 4),
                             ('skill3', 9), ('mlb', False), ('craft_essence_id', 9402101)]:
            with self.subTest(field=field):
                frame, report, row = fixture()
                row['values'][field] = report['evidence'][field]['value'] = value
                with self.assertRaises(ValueError):
                    vision.select_row(report, frame, 'generation')

    def test_selection_anchor_binding_and_generation(self):
        frame, report, row = fixture()
        for generation in ('old', '', None):
            with self.assertRaises(ValueError):
                vision.select_row(report, frame, generation)
        for key, value in [('row_id', 'foreign'), ('list_generation', 'other'), ('value', None),
                           ('frame_id', 'old'), ('box', [1120, 270, 16, 16])]:
            with self.subTest(key=key):
                frame, report, row = fixture()
                report['evidence']['hit'][key] = value
                with self.assertRaises(ValueError):
                    vision.select_row(report, frame, 'generation')

    def test_panel_conflict_and_same_item(self):
        frame, report, row = fixture()
        with patch.dict(row, {'skill_panel':'append'}), self.assertRaises(ValueError):
            vision.select_row(report, frame, 'generation')
        with patch.dict(row['diagnostics'], {'servant_id':{'conflict':'identity'}}), self.assertRaises(ValueError):
            vision.select_row(report, frame, 'generation')
        for field in ('craft_essence_id','mlb','skill1'):
            with patch.dict(report['evidence'][field], {'box':[300,330,30,20]}), self.assertRaises(ValueError):
                vision.select_row(report, frame, 'generation')

    def test_duplicate_or_clipped_occurrence(self):
        frame, report, row = fixture()
        report['support_rows'].append(copy.deepcopy(row))
        with self.assertRaises(ValueError):
            vision.select_row(report, frame, 'generation')
        report['support_rows'].pop()
        report['row_coverage'][0]['complete'] = False
        with self.assertRaises(ValueError):
            vision.select_row(report, frame, 'generation')


class TeamTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        def frame(i):
            path = Path(self.tmp.name)/('owner-' + str(i) + '.png')
            path.write_bytes(bytes([i]))
            return dict(frame_id='owner-'+str(i), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                original_path=str(path), capture_generation=i, lifecycle_generation=0, resolution=[2560,1440],
                device_session_id='owner', capture_started=dict(now_ms=float(1000*i), host_id='host',
                    source='monotonic', domain_id='clock', boot_id='boot', unit='ms'),
                binding=dict(instance=1, serial='synthetic', android_boot_id='boot2', package='synthetic',
                    app_pids=[4], instance_identity=[1,'id1'], foreground_package='synthetic',
                    logical_display_id=0, physical_display_id=1))
        self.before, self.after = frame(1), frame(2)
        self.selection = dict(frame_id=self.before['frame_id'], frame_sha256=self.before['sha256'],
            row_id='row:0', list_generation='generation', candidate_id='candidate', box=[24,193,1185,184],
            values=copy.deepcopy(vision.WANTED))
        slots = [dict(slot=i, support=None, atlas_id=None, roi=[35+201*(i-1),180,175,250],
                      support_evidence=dict(value=None, box=[35+201*(i-1),165,56,20])) for i in range(1,7)]
        slots[2].update(support=True, atlas_id=205400)
        slots[2]['support_evidence']['value'] = True
        self.report = dict(scene='team_confirmation', frame_sha256=self.after['sha256'],
            source_path=self.after['original_path'], resolution=[2560,1440], slots=slots)
        self.link = dict(status='candidate', slot=3, before_sha256=self.before['sha256'],
                         after_sha256=self.after['sha256'])

    def review(self, returned=1490):
        with patch('execution_entry_reconcile.load_reader') as load, patch('team_navigation03_v2.portrait_link') as link:
            reader = load.return_value[0]
            load.return_value = reader, dict(module='team_navigation03_v2')
            reader.analyze.return_value = self.report
            link.return_value = self.link
            return vision.read_team(self.before, self.after, self.selection, operation_id='op-1',
                                    dispatched_ms=1400, native_returned_ms=returned)

    def test_source_of_ce_and_mlb(self):
        self.report['slots'][2].update(craft_essence_id=1, mlb=False)
        result = self.review()
        self.assertEqual(result['status'], 'unknown', result)
        self.assertEqual(result['slot'], 3)
        self.assertEqual(result['team_report'], self.report)
        self.assertEqual(result['portrait_link'], self.link)
        self.assertIsNone(result['current_pixels']['craft_essence_id'])
        self.assertIsNone(result['current_pixels']['mlb'])
        self.assertEqual(result['at_selection']['craft_essence_id'], 9402100)
        self.assertIs(result['at_selection']['mlb'], True)
        self.assertEqual(result['at_selection']['operation_id'], 'op-1')
        for mlb in (True,None):
            equipment = dict(craft_essence_id=9402100, mlb=mlb, reason='current_marker_unknown' if mlb is None else 'team_equip_pixels')
            with patch('alice_s1_team_equipment.read_linked_slot',return_value=equipment) as read:
                result = self.review()
                self.assertEqual(result['status'], 'observed' if mlb is True else 'unknown')
                self.assertIs(result['current_pixels']['mlb'], mlb)
                self.assertEqual(result['current_pixels']['craft_essence_id'], 9402100)
                self.assertIs(result['at_selection']['mlb'], True)
                self.assertEqual(read.call_args.args[:4],(Path(self.after['original_path']).read_bytes(),
                                 self.report,self.link,self.before['sha256']))

    def test_wrong_unique_marker_or_portrait(self):
        for i, change in [(5, dict(support=True)), (2, dict(support=None)), (2, dict(atlas_id=205401)),
                          (2, dict(support_evidence=dict(value=False,box=[1,1,4,4]))),
                          (2, dict(support_evidence=dict(value=True,box=[40,165,56,20])))]:
            with self.subTest(change=change):
                with patch.dict(self.report['slots'][i], change):
                    self.assertEqual(self.review()['status'], 'unknown')
        for key, value in [('status', 'unknown'), ('slot', 4), ('after_sha256','old'), ('before_sha256','other')]:
            with patch.dict(self.link, {key:value}):
                self.assertEqual(self.review()['status'], 'unknown')
        self.report['slots'].pop()
        self.assertEqual(self.review()['status'], 'unknown')

    def test_session_order_clock_selection_and_changed_png(self):
        for target, key, value in [(self.after, 'device_session_id','old'), (self.after, 'capture_generation',1),
                    (self.after['binding'],'android_boot_id','other'), (self.after['capture_started'],'domain_id','old'),
                    (self.selection,'frame_sha256','old'), (self.report,'frame_sha256','old'),
                    (self.report,'source_path',self.before['original_path']), (self.after,'sha256','stale')]:
            with self.subTest(key=key):
                with patch.dict(target,{key:value}):
                    self.assertEqual(self.review()['status'], 'unknown')
        self.assertEqual(self.review(returned=2001)['reason'], 'postcapture_order_or_selection_age_invalid')
        with patch.dict(self.before['capture_started'], {'now_ms':-101.0}):
            self.assertEqual(self.review()['status'], 'unknown')

    def test_same_clock_tick_still_requires_later_capture_and_keeps_unknown_report(self):
        with patch('alice_s1_team_equipment.read_linked_slot',return_value=dict(craft_essence_id=9402100,mlb=True)):
            result = self.review(returned=self.after['capture_started']['now_ms'])
            self.assertEqual(result['status'], 'observed', result)
            with patch.dict(self.after, {'capture_generation':1}):
                self.assertEqual(self.review(returned=2000)['reason'], 'postcapture_session_generation_or_frame_changed')
        with patch.dict(self.report, {'scene':None}):
            result = self.review(returned=2000)
            self.assertEqual(result['status'], 'unknown')
            self.assertEqual(result['team_report'], self.report)
            self.assertEqual(result['team_frame_id'], self.after['frame_id'])


class PinnedReadersTest(unittest.TestCase):
    def test_blank_png_both_production_readers_stop(self):
        import cv2
        import numpy as np
        import owned_task_loop
        from execution_entry_reconcile import load_reader

        plan = json.loads((owned_task_loop.APP/'plans/alice-max-t1-independent-test-20261029.json').read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp)/'synthetic.png'
            image.write_bytes(cv2.imencode('.png', np.zeros((1440,2560,3), dtype='uint8'))[1].tobytes())
            _, support, pins = owned_task_loop.load_native_support()
            self.assertEqual(pins['reader_module'], 'support_fields03_v4')
            report = support.analyze(str(image), plan, list_generation='fixture')
            frame = dict(frame_id='offline-1', resolution=[2560,1440], sha256=hashlib.sha256(image.read_bytes()).hexdigest())
            with self.assertRaises(ValueError):
                vision.select_row(report, frame, 'fixture')
            team, pins = load_reader('select_support')
            self.assertEqual(pins['module'], 'team_navigation03_v2')
            post = team.analyze(str(image))
            self.assertIsNone(post['scene'])
            self.assertEqual(post['frame_sha256'], frame['sha256'])


if __name__ == '__main__':
    unittest.main()
