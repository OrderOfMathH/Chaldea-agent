"""Synthetic protocol/frame/flow tests only; no BBC or upstream runtime loaded."""
from copy import deepcopy
import json
from pathlib import Path
import struct
import unittest

from bbc_wire import encode_message, MessageDecoder, RecordedConversation, review_reply
from execution_contract import BattleFlow, contract_text
from execution_handoff import build_request, offline_review, preflight
from frame_requests import FrameRequests
from script_input import analyze
from turn_plan import new_plan, make_group
from visual_model import read_catalog, read_master_catalog

ROOT = Path(__file__).parent


class WireTests(unittest.TestCase):
    def test_every_split_and_unicode_byte_length(self):
        message = {'cmd': 'get_status', 'args': {'text': '目标/换人'}}
        packet = encode_message(message)
        self.assertEqual(struct.unpack('>I', packet[:4])[0], len(packet)-4)
        for split in range(len(packet)+1):
            decoder = MessageDecoder()
            self.assertEqual(decoder.feed(packet[:split])+decoder.feed(packet[split:]), [message])
            decoder.finish()

    def test_coalesced_frames_and_bytewise_feed(self):
        packet = encode_message({'a': 1}) + encode_message({'b': 2})
        decoder = MessageDecoder()
        self.assertEqual(decoder.feed(packet), [{'a': 1}, {'b': 2}])
        decoder = MessageDecoder(); output = []
        for byte in packet:
            output.extend(decoder.feed(bytes([byte])))
        self.assertEqual(output, [{'a': 1}, {'b': 2}])

    def test_bad_frames_close_decoder(self):
        bad = [b'', b'[]', b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff', b'{']
        for data in bad:
            decoder = MessageDecoder()
            with self.assertRaises(ValueError):
                decoder.feed(struct.pack('>I', len(data))+data)
            self.assertTrue(decoder.closed)
        decoder = MessageDecoder()
        with self.assertRaises(ValueError):
            decoder.feed(struct.pack('>I', 65536))
        self.assertTrue(decoder.closed)

    def test_eof_partial_frame_not_success(self):
        for packet in (b'\0', struct.pack('>I', 12)+b'{}'):
            decoder = MessageDecoder(); decoder.feed(packet)
            with self.assertRaises(ValueError): decoder.finish()
            with self.assertRaises(ValueError): decoder.feed(b'{}')

    def test_excessively_nested_json_closes_stream(self):
        data = b'{"a":' + b'['*2000 + b'0' + b']'*2000 + b'}'
        decoder = MessageDecoder()
        with self.assertRaises(ValueError):
            decoder.feed(struct.pack('>I', len(data))+data)
        self.assertTrue(decoder.closed)

    def test_single_flight_and_no_invented_wire_id(self):
        scope = RecordedConversation(); request = scope.begin('get_status')
        decoded = MessageDecoder().feed(request['encoded'])[0]
        self.assertEqual(decoded, {'cmd': 'get_status', 'args': {}})
        with self.assertRaises(ValueError): scope.begin('get_status')
        response = scope.feed_reply(encode_message({'success': True}))
        self.assertFalse(response['effect_confirmed'])
        self.assertEqual(response['local_request_id'], request['local_request_id'])

    def test_timeout_late_reply_and_extra_response_close_scope(self):
        scope = RecordedConversation(); scope.begin('start_battle'); scope.abort()
        with self.assertRaises(ValueError): scope.feed_reply(encode_message({'success': True}))
        with self.assertRaises(ValueError): scope.begin('start_battle')
        scope = RecordedConversation(); scope.begin('get_status')
        with self.assertRaises(ValueError):
            scope.feed_reply(encode_message({'success': True})+b'\0')
        self.assertTrue(scope.closed)

    def test_unknown_skill_rpc_and_unimplemented_pause_not_enabled(self):
        for name in ('useSkill', 'touchCards', 'pause_battle', 'resume_battle'):
            with self.assertRaises(ValueError): RecordedConversation().begin(name)

    def test_whole_task_receipt_never_claims_effect_or_game_close(self):
        for status in ('scheduled', 'dispatched', 'cancelled', 'failed'):
            reply = review_reply('start_battle', {'success': True, 'start_status': status})
            self.assertEqual(reply['status'], status)
            self.assertFalse(reply['effect_confirmed'])
        self.assertEqual(review_reply('get_ui_status', {'success': True, 'device_running': True})['status'],
                         'running_reported')
        self.assertFalse(review_reply('stop_battle', {'success': True})['game_closed_confirmed'])


class FrameTests(unittest.TestCase):
    def setUp(self):
        self.scope = FrameRequests('request', 'plan', 'attempt')
        self.meta = self.scope.issue(b'synthetic-frame', 100, now=100)

    def reply(self, meta=None):
        return dict(meta or self.meta, result={'source': 'verified_adapter', 'cards': []})

    def test_frozen_bytes_and_no_trust_promotion(self):
        mutable = bytearray(b'frame')
        meta = self.scope.issue(mutable, 100, now=100)
        mutable[0] = 1
        envelope, frozen = self.scope.accept(self.reply(meta), now=102)
        self.assertEqual(frozen, b'frame')
        self.assertEqual(envelope['result']['source'], 'unverified_external')
        with self.assertRaises(ValueError): self.scope.accept(self.reply(meta), now=102)

    def test_wrong_attempt_id_generation_hash_and_missing_id_rejected(self):
        for field in self.meta:
            wrong = self.reply(); wrong[field] = 'wrong'
            with self.assertRaises(ValueError): self.scope.accept(wrong, now=101)
        wrong = self.reply(); wrong.pop('id')
        with self.assertRaises(ValueError): self.scope.accept(wrong, now=101)
        self.scope.accept(self.reply(), now=101)

    def test_late_response_cannot_replace_new_frame(self):
        new = self.scope.issue(b'new-frame', 101, now=101)
        with self.assertRaises(ValueError): self.scope.accept(self.reply(), now=102)
        _, data = self.scope.accept(self.reply(new), now=102)
        self.assertEqual(data, b'new-frame')

    def test_swap_generation_invalidates_old_reply(self):
        self.scope.invalidate('swap')
        new = self.scope.issue(b'new-party', 101, now=101)
        self.assertEqual(new['generation'], self.meta['generation']+1)
        with self.assertRaises(ValueError): self.scope.accept(self.reply(), now=102)
        self.scope.accept(self.reply(new), now=102)

    def test_missing_frame_does_not_reuse_previous_diagnostic(self):
        with self.assertRaises(ValueError): self.scope.issue(None, 101, now=101)
        self.assertIsNone(self.scope.last_diagnostic['frame_sha256'])
        with self.assertRaises(ValueError): self.scope.accept(self.reply(), now=101)

    def test_nonfinite_stale_future_and_stop(self):
        for stamp in (float('nan'), float('inf'), 90, 110, True):
            with self.assertRaises(ValueError): self.scope.issue(b'x', stamp, now=100)
        self.meta = self.scope.issue(b'x', 100, now=100)
        with self.assertRaises(ValueError): self.scope.accept(self.reply(), now=106)
        self.scope.stop()
        with self.assertRaises(ValueError): self.scope.issue(b'x', 100, now=100)

    def test_cross_session_reply_rejected(self):
        other = FrameRequests('request', 'plan', 'attempt')
        other.issue(b'synthetic-frame', 100, now=100)
        with self.assertRaises(ValueError): other.accept(self.reply(), now=101)


class ContractTests(unittest.TestCase):
    def test_synthetic_share_order_targets_and_swap_no_autofill(self):
        source = (ROOT/'fixtures/chaldea-share-synthetic.json').read_text(encoding='utf-8')
        plan = analyze(source, read_catalog(ROOT), new_plan(1), read_master_catalog(ROOT))['plan']
        request = build_request(plan); original = deepcopy(request)
        contract = offline_review(request)
        steps = contract['ordered_steps']
        self.assertEqual([s['source_index'] for s in steps], list(range(6)))
        self.assertEqual(steps[0]['target_ref'], 'member3')
        self.assertEqual(steps[1]['target_ref'], 'enemy2')
        self.assertEqual(steps[4]['predicted_actor_slot'], 1)
        self.assertEqual(steps[4]['identity_generation'], 1)
        self.assertEqual(steps[4]['skill_number_1_based'], 1)
        self.assertEqual(steps[4]['maa_skill_index_0_based'], 0)
        self.assertEqual(contract['attack_groups'], [])
        self.assertEqual(contract['imported_attack_candidates'], plan['turns'][0]['imported_attack_sequence'])
        self.assertIsNone(contract['sl_actions'])
        self.assertFalse(contract['predicted_slots_are_observations'])
        self.assertEqual(original, request)
        self.assertIn('旧身份/卡位失效', contract_text(contract))
        # A later turn cannot reuse the first-turn initial-slot assumptions.
        self.assertTrue(all(v is None for v in offline_review(request, 1)['predicted_final_slots'].values()))

    def test_exact_card_sequence_and_missing_requirements_preserved(self):
        plan = new_plan(1); group = make_group('member1', 'Q')
        group['attack_sequence'] = [dict(card_kind='normal', owner_ref='member1', color='Q',
                                         require_critical=None)]
        plan['turns'][0]['groups'] = [group]; plan['turns'][0]['sl_actions'] = None
        result = offline_review(build_request(plan))
        self.assertEqual(result['attack_groups'][0]['attack_sequence'], group['attack_sequence'])
        self.assertIsNone(result['sl_actions']); self.assertTrue(result['pending'])

    def test_tampered_unknown_actions_and_bool_index_rejected(self):
        request = build_request(new_plan(1)); request['plan']['title'] = 'tampered'
        with self.assertRaises(ValueError): offline_review(request)
        with self.assertRaises(ValueError): offline_review(build_request(new_plan(1)), True)
        plan = new_plan(1); plan['turns'][0]['regular_actions'] = [{'action_id': 'unknown', 'kind': 'unknown'}]
        request=build_request(plan)
        self.assertTrue(request['plan_review']['draft_saveable'])
        self.assertTrue(any(d['code']=='action_unsupported' for d in request['plan_review']['diagnostics']))
        self.assertFalse(request['device_dispatch'])
        self.assertIn('unknown',contract_text(offline_review(request)))

    def test_unknown_import_target_stays_unknown_in_editor_preview(self):
        plan = new_plan(1)
        plan['turns'][0]['regular_actions'] = [dict(action_id='s1', kind='skill',
            actor_ref='member1', skill=1, target_ref=None, source_target_status='技能版本/目标语义待确认')]
        preview = contract_text(offline_review(build_request(plan)))
        self.assertIn('目标待确认', preview)
        self.assertNotIn('无指定目标', preview)

    def test_external_frame_guard_cannot_bypass_preflight(self):
        request = build_request(new_plan(1))
        scope = FrameRequests(request['request_id'], request['plan_sha256'], 'attempt')
        meta = scope.issue(b'synthetic', 100, now=100)
        envelope, _ = scope.accept(dict(meta, result={'source': 'verified_adapter'}), now=101)
        self.assertEqual(preflight(request, envelope['result'], now=101)['status'], 'pause')

    def test_duplicate_submit_old_attack_and_early_battle_rejected(self):
        flow = BattleFlow()
        for event in ('battle_actionable', 'attack_submitted', 'attack_screen', 'cards_submitted'):
            self.assertTrue(flow.transition(event)['accepted'])
        for event in ('cards_submitted', 'attack_screen', 'battle_actionable', 'post_attack_hud_resolved'):
            self.assertFalse(flow.transition(event)['accepted'])
        self.assertTrue(flow.transition('post_attack_hud_pending')['accepted'])
        self.assertTrue(flow.transition('post_attack_hud_resolved')['accepted'])
        self.assertEqual(flow.state, 'battle_ready')

    def test_timeout_and_stop_never_authorize_retry(self):
        for terminal in ('timeout', 'stop'):
            flow = BattleFlow(); flow.transition('battle_actionable'); flow.transition(terminal)
            self.assertFalse(flow.transition('attack_submitted')['accepted'])
            self.assertFalse(flow.transition('battle_actionable')['accepted'])


if __name__ == '__main__':
    unittest.main()
