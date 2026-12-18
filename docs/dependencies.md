# TCV Direct · Dependency inventory

Source snapshot: preview 0.25, commit `a44fe4c`. See [runtime dependency map](dependencies.svg) and [session lifecycle](process.svg). This is a source and RPM manifest review, not a complete transitive SBOM or a performance benchmark.

| Technology | Who uses it and why | Scope |
|---|---|---|
| Python 3 and the standard library | Desktop, CLI and broker; parsing, JSON state, subprocesses and application logic | Runtime |
| PySide6 / Qt Widgets | Desktop, tray and QR rendering | Desktop only |
| `qrcode` | Builds the Wi-Fi QR matrix in memory | Desktop, when showing QR |
| System D-Bus and `dbus-python` | Desktop and CLI call `Start`, `Status` and `Stop`; broker checks caller identity | Session control |
| PyGObject / GLib | Server event loop in `service.py` | Broker only |
| systemd | D-Bus activation and supervision of the broker; temporary DHCP unit and status | Host runtime |
| NetworkManager / `nmcli` | Adapter and scan inventory, temporary AP profile, activation and teardown | Host runtime |
| `iw` and `iproute` (`ip`, `ss`) | Radio capabilities and actual AP settings, route verification and streaming listener discovery | Host runtime |
| firewalld / `firewall-cmd` | Temporary DHCP and streaming allowances, zone and rule checks | Host runtime |
| nftables / `nft` | Session-scoped forwarding guard when DHCP is enabled or a non-Sunshine preset requires it | Conditional execution |
| `dnsmasq` | Local-only DHCP when requested; no shared Internet | Conditional execution |
| Wi-Fi backend, kernel, driver and radio | Actual AP capability and channel negotiation; `wpa_supplicant` observed on MEI | Platform, mediated by NetworkManager |
| Sunshine / Apollo or Steam; Artemis / Steam Link | External producer and consumer; not imported or required by the RPM | User's streaming workflow |
| setuptools / rpmbuild | Build and package distribution | Not streaming runtime |

The RPM declares the host tools even where their execution is conditional. The Python metadata pins `qrcode==8.2`; that is not a claim about the actual distro package version selected by the RPM. The normal installed clients do not delegate privileged operations to general-purpose elevation commands.

## What to measure before changing a dependency

1. **Active status polling:** Qt schedules a status poll every 3.5 seconds. `Engine.status()` gathers live AP information and queries each owned firewall rule individually. Measure elapsed time, subprocess count and CPU in idle and active states. If this is material, test one runtime rule snapshot per poll with membership checks that preserve the existing owned-rule and error semantics. Keep immediate validation at activation and explicit cleanup at stop.
2. **Startup and scan latency:** time the inventory/scan path separately from rendering and compare cached width changes with a fresh radio scan. Consider removing redundant host queries before replacing NetworkManager, `iw` or the GUI toolkit.
3. **Streaming:** use the client overlay and host radio measurements to distinguish output FPS, network drops and RTT from control-plane work. TCV Direct does not encode or relay the media. The dependency map alone provides no basis to attribute a frame drop to Qt, Python, D-Bus or QR generation.

Review anchors: `packaging/tcv-direct.spec`, `pyproject.toml`, `tcv_direct/{qt_window,client,service,broker,core,linux,wifi_qr,dhcp}.py`. Nothing here changes a package, firewall or radio setting.
