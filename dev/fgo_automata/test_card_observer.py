import unittest
from types import SimpleNamespace
from bbc_card_observer import FrozenDevice, ObservationBlocked, normalize


class ObserverTests(unittest.TestCase):
    def test_decode_original_tuple_preserves_uncertainty(self):
        raw = ([0]*5, [('2A', (.9,.95)), ('1Q', (.8,.9)), ('NoneB', (None,.9)),
                        ('NoneNone', (None,None)), (-1, (-1,-1))], [0]*5, [[] for _ in range(5)])
        bindings = [dict(party_member_id=n) for n in ('support', 'alice', 'ibuki')]
        cards = normalize(raw, bindings)
        self.assertEqual((cards[0]['owner'], cards[0]['color']), ('alice','A'))
        self.assertIsNone(cards[2]['owner']); self.assertEqual(cards[2]['color'], 'B')
        self.assertIsNone(cards[3]['color']); self.assertIsNone(cards[4]['owner'])
        self.assertNotIn('actual_critical', cards[0])

    def test_unexpected_shape_rejected(self):
        with self.assertRaises(ValueError): normalize([[],[],[],[]], [])
        with self.assertRaises(ValueError): normalize([[]], [])

    def test_frozen_device_has_no_input_or_recapture(self):
        device = FrozenDevice(SimpleNamespace(rectTransform=lambda r,o: (r,o)))
        self.assertEqual(device.rectTransform([1,2,3,4], 'cmdCard'), ([1,2,3,4], 'cmdCard'))
        self.assertFalse(hasattr(device, 'touch'))
        with self.assertRaises(ObservationBlocked): device.updateScreen()
        self.assertEqual(device.blocked, ['updateScreen'])
