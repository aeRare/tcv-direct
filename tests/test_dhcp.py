import re
import unittest
from ipaddress import IPv4Address, IPv4Network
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
    def test_wires_scoped_dhcp_without_dns_or_gateway(self):
        req = Request("wlp4s0", "TCV", "5", 36, 80, 48989, True)
        cmd = dnsmasq_args(req)
        for option in (
            "--conf-file=/dev/null",
            "--port=0",
            "--interface=wlp4s0",
            "--dhcp-option=3",
            "--dhcp-option=6",
        ):
            self.assertIn(option, cmd)
        self.assertIn('port="67"', rules_for(req)[-1])
        text = isolation_rules(req, "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa")
        self.assertIn('iifname "wlp4s0" drop', text)
        self.assertIn('oifname "wlp4s0" drop', text)

    def test_dhcp_pool_matches_streaming_firewall_for_all_services(self):
        for service, port, ports in (
            ("sunshine", 48989, ()),
            ("steam", 0, ()),
            ("custom", 0, ("tcp/8001",)),
        ):
            with self.subTest(service=service):
                req = Request("wlp4s0", "TCV", "5", 36, 80, port, True, service, ports)
                option = next(a for a in dnsmasq_args(req) if a.startswith("--dhcp-range="))
                start, end, _, _ = option.split("=", 1)[1].split(",")
                pool = set(range(int(IPv4Address(start)), int(IPv4Address(end)) + 1))
                self.assertGreaterEqual(len(pool), 2)
                self.assertEqual(pool, {int(ip) for ip in IPv4Network("10.77.77.16/29")})
                rules = rules_for(req)
                self.assertEqual(len(rules), {"sunshine": 5, "steam": 7, "custom": 2}[service])
                for rule in rules[:-1]:
                    source = re.search(r'source address="([^"]+)"', rule)
                    if source is None:
                        self.fail(f"Missing source restriction: {rule}")
                    self.assertEqual({int(ip) for ip in IPv4Network(source.group(1))}, pool)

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
