import unittest

from tcv_direct.core import Request, profile_args
from tcv_direct.desktop import DesktopActions
from tcv_direct.radio import Candidate


class Backend:
    def survey(self, iface, band, width):
        return 2, [Candidate(149, (149, 153, 157, 161), 0.4, 1)]

    def start(self, request, secret):
        return {"channel": request.channel, "ssid": request.name}

    def status(self):
        return {"active": False}

    def stop(self):
        pass


class DesktopTest(unittest.TestCase):
    def test_scan_exposes_full_candidate(self):
        host = Backend()
        self.assertEqual(
            DesktopActions(host, host).scan("wlp4s0", "5", 80)[1][0].primaries[-1], 161
        )

    def test_start_passes_explicit_channel_to_shared_engine(self):
        host = Backend()
        self.assertEqual(
            DesktopActions(host, host).start("wlp4s0", "TCV", "5", 161, 80, 48989, "test-only"),
            {"channel": 161, "ssid": "TCV"},
        )

    def test_stop_returns_engine_status(self):
        host = Backend()
        self.assertEqual(DesktopActions(host, host).stop(), {"active": False})

    def test_profile_display_name_is_friendly_and_id_is_unchanged(self):
        args = profile_args(Request("wlp4s0", "TCV lab", "5", 36, 80, 48989), "owned-uuid")
        self.assertEqual(args[args.index("con-name") + 1], "TCV lab")
        self.assertEqual(args[args.index("connection.uuid") + 1], "owned-uuid")
