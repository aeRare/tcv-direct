import unittest
from subprocess import CompletedProcess
from unittest.mock import patch

from tcv_direct.linux import LinuxHost


class FirewallRuleTest(unittest.TestCase):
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
