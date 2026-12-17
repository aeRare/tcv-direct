"""Narrow authorization boundary for the installed service."""

from pathlib import Path

from .core import Request
from .i18n import tr

FIELDS = dict(interface=str, name=str, band=str, channel=int, width=int, port=int, dhcp=bool)


def decode_request(data):
    if (
        type(data) is not dict
        or not FIELDS.keys() <= data.keys()
        or data.keys() - FIELDS.keys() - {"service", "ports"}
        or any(type(data[k]) is not t for k, t in FIELDS.items())
        or type(data.get("service", "sunshine")) is not str
        or type(data.get("ports", [])) is not list
    ):
        raise ValueError(tr("Invalid link options"))
    req = Request(**data)
    req.validate()
    return req


class Broker:
    def __init__(
        self, engine, owner: Path, authorized, port_allowed, service_allowed=lambda req: False
    ):
        self.engine, self.owner = engine, owner
        self.authorized, self.port_allowed = authorized, port_allowed
        self.service_allowed = service_allowed

    def check(self, uid):
        if uid != 0 and not self.authorized(uid):
            raise PermissionError(tr("Account not authorized for TCV Direct"))
        if self.engine.read() and uid != 0:
            owner = self.owner.read_text().strip() if self.owner.exists() else ""
            if owner != str(uid):
                raise PermissionError(tr("Only the session owner or root can control it"))

    def start(self, uid, data, secret):
        self.check(uid)
        if self.engine.read():
            raise ValueError(tr("A TCV Direct session is already active"))
        req = decode_request(data)
        if req.service == "sunshine" and not self.port_allowed(req.port):
            raise PermissionError(
                tr("The port does not match a local listening Sunshine/Apollo candidate")
            )
        if req.service != "sunshine" and not self.service_allowed(req):
            raise PermissionError(
                tr(
                    "Service not authorized or not detected. Check Steam enrollment and custom ports."
                )
            )
        if type(secret) is not str or not 8 <= len(secret) <= 63:
            raise ValueError(tr("Enter a WPA2 key of 8–63 characters"))
        self.owner.write_text(str(uid))
        try:
            self.engine.start(req, secret)
            return self.engine.status()
        finally:
            if not self.engine.read():
                self.owner.unlink(missing_ok=True)

    def status(self, uid):
        self.check(uid)
        return self.engine.status()

    def stop(self, uid):
        self.check(uid)
        self.engine.stop()
        self.owner.unlink(missing_ok=True)
        return {"active": False}
