import unittest

from tcv_direct.radio import Channel, Neighbor, recommend


class RecommendationTests(unittest.TestCase):
    phy = [Channel(1, 2412, True, True)] + [
        Channel(n, 5000 + 5 * n, True, True) for n in (36, 40, 44, 48)
    ]
    modes = {"5": (20, 40, 80), "2.4": (20,)}

    def test_clean_spectrum_favors_capacity(self):
        band, width, rows = recommend(self.phy, [], self.modes)
        self.assertEqual((band, width, rows[0].channel), ("5", 80, 36))

    def test_busy_block_favors_narrower_block(self):
        band, width, rows = recommend(
            self.phy, [Neighbor(5180, 90), Neighbor(5200, 90)], self.modes
        )
        self.assertEqual((band, width, rows[0].channel), ("5", 40, 44))

    def test_busy_five_or_no_five_favors_available_two(self):
        busy = [Neighbor(c.mhz, 90) for c in self.phy[1:]]
        self.assertEqual(recommend(self.phy, busy, self.modes)[:2], ("2.4", 20))
        self.assertEqual(recommend(self.phy, [], {"2.4": (20,)})[:2], ("2.4", 20))

    def test_no_supported_candidate(self):
        with self.assertRaisesRegex(ValueError, "No band, width, and channel combinations"):
            recommend([], [], self.modes)
