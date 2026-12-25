"""Session API shared by CLI and a future desktop frontend."""

import fcntl
import json
import os
import re
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from ipaddress import IPv4Network
from pathlib import Path
from uuid import uuid4

from .i18n import tr
from .radio import ACTIVATION_WIDTHS
from .services import STEAM_PORTS, custom_ports

GATEWAY = "10.77.77.1"
CLIENT = "10.77.77.2"
# Allowed DHCP source addresses, not the interface netmask (which remains /24).
DHCP_CLIENTS = IPv4Network("10.77.77.16/29")
INTERFACE_RE = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}")


def validate_interface(interface):
    if not INTERFACE_RE.fullmatch(interface):
        raise ValueError(tr("Invalid interface"))


@dataclass(frozen=True)
class Request:
    interface: str
    name: str
    band: str
    channel: int
    width: int
    port: int
    dhcp: bool = False
    service: str = "sunshine"
    ports: tuple = ()

    def validate(self):
        validate_interface(self.interface)
        if (
            not self.name.strip()
            or len(self.name.encode()) > 32
            or not self.name.isprintable()
            or self.name.startswith("-")
        ):
            raise ValueError(tr("Invalid SSID (1–32 bytes, no control characters)"))
        if self.width not in ACTIVATION_WIDTHS.get(self.band, ()):
            raise ValueError(tr("Band/width not supported"))
        if not 1 <= self.channel <= 196 or (
            self.service == "sunshine" and not 1024 <= self.port <= 65514
        ):
            raise ValueError(tr("Channel or base port out of range"))
        if self.service not in ("sunshine", "steam", "custom") or (
            self.service != "custom" and self.ports
        ):
            raise ValueError(tr("Invalid service or ports"))
        if self.service == "custom":
            custom_ports(self.ports)


def profile_args(req, uuid):
    return [
        "connection",
        "add",
        "save",
        "no",
        "type",
        "wifi",
        "ifname",
        req.interface,
        "con-name",
        req.name,
        "ssid",
        req.name,
        "mode",
        "ap",
        "autoconnect",
        "no",
        "--",
        "connection.uuid",
        uuid,
        "connection.zone",
        "block",
        "802-11-wireless.band",
        "bg" if req.band == "2.4" else "a",
        "802-11-wireless.channel",
        str(req.channel),
        "802-11-wireless.channel-width",
        str(req.width),
        "wifi-sec.key-mgmt",
        "wpa-psk",
        "wifi-sec.proto",
        "rsn",
        "wifi-sec.pairwise",
        "ccmp",
        "wifi-sec.group",
        "ccmp",
        "wifi-sec.psk-flags",
        "2",
        "ipv4.method",
        "manual",
        "ipv4.addresses",
        GATEWAY + "/24",
        "ipv4.never-default",
        "yes",
        "ipv6.method",
        "disabled",
    ]


def rules_for(req):
    p = req.port
    source = str(DHCP_CLIENTS) if req.dhcp else f"{CLIENT}/32"
    entries = (
        (f"tcp/{p - 5}", f"tcp/{p}", f"tcp/{p + 21}", f"udp/{p + 9}-{p + 11}")
        if req.service == "sunshine"
        else (STEAM_PORTS if req.service == "steam" else custom_ports(req.ports))
    )

    def rule(entry, destination):
        proto, port = entry.split("/")
        return (
            f'rule family="ipv4" source address="{source}" '
            f'destination address="{destination}/32" port port="{port}" '
            f'protocol="{proto}" accept'
        )

    rules = [rule(entry, GATEWAY) for entry in entries]
    if req.service == "steam":
        rules.extend(rule("udp/27036", dst) for dst in ("10.77.77.255", "255.255.255.255"))
    if req.dhcp:
        rules.append('rule family="ipv4" port port="67" protocol="udp" accept')
    return rules


class Engine:
    def __init__(self, host, path: Path):
        self.host, self.path = host, path

    @contextmanager
    def locked(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def read(self):
        return json.loads(self.path.read_text()) if self.path.exists() else None

    def save(self, state):
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump(state, file)
        tmp.replace(self.path)

    def start(self, req, secret):
        req.validate()
        if (
            not 8 <= len(secret) <= 63
            or not secret.isascii()
            or not secret.isprintable()
            or secret != secret.strip()
        ):
            raise ValueError(
                tr(
                    "The key must be 8–63 printable ASCII characters, with no leading or trailing spaces"
                )
            )
        with self.locked():
            if self.read():
                raise ValueError(tr("A session is already registered; use status or stop"))
            self.host.check_start(req)
            rules = rules_for(req)
            if any(self.host.rule(rule, "query") for rule in rules):
                raise ValueError(
                    tr("A rule with the same scope already exists; nothing was changed")
                )
            state = {
                "uuid": str(uuid4()),
                "request": asdict(req),
                "rules": [],
                "guard": False,
                "dhcp_unit": False,
            }
            self.save(state)
            try:
                if req.dhcp or req.service != "sunshine":
                    state["guard"] = True
                    self.save(state)
                    self.host.isolate(req, state["uuid"])
                self.host.add(req, state["uuid"])
                self.host.up(req, state["uuid"], secret)
                result = self.host.verify(req, state["uuid"])
                for rule in rules:
                    if self.host.rule(rule, "query"):
                        raise ValueError(tr("A rule with the same scope appeared during startup"))
                    state["rules"].append(rule)
                    self.save(state)
                    self.host.rule(rule, "add")
                if req.dhcp:
                    state["dhcp_unit"] = True
                    self.save(state)
                    self.host.dhcp_start(req, state["uuid"])
                return {**result, "dhcp": True} if req.dhcp else result
            except (Exception, KeyboardInterrupt) as exc:
                try:
                    self.cleanup(state)
                except Exception as rollback:
                    raise RuntimeError(
                        tr(
                            "{error}; incomplete cleanup: {rollback}; use stop",
                            error=exc,
                            rollback=rollback,
                        )
                    ) from exc
                raise

    def status(self):
        with self.locked():
            state = self.read()
            if state is None:
                return {"active": False}
            req = Request(**state["request"])
            return {
                **self.host.inspect(req, state["uuid"]),
                "dhcp": req.dhcp,
                "dhcp_running": self.host.dhcp_running(state["uuid"]) if req.dhcp else False,
                "rules_present": sum(self.host.rule(r, "query") for r in state["rules"]),
                "rules_expected": len(rules_for(req)),
            }

    def cleanup(self, state):
        errors = []
        if state.get("dhcp_unit"):
            try:
                self.host.dhcp_stop(state["uuid"])
            except Exception as exc:
                errors.append(str(exc))
        try:
            self.host.delete(state["uuid"])
        except Exception as exc:
            errors.append(str(exc))
        for rule in state["rules"]:
            try:
                if self.host.rule(rule, "query"):
                    self.host.rule(rule, "remove")
            except Exception as exc:
                errors.append(str(exc))
        if state.get("guard") and not errors:
            try:
                self.host.unisolate(state["uuid"])
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            raise RuntimeError("; ".join(errors))
        self.path.unlink(missing_ok=True)

    def stop(self):
        with self.locked():
            state = self.read()
            if state:
                self.cleanup(state)
