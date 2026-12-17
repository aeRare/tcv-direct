"""Passive local discovery; never probes the LAN or modifies streaming servers."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Listener:
    program: str
    pid: int
    port: int


def parse_listeners(text: str) -> list[Listener]:
    groups = {}
    for line in text.splitlines():
        cols = line.split(maxsplit=5)
        if len(cols) != 6 or cols[0] != "LISTEN":
            continue
        addr, _, port = cols[3].rpartition(":")
        # Existing AP receives a new IPv4 address: do not offer LAN-only listeners.
        if addr not in ("0.0.0.0", "*") or not port.isdecimal():
            continue
        for name, pid in re.findall(r'\("(sunshine|apollo)",pid=(\d+),', cols[5], re.I):
            groups.setdefault((name.lower(), int(pid)), set()).add(int(port))
    found = [
        Listener(name, pid, p)
        for (name, pid), ports in groups.items()
        for p in ports
        if 1024 <= p <= 65514 and {p - 5, p + 21} <= ports
    ]
    return sorted(found, key=lambda x: (x.port, x.program, x.pid))
