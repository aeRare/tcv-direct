import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from tcv_direct.__main__ import main, select_mode
from tcv_direct.linux import LinuxHost

PHY = """
Supported interface modes:
    * managed
    * AP
Band 1:
    Capabilities: 0x2
        HT20/HT40
    Frequencies:
        * 2412 MHz [1] (20.0 dBm)
Band 2:
    Frequencies:
        * 5180 MHz [36] (20.0 dBm)
        * 5200 MHz [40] (20.0 dBm)
        * 5220 MHz [44] (20.0 dBm)
        * 5240 MHz [48] (20.0 dBm)
Band 4:
    HE Iftypes: AP
        HE40/HE80/5GHz
        HE160/5GHz
    Frequencies:
        * 5955 MHz [1] (no IR)
        * 5975 MHz [5] (disabled)
"""


class CapabilityTest(unittest.TestCase):
    def test_managed_only_wider_width_is_not_reported_for_ap(self):
        raw = PHY.replace("        HE160/5GHz", "    HE Iftypes: managed\n        HE160/5GHz")
        result = LinuxHost().radio_capabilities("wlan0", phy=raw)
        self.assertEqual(result["6"]["widths_reported_mhz"], (20, 40, 80))

    def test_cli_inventory_and_defaults_use_same_capabilities_without_a_scan(self):
        with (
            patch.object(LinuxHost, "phy", return_value=PHY),
            patch.object(
                LinuxHost, "scan_neighbors", side_effect=AssertionError("Unexpected scan")
            ),
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(main(["--json", "capabilities", "--interface", "wlan0"]), 0)
            self.assertEqual(select_mode(LinuxHost(), "wlan0", None, None), ("5", 20))
            with self.assertRaises(ValueError):
                select_mode(LinuxHost(), "wlan0", "6", 80)
        self.assertEqual(json.loads(output.getvalue())["bands"]["6"]["selectable_widths_mhz"], [])

    def test_inventory_distinguishes_reported_and_selectable(self):
        result = LinuxHost().radio_capabilities("wlan0", phy=PHY)
        self.assertEqual(result["5"]["selectable_widths_mhz"], (20,))
        self.assertEqual(result["6"]["channels_reported"], 2)
        self.assertEqual(result["6"]["channels_ap_candidates"], 0)
        self.assertEqual(result["6"]["widths_reported_mhz"], (20, 40, 80, 160))
        self.assertEqual(result["6"]["selectable_widths_mhz"], ())
        self.assertIn("channel_restrictions", result["6"]["limitations"])
        self.assertIn("activation_policy", result["6"]["limitations"])

    def test_only_complete_permitted_blocks_are_selectable(self):
        flags = "    HT20/HT40\n    VHT Capabilities (0x0):\n"
        raw = PHY.replace("Band 2:\n", "Band 2:\n" + flags)
        host = LinuxHost()
        self.assertEqual(host.radio_options("wlan0", phy=raw)[0]["5"], (20, 40, 80))
        raw = raw.replace("[48] (20.0 dBm)", "[48] (no IR)")
        self.assertEqual(host.radio_options("wlan0", phy=raw)[0]["5"], (20, 40))
