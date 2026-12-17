import unittest

from tcv_direct.discovery import parse_listeners
from tcv_direct.radio import parse_phy, rank


class DiscoveryTest(unittest.TestCase):
    def test_port_requires_matching_process_and_protocol_ports(self):
        def line(p, pid, name="sunshine", addr="0.0.0.0"):
            return f'LISTEN 0 16 {addr}:{p} 0.0.0.0:* users:(("{name}",pid={pid},fd=3))'

        data = "\n".join(
            [line(p, 1) for p in (48984, 48989, 48990, 49010)]
            + [line(p, 2, "apollo") for p in (47984, 47989, 48010)]
            + [line(p, 3, addr="127.0.0.1") for p in (50000, 50005, 50026)]
            + [line(51000, 4)]
        )
        self.assertEqual(
            [(x.program, x.port) for x in parse_listeners(data)],
            [("apollo", 47989), ("sunshine", 48989)],
        )

    def test_40_respects_direction_and_full_pair(self):
        phy = parse_phy(
            " * 5180.0 MHz [36] (20 dBm) (no HT40+)\n * 5200.0 MHz [40] (20 dBm)\n * 5220.0 MHz [44] (20 dBm)\n"
        )
        self.assertEqual([r.primaries for r in rank(phy, [], "5", 40)], [(40,)])
