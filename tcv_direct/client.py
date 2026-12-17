"""Unprivileged proxy used by both installed frontends."""

import json
from dataclasses import asdict

from .i18n import tr
from .service import NAME, OBJECT


class BusClient:
    def __init__(self, bus=None):
        self.bus = bus

    def call(self, method, *args):
        try:
            import dbus

            proxy = (self.bus or dbus.SystemBus()).get_object(NAME, OBJECT, introspect=False)
            raw = getattr(dbus.Interface(proxy, NAME), method)(*args, timeout=100)
            return json.loads(raw)
        except ImportError:
            raise RuntimeError(tr("The system D-Bus client is not installed.")) from None
        except dbus.DBusException as exc:
            raise RuntimeError(tr(exc.get_dbus_message())) from None

    def start(self, req, secret):
        return self.call("Start", json.dumps(asdict(req)), secret)

    def status(self):
        return self.call("Status")

    def stop(self):
        return self.call("Stop")
