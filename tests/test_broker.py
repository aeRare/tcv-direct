import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tcv_direct.broker import Broker, decode_request

PARAMS = dict(interface="wlp4s0", name="TCV", band="5", channel=36, width=80, port=48989, dhcp=True)


class Fixture:
    active = False

    def read(self):
        return {"test": True} if self.active else None

    def start(self, req, secret):
        self.active = True
        return {"active": True}

    def status(self):
        return {"active": self.active}

    def stop(self):
        self.active = False


class BrokerTest(unittest.TestCase):
    def test_permission_and_session_ownership_are_independent(self):
        with TemporaryDirectory() as d:
            engine = Fixture()
            broker = Broker(
                engine, Path(d) / "owner", lambda uid: uid in (10, 11), lambda ports: ports == 48989
            )
            with self.assertRaises(PermissionError):
                broker.start(12, PARAMS, "test-only-pass")
            with self.assertRaises(PermissionError):
                broker.start(10, {**PARAMS, "port": 49089}, "test-only-pass")
            self.assertFalse(engine.active)
            broker.start(10, PARAMS, "test-only-pass")
            with self.assertRaises(PermissionError):
                broker.stop(11)
            self.assertTrue(engine.active)
            self.assertFalse(broker.stop(10)["active"])

    def test_rejects_extra_fields_and_boolean_channel(self):
        for request in ({**PARAMS, "command": "anything"}, {**PARAMS, "channel": True}):
            with self.assertRaises(ValueError):
                decode_request(request)
