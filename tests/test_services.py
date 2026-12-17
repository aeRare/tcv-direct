import json
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_broker import Fixture

from tcv_direct.broker import Broker
from tcv_direct.core import Request, rules_for
from tcv_direct.profiles import load, put
from tcv_direct.services import authorize_custom, custom_ports, steam_detected


class ServiceTest(unittest.TestCase):
    def test_enabling_custom_preserves_existing_enrollment(self):
        from tcv_direct import enroll

        state = {
            "operators": [{"uid": 1000, "user": "tester"}],
            "ports": [47989, 48989],
            "steam": True,
            "custom_ports": ["udp/5001"],
        }
        with TemporaryDirectory() as d:
            path = Path(d) / "operators.json"
            path.write_text(json.dumps(state))
            with (
                patch.object(enroll, "OPERATORS", path),
                patch.object(enroll.os, "geteuid", return_value=0),
                patch("sys.argv", ["tcv-direct-enroll", "--allow-custom"]),
            ):
                enroll.main()
            self.assertEqual(json.loads(path.read_text()), {**state, "allow_custom": True})

    def test_permission_can_cover_mode_without_weakening_validation(self):
        for entries in (["tcp/48989", "udp/48989"], ["tcp/8001"]):
            with self.assertRaises(PermissionError):
                authorize_custom({}, entries)
            authorize_custom({"allow_custom": True}, entries)
        authorize_custom({"custom_ports": ["tcp/48989"]}, ["tcp/48989"])
        with self.assertRaises(ValueError):
            authorize_custom({"allow_custom": True}, ["tcp/80-90"])

    def test_steam_requires_process_and_wildcard_discovery_socket(self):
        sample = 'UNCONN 0 0 0.0.0.0:27036 0.0.0.0:* users:(("steam",pid=123,fd=8))'
        self.assertTrue(steam_detected(sample))
        self.assertFalse(steam_detected(sample.replace("0.0.0.0:27036", "127.0.0.1:27036")))
        self.assertFalse(steam_detected(sample.replace('"steam"', '"other"')))

    def test_custom_does_not_expand_port_family(self):
        req = Request("wlp4s0", "TCV", "5", 36, 80, 0, False, "custom", ("tcp/8001",))
        self.assertEqual(
            rules_for(req),
            [
                'rule family="ipv4" source address="10.77.77.2/32" destination address="10.77.77.1/32" port port="8001" protocol="tcp" accept'
            ],
        )
        for items in (["tcp/80-90"], ["udp/65536"], ["udp/67"], ["tcp/8000", "tcp/8000"]):
            with self.assertRaises(ValueError):
                custom_ports(items)
        with TemporaryDirectory() as d:
            path = Path(d) / "profiles.json"
            put("Custom", req, path)
            self.assertEqual(load(path)["Custom"]["ports"], ["tcp/8001"])
            broker = Broker(Fixture(), Path(d) / "owner", lambda uid: True, lambda p: True)
            with self.assertRaises(PermissionError):
                broker.start(1000, {**asdict(req), "ports": list(req.ports)}, "test-only-pass")

    def test_steam_broadcast_is_only_discovery(self):
        req = Request("wlp4s0", "TCV", "5", 36, 80, 0, False, "steam")
        rules = rules_for(req)
        self.assertEqual(len(rules), 6)
        self.assertTrue(all('port="27036" protocol="udp"' in rule for rule in rules[-2:]))
