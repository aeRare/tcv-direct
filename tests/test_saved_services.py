import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tcv_direct import profiles, saved_services
from tcv_direct.core import Request


class SavedServiceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "services.json"

    def test_round_trip_and_duplicate_name_preserves_first_service(self):
        self.assertEqual(saved_services.load(self.path), {})
        saved_services.add(" Stream ", ["tcp/8001", "udp/9000"], self.path)
        with self.assertRaises(ValueError):
            saved_services.add("stream", ["tcp/8080"], self.path)
        self.assertEqual(saved_services.load(self.path), {"Stream": ("tcp/8001", "udp/9000")})

    def test_invalid_port_or_name_does_not_create_file(self):
        for name, ports in (("Stream", ["udp/67"]), ("\n", ["tcp/8001"])):
            with self.assertRaises(ValueError):
                saved_services.add(name, ports, self.path)
        self.assertFalse(self.path.exists())

    def test_profile_is_a_snapshot_not_a_catalog_reference(self):
        ports = saved_services.add("Stream", ["tcp/8001"], self.path)["Stream"]
        profile_path = self.path.with_name("profiles.json")
        request = Request("wlan0", "Test", "5", 36, 80, 0, True, "custom", ports)
        profiles.put("Office", request, profile_path)
        saved_services.save("Renamed", ["udp/9000"], original="Stream", path=self.path)
        self.assertEqual(saved_services.load(self.path), {"Renamed": ("udp/9000",)})
        saved_services.remove("Renamed", self.path)
        self.assertEqual(saved_services.load(self.path), {})
        record = profiles.load(profile_path)["Office"]
        self.assertEqual((record["service"], record["ports"]), ("custom", ["tcp/8001"]))
