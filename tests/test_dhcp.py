import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from test_session import Host

from tcv_direct.core import Engine, Request, rules_for
from tcv_direct.dhcp import dnsmasq_args, isolation_rules


class DhcpHost(Host):
    def __init__(self, fail_at=""):
        super().__init__(fail_at)
        self.events = []

    def isolate(self, req, uuid):
        self.events.append("isolate")

    def dhcp_start(self, req, uuid):
        self.events.append("dhcp start")
        if self.fail_at:
            raise RuntimeError("failed DHCP")

    def dhcp_stop(self, uuid):
        self.events.append("dhcp stop")

    def unisolate(self, uuid):
        self.events.append("unisolate")

    def delete(self, uuid):
        self.events.append("delete AP")
        super().delete(uuid)


class DhcpTest(unittest.TestCase):
    def test_wires_scoped_single_address_dhcp_without_dns_or_gateway(self):
        req = Request("wlp4s0", "TCV", "5", 36, 80, 48989, True)
        cmd = dnsmasq_args(req)
        for option in (
            "--conf-file=/dev/null",
            "--port=0",
            "--interface=wlp4s0",
            "--dhcp-option=3",
            "--dhcp-option=6",
            "--dhcp-range=10.77.77.2,10.77.77.2,255.255.255.0,1h",
        ):
            self.assertIn(option, cmd)
        self.assertIn('port="67"', rules_for(req)[-1])
        text = isolation_rules(req, "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa")
        self.assertIn('iifname "wlp4s0" drop', text)
        self.assertIn('oifname "wlp4s0" drop', text)

    def test_dhcp_failure_cleans_guard_last(self):
        req = Request("wlp4s0", "TCV", "5", 36, 80, 48989, True)
        host = DhcpHost("dhcp")
        with TemporaryDirectory() as d:
            path = Path(d) / "session.json"
            engine = Engine(host, path)
            with self.assertRaisesRegex(RuntimeError, "failed DHCP"):
                engine.start(req, "test-only-pass")
            self.assertEqual(
                host.events, ["isolate", "dhcp start", "dhcp stop", "delete AP", "unisolate"]
            )
            self.assertFalse(path.exists() or host.rules or host.active)
