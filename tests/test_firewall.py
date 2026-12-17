import unittest
from subprocess import CompletedProcess
from unittest.mock import patch

from tcv_direct.core import GATEWAY, Request
from tcv_direct.linux import LinuxHost


class FirewallRuleTest(unittest.TestCase):
    def test_radio_mismatch_reports_requested_and_actual_values(self):
        host = LinuxHost()
        host.defaults = {}
        req = Request("wlp4s0", "TCV", "5", 153, 40, 48989)
        status = dict(
            active=True,
            ap=True,
            zone="block",
            client_route="wlp4s0",
            client_source=GATEWAY,
            channel=157,
            width_mhz=20,
        )
        with (
            patch.object(host, "inspect", return_value=status),
            patch.object(host, "routes", return_value={}),
        ):
            with self.assertRaisesRegex(ValueError, r"153 / 40 MHz.+157 / 20 MHz"):
                host.verify(req, "test-session")

    def test_add_creates_runtime_rule_without_independent_expiry(self):
        host = LinuxHost()
        rule = 'rule family="ipv4" port port="67" protocol="udp" accept'
        # Stub only the OS boundary; never modify the test runner's firewall.
        with patch.object(
            host, "run", return_value=CompletedProcess([], 0, "success\n", "")
        ) as run:
            host.rule(rule, "add")
        self.assertEqual(
            run.call_args.args,
            (
                "firewall-cmd",
                "--zone=block",
                f"--add-rich-rule={rule}",
            ),
        )
