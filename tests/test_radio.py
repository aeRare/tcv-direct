import unittest

from tcv_direct.radio import parse_phy, parse_scan, rank

PHY = """  * 2412.0 MHz [1] (20.0 dBm)
  * 2437.0 MHz [6] (20.0 dBm)
  * 2462.0 MHz [11] (disabled)
  * 5180.0 MHz [36] (20.0 dBm)
  * 5200.0 MHz [40] (20.0 dBm)
  * 5220.0 MHz [44] (20.0 dBm)
  * 5240.0 MHz [48] (20.0 dBm) (no IR)
  * 5745.0 MHz [149] (20.0 dBm)
  * 5765.0 MHz [153] (20.0 dBm)
  * 5785.0 MHz [157] (20.0 dBm)
  * 5805.0 MHz [161] (20.0 dBm)
"""


class RadioTest(unittest.TestCase):
    def test_scan_parsing_uses_frequency_and_deduplicates_bssid(self):
        aps = parse_scan("AA:BB:CC:DD:EE:FF:2417 MHz:60\nAA:BB:CC:DD:EE:FF:2417 MHz:70\n")
        self.assertEqual([(a.mhz, a.signal) for a in aps], [(2417, 70)])

    def test_neighboring_channel_contributes_to_24_score(self):
        aps = parse_scan("AA:BB:CC:DD:EE:FF:2417 MHz:70\n")
        rows = rank(parse_phy(PHY), aps, "2.4", 20)
        self.assertEqual([r.channel for r in rows], [6, 1])
        self.assertGreater(rows[1].score, 0)

    def test_requires_full_non_dfs_block_and_reports_primary_choices(self):
        rows = rank(parse_phy(PHY), [], "5", 80)
        self.assertEqual([r.channel for r in rows], [149])
        self.assertEqual(rows[0].primaries, (149, 153, 157, 161))

    def test_unsupported_width_does_not_silently_fall_back(self):
        with self.assertRaises(ValueError):
            rank(parse_phy(PHY), [], "2.4", 80)
