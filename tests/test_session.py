import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tcv_direct.core import Engine, Request, profile_args


class Host:
    def __init__(self, fail_at=""):
        self.profile = False
        self.active = False
        self.rules = set()
        self.fail_at = fail_at

    def check_start(self, req):
        if self.fail_at == "preflight":
            raise ValueError("preflight")

    def add(self, req, uuid):
        self.profile = True

    def up(self, req, uuid, secret):
        self.active = True
        if self.fail_at == "up":
            raise ValueError("up")

    def verify(self, req, uuid):
        if self.fail_at == "verify":
            raise ValueError("verify")
        return {"channel": req.channel}

    def rule(self, rule, action):
        if action == "query":
            return rule in self.rules
        if action == "add":
            if self.fail_at == "rule" and self.rules:
                raise ValueError("rule")
            self.rules.add(rule)
        else:
            self.rules.discard(rule)

    def delete(self, uuid):
        self.profile = self.active = False


class SessionTest(unittest.TestCase):
    def engine(self, host):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        session = Path(tmp.name) / "session.json"
        return Engine(host, session), session

    def test_profile_is_ephemeral_and_does_not_route(self):
        args = profile_args(Request("wlp4s0", "TCV lab", "5", 149, 80, 48989), "id")
        for key in ("save", "autoconnect", "ipv4.never-default", "ipv4.method", "connection.zone"):
            self.assertEqual(
                args[args.index(key) + 1],
                dict(
                    save="no",
                    autoconnect="no",
                    **{
                        "ipv4.never-default": "yes",
                        "ipv4.method": "manual",
                        "connection.zone": "block",
                    },
                )[key],
            )

    def test_start_and_idempotent_stop_preserve_unrelated_rules(self):
        host = Host()
        host.rules.add("unrelated")
        engine, state = self.engine(host)
        self.assertEqual(
            engine.start(Request("wlp4s0", "TCV", "5", 149, 80, 48989), "abcdefgh")["channel"], 149
        )
        self.assertTrue(host.active and state.exists())
        self.assertEqual(len(host.rules), 5)
        engine.stop()
        engine.stop()
        self.assertFalse(host.profile or state.exists())
        self.assertEqual(host.rules, {"unrelated"})

    def test_partial_firewall_failure_rolls_back(self):
        host = Host("rule")
        engine, state = self.engine(host)
        with self.assertRaisesRegex(ValueError, "rule"):
            engine.start(Request("wlp4s0", "TCV", "2.4", 1, 20, 47989), "abcdefgh")
        self.assertFalse(host.active or host.rules or state.exists())

    def test_existing_rule_is_not_claimed_or_removed(self):
        req = Request("wlp4s0", "TCV", "5", 36, 80, 48989)
        from tcv_direct.core import rules_for

        host = Host()
        rule = rules_for(req)[0]
        host.rules.add(rule)
        engine, state = self.engine(host)
        with self.assertRaises(ValueError):
            engine.start(req, "abcdefgh")
        self.assertFalse(host.profile or state.exists())
        self.assertEqual(host.rules, {rule})

    def test_activation_failure_removes_created_profile(self):
        host = Host("up")
        engine, state = self.engine(host)
        with self.assertRaisesRegex(ValueError, "up"):
            engine.start(Request("wlp4s0", "TCV", "5", 36, 80, 48989), "abcdefgh")
        self.assertFalse(host.profile or host.rules or state.exists())
