# TCV Direct

TCV stands for *Terminal de Cómputo Virtual* (Virtual Computing Terminal). TCV Direct creates a temporary, dedicated Wi-Fi access point on a Linux host for local streaming. It supports Sunshine/Apollo, Steam Remote Play, and explicit custom TCP/UDP ports.

TCV Direct is pre-release software. Use [GitHub Releases](https://github.com/aeRare/tcv-direct/releases) for the RPM, corresponding source and SHA-256 checksums. The tested hardware scope is limited; see the installation guide before using it on a host that depends on Wi-Fi for management.

- Session lifecycle and component boundary: [docs/process.svg](docs/process.svg)
- Runtime dependencies and what to measure: [dependency map](docs/dependencies.svg) and [inventory](docs/dependencies.md)
- Development, tests and translations: [docs/development.md](docs/development.md)
- Installation, build, upgrade and rollback: [INSTALL.md](INSTALL.md)
- Issues and pull requests: [CONTRIBUTING.md](CONTRIBUTING.md)

## What it does

- Creates a temporary NetworkManager Wi-Fi access point profile with a random UUID, WPA2-PSK security, a manual `10.77.77.1/24` address and `never-default`.
- Adds runtime `firewalld` rich rules in the `block` zone for the selected service. Streaming rules are scoped to traffic from the DHCP pool (`10.77.77.16–10.77.77.23`) or the static recovery address (`10.77.77.2` when DHCP is disabled) to the host (or to the specific Steam discovery broadcasts); DHCP adds a UDP 67 rule in the same zone.
- Optionally runs a transient `dnsmasq` unit that offers up to eight IPv4 leases (`10.77.77.16–10.77.77.23`, subnet `/24`), with no router and no DNS option. It is not a system-wide DHCP server.
- Adds a per-session `nftables` forwarding guard for the access-point interface when DHCP or a non-Sunshine service is used. It does not enable NAT or Internet sharing.
- Verifies what took effect after activation: active access point, channel, width, firewall zone, client route/source and unchanged default routes. A failed setup is rolled back.
- Stops idempotently: removes the owned profile UUID, owned firewall rules, transient DHCP unit and forwarding guard, and keeps the session record if cleanup fails so `stop` can be retried.

It does **not**:

- replace NetworkManager or modify unrelated connections;
- launch, configure or modify Sunshine, Apollo or Steam;
- share Internet, enable NAT, change global forwarding or change the regulatory domain;
- capture, encode or decode video; playback is between the streaming server and client;
- store the Wi-Fi passphrase in profiles, logs, arguments or session state;
- start a global DHCP daemon or open a network control socket (control is over the system D-Bus);
- start automatically at login.

## Limits and assumptions

- One Wi-Fi adapter in access-point mode, one active hotspot session at a time. Multiple clients can join with DHCP; concurrent streams depend on the streaming server and hardware. The adapter must be NetworkManager-managed, disconnected and not carrying a default route. A separate interface should keep management/Ethernet access available.
- Address plan: host `10.77.77.1`, DHCP pool `10.77.77.16–10.77.77.23` on a `/24`; `10.77.77.2` is the single-client fallback with DHCP disabled. In static recovery mode the tablet may also need gateway `10.77.77.254` if its client requires one. Neither DHCP nor the access point advertises Internet access.
- WPA2-PSK only, with an 8–63 character printable ASCII passphrase without leading or trailing whitespace. The SSID is 1–32 bytes.
- 2.4 GHz uses 20 MHz. 5 GHz supports 20, 40 or 80 MHz only where the radio announces non-DFS candidates for the full block. 6 GHz is reported only; DFS, 160 MHz and 320 MHz are not implemented. The effective channel and width are checked at activation, and a mismatch rolls back.
- The scan index compares signal and estimated channel overlap of access points visible to the host radio. It does not measure airtime utilisation, neighbour widths, non-Wi-Fi interference or conditions at the tablet. The recommendation only prefers 5 GHz or a wider channel when estimated overlap is comparable; it is not a throughput measurement.
- Service discovery reads local listening sockets only (`ss`). Detecting Sunshine, Apollo or Steam does not prove that streaming, pairing or playback works. The desktop and service do not probe the LAN.
- The application itself does not create an access point merely by being installed or launched. Activation is explicit.

## Architecture

[docs/process.svg](docs/process.svg) shows the session lifecycle: configure on an idle adapter, authorize over D-Bus, start the link, connect the client, stream, then stop and clean up. Startup failures roll back.

The code is split into a small number of layers:

- **Radio analysis** — `tcv_direct/radio.py` parses `iw` radio data and scan results and ranks non-DFS channel/width candidates. It is independent of the CLI and host commands.
- **Session engine** — `tcv_direct/core.py` owns the session state machine, locking, state file, firewall rule calculation and rollback/stop cleanup. `tcv_direct/linux.py` performs scoped NetworkManager, `iw`, `ip`, `firewalld`, `nft` and systemd operations. `tcv_direct/dhcp.py` supplies the scoped `dnsmasq` arguments and the per-session forwarding guard.
- **Privileged service** — `tcv_direct/service.py` runs as root under `tcv-direct.service` and serves `org.tcv.Direct1` on the system D-Bus at `/org/tcv/Direct1` with `Start`, `Status` and `Stop`. It resolves the caller's UID from the bus daemon, never from client data. `tcv_direct/broker.py` validates the typed request, enrollment policy, service permission and session ownership before calling the engine. `tcv_direct/enroll.py` is the administrative enrollment command.
- **Unprivileged clients** — `tcv_direct/__main__.py` is the `tcv-direct` CLI. `tcv_direct/qt_window.py` (with `theme.py` and `language_picker.py`) is the Qt 6 Widgets desktop `tcv-direct-desktop`. Both use `tcv_direct/client.py` for D-Bus calls. They read local adapter, radio and listener information directly for the UI and for `tcv-direct scan`; they do not call the session engine or perform privileged writes locally.
- **Profiles and language** — `tcv_direct/profiles.py` reads and writes the shared per-user profile file. The desktop preference is per user. The installed desktop is Qt only; `design/ventanas.html` is a static visual mockup of Qt Quick, Qt Widgets and GTK variants, not another implemented frontend. A compatibility module redirects legacy `tcv_direct.desktop` launches to Qt; the old Tk pilot is obsolete.

State and files:

| Path | Purpose |
| --- | --- |
| `/usr/libexec/tcv-direct/tcv_direct/` | Installed Python modules and locale catalogs |
| `/usr/bin/tcv-direct` | CLI entry point |
| `/usr/bin/tcv-direct-desktop` | Qt desktop entry point |
| `/usr/bin/tcv-direct-enroll` | Administrative enrollment command (root) |
| `/usr/lib/systemd/system/tcv-direct.service` | Hardened system service, D-Bus activated |
| `/usr/share/dbus-1/system-services/org.tcv.Direct1.service` and `/usr/share/dbus-1/system.d/org.tcv.Direct1.conf` | System D-Bus activation and policy |
| `/usr/share/applications/org.tcv.Direct1.desktop`, `/usr/share/icons/hicolor/scalable/apps/org.tcv.Direct1.svg` | Desktop launcher and icon |
| `/etc/tcv-direct/operators.json` | Administrator-managed enrollment policy; not owned by the RPM and preserved on removal |
| `/run/tcv-direct/` | Root-only runtime directory (`0700`): `session.json` (UUID, request, owned rules, flags; no passphrase) and `owner` (session owner UID) |
| `$XDG_CONFIG_HOME/tcv-direct/profiles.json` | Per-user saved profiles; defaults to `~/.config/tcv-direct/profiles.json`; never stores the passphrase |
| `$XDG_CONFIG_HOME/tcv-direct/services.json` | Per-user named sets of TCP/UDP ports; independent of enrollment and profiles |
| `$XDG_CONFIG_HOME/tcv-direct/language` | Per-user desktop language preference; defaults to `~/.config/tcv-direct/language` |

Session resources are namespaced by the session UUID: the temporary NetworkManager profile UUID, the transient systemd unit `tcv_<uuid>.service`, the `nftables` table `inet tcv_<uuid>`, and the recorded rich rules. Cleanup targets only those owned resources; an existing rule with the same scope causes activation to be refused rather than claimed or removed.

## Permission model

Installing the package and running `tcv-direct-enroll` are the only intended administrative steps. Daily activation, status and stop run as the normal desktop user and must not require `sudo`, `pkexec` or an authorization prompt.

- **Enrollment** (`/etc/tcv-direct/operators.json`) authorizes one local non-root account and its allowed Sunshine/Apollo base ports. It may also enable Steam Remote Play (`--steam`), store a closed list of exact custom TCP/UDP pairs (`--custom-port`), or enable the broader custom mode (`--allow-custom`). A full enrollment command with an account and ports replaces the previous policy. `sudo tcv-direct-enroll --allow-custom` is the additive form for an existing single-account enrollment: it preserves the account, base ports, Steam setting and custom-port list and only enables custom mode.
- **Caller identity** is the kernel-backed UID obtained from the system bus daemon for the D-Bus sender. The service does not trust an identity, UID or command line supplied by the client. Unauthorized callers are denied without fallback elevation.
- **Request validation** is server-side: only the typed request schema is accepted, with strict types and ranges; extra fields are rejected. Interface, SSID, band/width/channel, service, port and custom-pair validation happen independently of saved profiles.
- **Sunshine/Apollo** requires the requested base port to be both in the enrolled port list and currently detected as a local Sunshine/Apollo listener. A detected listener is not permission to open it.
- **Steam Remote Play** requires Steam to be enabled in the enrollment and a detected wildcard IPv4 UDP 27036 discovery socket owned by a `steam` process. The client is Steam Link.
- **Custom ports** must be 1–16 exact `tcp/PORT` or `udp/PORT` pairs between 1 and 65535, with no ranges or duplicates and with UDP 67 reserved for DHCP. The service accepts them either because the one-time custom mode is enabled or because every selected pair is in the enrolled closed list, and only opens the selected pairs for the active session. Enabling custom mode lets the tablet reach any service listening on the exact ports chosen in the app; use the closed list when you need an explicit allowlist.
- **Session ownership** is separate from enrollment. While a session exists, only its owner UID or root can control it. Other accounts, even if enrolled, cannot stop someone else's session. Only one session can be active.
- **Runtime isolation** comes from the temporary profile's `block` zone, scoped rich rules, optional DHCP, per-session forwarding guard and the service's preflight checks. The systemd unit adds its own hardening: `ProtectSystem=strict`, `ProtectHome=yes`, `NoNewPrivileges=yes`, `PrivateTmp=yes`, a `0700` runtime directory and umask `0077`.
- **Secrets**: the passphrase is prompted by the CLI on a TTY or entered masked in the desktop window, held in memory, cleared on stop, and never stored in profiles or session state. During activation it is passed to NetworkManager through a short-lived `0600` file in a private runtime directory; the temporary directory is removed after the call. If the process is killed at the wrong moment, a file can remain until runtime cleanup.

## Using TCV Direct

### Desktop (Qt 6 Widgets)

Launch **TCV Direct** from the application menu or run `tcv-direct-desktop` as the normal user, never with `sudo`. The window is a single compact view with:

- **Profile** — choose a saved profile or manual configuration, and **Save as profile…**. Selecting a profile only fills the form; it does not activate the link or restore the passphrase. To switch profiles, stop the active link first.
- **Connection** — adapter, Wi-Fi name, masked password with **Show**/**Hide** (the active field is read-only), band, width, editable channel, **Service**, and **Assign IP automatically** (checked by default). Field help is available from the ⓘ controls and tooltips.
- **Connect tablet** — after activation: the host IP (without a client name or port), instructions for automatic or static addressing, and **Show QR**. Use the port your streaming client requires, if any. The Wi-Fi QR contains credentials and is available only in the window that started the link. It is hidden when the window goes to the tray and cleared on stop.
- **Actions** — the app scans on startup if the adapter is idle. **Scan channels** refreshes the candidates without changing the selected channel. **Select recommended** fills the editable band, width and channel without activating or saving. **Activate** uses the values currently in the form. **Stop** removes the link and its owned resources.
- **Scan details** — reported radio capabilities, selectable widths and candidate blocks grouped by band and width. In the channel menu, `149: 153 / 157 / 161` means primary 149 plus the other channels in an 80 MHz block. Compare overlap indices only within the same band and width. The overlapping BSS count is the number of detected Wi-Fi transmitters contributing to the estimate, not airtime or congestion. Only activation verifies the effective primary and width.

The **Service** selector lists detected services first, saved services next, and **Custom ports…** last. Detection does not verify playback. Paste exact pairs separated by newlines, commas or semicolons (for example `tcp/48984, tcp/48989, udp/48998`). Choose **Use these ports** for the current draft or **Save as service…** for a reusable named set. Select a saved service and choose **Edit…** to rename it, revise its ports, save a copy or delete it after confirmation. Profiles store a copy of the port pairs and are not rewritten when a saved service changes. None of these actions opens ports or grants permission. Input is limited to 16 unique pairs; ranges and UDP 67 are rejected.

If the desktop provides a system tray, minimizing or closing the window hides it without stopping the link. The tray menu offers activate, deactivate, show status, select profile (when profiles exist), open and exit. Exit asks for confirmation and stops an active link first. Without a tray the app keeps normal close behaviour; if a link is active, closing asks for confirmation and exits the client, while the access point continues until it is stopped.

### Command line

Run as the normal user; `scan` is a local read-only observation, while `start`, `status` and `stop` use the system service and its permissions.

```sh
tcv-direct --json capabilities --interface wlan0
tcv-direct scan --interface wlan0 --band 5 --width 80
tcv-direct --json status
tcv-direct start --interface wlan0 --name TCV-Direct --band 5 --width 80 \
  --channel 36 --port 47989 --dhcp
tcv-direct stop
```

`start` prompts for the WPA2 passphrase on an interactive terminal; there is no passphrase option on the command line. If `--channel` is omitted it uses the first scan recommendation when data is available. If `--profile NAME` is used, values not overridden on the command line come from the profile for `--interface`, `--name`, `--band`, `--width`, `--channel`, `--port` and `--dhcp`. A profile may also carry `service` and `ports`; the CLI has no direct flags for Steam or custom ports, so select those in the desktop or save them in a profile. `--json` before the subcommand prints structured output.

If an authorized user cannot stop a session, root can recover with `sudo tcv-direct stop`.

### Profiles

Profiles live in `$XDG_CONFIG_HOME/tcv-direct/profiles.json` (default `~/.config/tcv-direct/profiles.json`). The Qt window, tray and CLI share them. A profile stores the request fields: `interface`, `name`, `band`, `channel`, `width`, `port`, `dhcp`, `service` and `ports`. It never stores the Wi-Fi key. An example for a Sunshine/Apollo setup:

```json
{
  "office": {
    "interface": "wlan0",
    "name": "TCV-Direct",
    "band": "5",
    "width": 80,
    "channel": 36,
    "port": 47989,
    "dhcp": true,
    "service": "sunshine",
    "ports": []
  }
}
```

### Language

The Qt window has a **Language** selector. English is the default; Spanish is supported. A selection is saved per user under `$XDG_CONFIG_HOME/tcv-direct/language` (default `~/.config/tcv-direct/language`), but it does **not** change the current window immediately: fully exit and reopen the application to apply it. With a tray, stop any active link first, then exit from the tray and relaunch. Language changes do not rewrite profiles. The interactive CLI and desktop clients use this per-user preference; the system service does not read it, so diagnostics from the service or system tools may stay in their original language. `TCV_DIRECT_LANG=en` or `es` temporarily overrides the saved preference for a client process.

## Operating safely

- Use a dedicated Wi-Fi adapter that is managed by NetworkManager, disconnected and not needed for management or Internet access. Keep Ethernet or another interface as the default route. Do not expect a single-radio device to provide upstream Wi-Fi and the access point at the same time.
- Stop any previous TCV Direct session before activating a new one, upgrading or removing the package: `tcv-direct status`, then `tcv-direct stop` (or root recovery).
- Use a new SSID and a temporary passphrase. Treat the QR as a credential: it contains the active SSID and passphrase. Show it only to the client you intend to connect, and close or stop the link when finished.
- The session firewall rules (streaming and DHCP allowance) have no independent timeout. They are runtime-only; Stop removes the access point, DHCP unit, isolation guard and the session's own rules. A firewall reload can still remove runtime rules.
- `stop` is idempotent and removes only resources recorded in the session state. If cleanup fails, the session record is retained for a retry; fix the reported problem and run `stop` again. Do not delete files under `/run/tcv-direct` manually, and do not uninstall while a session is registered.
- Do not open additional standard streaming ports or weaken firewall/service permissions to make a test connect. Correct the enrollment or the radio/firewall preconditions instead.
- Do not run the desktop or the whole CLI as root. Only installation, enrollment, and last-resort `sudo tcv-direct stop` are administrative actions.
- When DHCP fails, record the error and use static addressing only as a recovery fallback, not as evidence that automatic addressing works. In static mode set `10.77.77.2/24` on the tablet and try `10.77.77.254` as gateway only if the client requires it.

Useful status fields: `active`, `ap`, `ssid`, `interface`, `channel`, `frequency_mhz`, `width_mhz`, `zone`, `client_route`, `client_source`, `stations`, `artemis` (Sunshine/Apollo only), `service`, `gateway`, `client_ip`, `dhcp`, `dhcp_running`, `rules_present` and `rules_expected`. A healthy Sunshine link normally shows an active access point, zone `block`, `client_route` on the access-point interface, the expected rules present and the default route unchanged.

## Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| `status`/`stop` reports the account is not authorized | Account not enrolled, or signed in as a different user/UID | Run `sudo tcv-direct-enroll <user> <base-port>` as administrator; enrollment authorizes the local account by UID. Re-enrollment with account/ports replaces policy; use additive `--allow-custom` only when preserving it. |
| Another enrolled user cannot stop the active session | Session ownership is separate from enrollment | Ask the session owner to stop it, or use `sudo tcv-direct stop` as root recovery. |
| Desktop or CLI says the D-Bus client/service is unavailable | Service not running, D-Bus packages missing, or client run in an unusual environment | Check `systemctl status tcv-direct.service` and `journalctl -u tcv-direct.service`; verify system D-Bus packages. Run clients as the normal user, not root. |
| Adapter cannot be selected or start refuses the interface | Not NetworkManager-managed, not disconnected, used as default route, or subnet conflict | Use a dedicated interface in NetworkManager state disconnected; disconnect it from other networks; remove conflicting `10.77.77.0/24` routes; keep management on another interface. |
| Channel/width rejected or activation rolls back | Radio does not advertise AP/non-DFS support for that combination, or negotiated channel/width differs | Check `iw phy` and `iw dev <iface> info`; choose a 20/40/80 MHz non-DFS candidate advertised by the radio. 6 GHz, DFS, 160 and 320 MHz are unsupported. Effective channel/width is verified at activation. |
| Firewall rule error or “block zone” refusal | `firewalld` inactive, `block` zone not restrictive, or shared with other interfaces/sources | Restore a running firewalld with a `block` zone target `REJECT`/`%%REJECT%%` that does not list other interfaces or sources. Do not broaden zone access or open ports manually. |
| `status` shows fewer rules than expected | Runtime rules are missing, for example after a firewall reload | Stop and activate again. |
| Cleanup or stop failed | A NetworkManager, DHCP, firewall or `nftables` operation failed | Read the error and run `tcv-direct stop` again; the record is intentionally preserved. As a last resort use `sudo tcv-direct stop`. Never delete `/run/tcv-direct` state manually. |
| DHCP does not provide an address | `dnsmasq` missing, transient unit failed, or all DHCP leases in use | Ensure `dnsmasq` is installed; inspect the reported unit in the systemd journal; check whether the DHCP pool is exhausted. DHCP offers no gateway/DNS. If it fails, record the error and test static addressing only as a fallback with DHCP disabled. |
| Service selector has no Sunshine/Apollo entry, or port denied | No matching wildcard IPv4 listener/base-port pattern, listener on loopback only, or port not enrolled/detected | Start the streaming server and confirm it listens on IPv4 all interfaces; use a detected instance (or `--port`/a profile in the CLI) with an enrolled base port that the service still detects. Detection does not prove playback. |
| Steam option missing or denied | Steam Remote Play discovery socket not detected or not authorized | Open Steam, enable Remote Play so wildcard IPv4 UDP 27036 is listening, and enroll with `--steam`. Steam Cloud/Internet pairing is outside TCV Direct. |
| Custom ports refused | Custom mode or the exact pairs are not authorized, or list validation failed | Use 1–16 exact `tcp/PORT`/`udp/PORT` pairs without ranges/duplicates; enable custom mode with additive `sudo tcv-direct-enroll --allow-custom` or add each pair with `--custom-port` and re-enroll. |
| QR unavailable or not shown | `qrcode` dependency missing, link started from another client, or window hidden to tray | Install `python3-qrcode`; show the QR only in the window that activated the link and still holds the passphrase. The QR is hidden on tray hide and cleared on stop. |
| Language did not change immediately | Selection is saved for the next start | Exit the desktop completely from the tray and reopen it. English is default; Spanish is included. |
| Package install/remove refuses to proceed | A TCV Direct session is registered in `/run/tcv-direct/session.json` | Stop the link first with `tcv-direct stop` or root recovery. Do not delete the session record manually. |

## Development and design

See the [development guide](docs/development.md), [session lifecycle](docs/process.svg), [dependency map](docs/dependencies.svg), [dependency inventory](docs/dependencies.md) and [release preparation checklist](docs/release-preparation.md). `design/ventanas.html` is an interactive mockup only.

## License and development disclosure

TCV Direct is licensed under [GNU GPL version 3 only](LICENSE) (`GPL-3.0-only`). See [NOTICE](NOTICE) for copyright and project attribution. Independently installed dependencies retain their own licenses. The software is provided without warranty as described in the license.

TCV Direct is a personal project directed and managed by ae.Rare. Most of the code was generated with GPT and DeepSeek through the Pneuma agent running on Hermes Agent. AI tools also assisted with tests and documentation. Automated checks and on-device acceptance are reported separately in the release notes.
