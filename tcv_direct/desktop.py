"""Compatibility entry point for earlier desktop callers; Qt owns the UI."""

from .core import Request


class DesktopActions:
    def __init__(self, host, engine):
        self.host, self.engine = host, engine

    def scan(self, iface, band, width):
        return self.host.survey(iface, band, width)

    def start(self, iface, name, band, channel, width, port, secret, dhcp=False):
        return self.engine.start(Request(iface, name, band, channel, width, port, dhcp), secret)

    def status(self):
        return self.engine.status()

    def stop(self):
        self.engine.stop()
        return self.status()


def main():
    from .qt_window import main as start_qt

    return start_qt()


if __name__ == "__main__":
    raise SystemExit(main())
