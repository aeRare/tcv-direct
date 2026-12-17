"""System D-Bus adapter. The kernel-backed bus sender gives us the caller UID."""

import json
import os
import pwd
from pathlib import Path

from .broker import Broker
from .core import Engine
from .i18n import tr
from .linux import LinuxHost
from .services import authorize_custom

NAME = "org.tcv.Direct1"
OBJECT = "/org/tcv/Direct1"
RUNTIME = Path("/run/tcv-direct")
OPERATORS = Path("/etc/tcv-direct/operators.json")


def serve(broker, bus=None):
    import dbus
    import dbus.service
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib

    DBusGMainLoop(set_as_default=True)
    bus = bus or dbus.SystemBus()
    authority = bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus")
    credentials = dbus.Interface(authority, "org.freedesktop.DBus")
    name = dbus.service.BusName(NAME, bus=bus, do_not_queue=True)

    class Service(dbus.service.Object):
        def dispatch(self, sender, operation, *args):
            try:
                uid = int(credentials.GetConnectionUnixUser(sender))
                return json.dumps(operation(uid, *args), ensure_ascii=False)
            except PermissionError as exc:
                raise dbus.DBusException(str(exc), name=NAME + ".Denied") from None
            except (ValueError, RuntimeError, OSError) as exc:
                raise dbus.DBusException(str(exc), name=NAME + ".Failed") from None

        @dbus.service.method(NAME, in_signature="ss", out_signature="s", sender_keyword="sender")
        def Start(self, encoded, secret, sender=None):
            if len(encoded) > 2048 or len(secret) > 63:
                raise dbus.DBusException(tr("Request too large"), name=NAME + ".Failed")
            return self.dispatch(
                sender, lambda uid: broker.start(uid, json.loads(str(encoded)), str(secret))
            )

        @dbus.service.method(NAME, in_signature="", out_signature="s", sender_keyword="sender")
        def Status(self, sender=None):
            return self.dispatch(sender, broker.status)

        @dbus.service.method(NAME, in_signature="", out_signature="s", sender_keyword="sender")
        def Stop(self, sender=None):
            return self.dispatch(sender, broker.stop)

    # Keep the exported D-Bus object alive until the event loop returns.
    _service = Service(name, OBJECT)
    GLib.MainLoop().run()


def main():
    if os.geteuid() != 0:
        raise SystemExit(tr("The service must be started through systemd."))
    os.umask(0o077)
    host = LinuxHost()

    def load_policy():
        return json.loads(OPERATORS.read_text())

    def has_account(uid):
        try:
            policy = load_policy()
            return any(
                entry == {"uid": uid, "user": pwd.getpwuid(uid).pw_name}
                for entry in policy["operators"]
            )
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def allowed_port(port):
        try:
            return port in load_policy()["ports"] and any(
                s.port == port for s in host.streaming_hosts()
            )
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def allowed_service(req):
        try:
            policy = load_policy()
            if req.service == "steam":
                if policy.get("steam") is not True:
                    raise PermissionError(
                        tr(
                            "Steam Remote Play is not authorized. Enable it in TCV Direct enrollment."
                        )
                    )
                if not host.has_steam():
                    raise PermissionError(
                        tr(
                            "Steam Remote Play was not detected. Open Steam, enable Remote Play, and scan again."
                        )
                    )
                return True
            if req.service == "custom":
                authorize_custom(policy, req.ports)
                return True
            return False
        except PermissionError:
            raise
        except (OSError, ValueError, KeyError, TypeError):
            return False

    serve(
        Broker(
            Engine(host, RUNTIME / "session.json"),
            RUNTIME / "owner",
            has_account,
            allowed_port,
            allowed_service,
        )
    )


if __name__ == "__main__":
    main()
