# Installing TCV Direct 0.2.0

TCV Direct is a private preview of version 0.2.0. The private RPM is expected as:

```text
tcv-direct-0.2.0-0.17.alpha.noarch.rpm
```

It is an unsigned private candidate, not a public release. Installing it only installs files and service definitions: it does not create an access point, start a session or enroll an account. Installation and enrollment are the only intended administrative steps.

For the architecture, permission model, operating behaviour and troubleshooting, read [README.md](README.md). The session lifecycle is illustrated in [docs/process.svg](docs/process.svg); development and test workflows are in [docs/development.md](docs/development.md).

## Requirements

A Fedora-family Linux host with RPM and systemd, plus:

- NetworkManager (with `nmcli`), `firewalld`, `iw`, `iproute`, `nftables`, `dnsmasq` and `systemd`
- Python 3.10 or newer with `python3-dbus`, `python3-gobject`, `python3-pyside6` (Qt 6 Widgets) and `python3-qrcode`
- An administrator/root account for package installation and enrollment
- A Wi-Fi adapter that supports access-point mode, is managed by NetworkManager, is disconnected and does not carry the default route; another interface should keep Ethernet or management access available
- A `firewalld` zone named `block` with a restrictive target (`REJECT` or `%%REJECT%%`) that is not shared with other interfaces or sources, and no existing `10.77.77.0/24` route that conflicts with the TCV subnet
- A separate tablet or headset with Wi-Fi and the streaming client (Artemis for Sunshine/Apollo, Steam Link for Steam Remote Play)

The application does not configure Sunshine, Apollo or Steam, does not enable NAT or Internet sharing, and does not change the regulatory domain. The streaming server must already be running and reachable on the host.

## Install

### 1. Stop any existing session

If a previous TCV Direct build is installed, check and stop its session first:

```sh
tcv-direct status
tcv-direct stop
```

If the authorized account cannot stop it, use root recovery:

```sh
sudo tcv-direct stop
```

The RPM refuses installation or removal while `/run/tcv-direct/session.json` is present. Do not delete that file manually.

### 2. Install the RPM

From the directory containing the downloaded preview RPM:

```sh
sudo dnf install ./tcv-direct-0.2.0-0.17.alpha.noarch.rpm
```

The package is unsigned. Verify the artifact through your normal local-file process; if your package policy requires a signature check exception for this single file, apply it only after verifying the digest. Installation registers the systemd unit, D-Bus activation/policy, desktop launcher and icon, and the three commands `tcv-direct`, `tcv-direct-desktop` and `tcv-direct-enroll`. The service is D-Bus activated; no manual enable step is required for normal use.

Check that runtime dependencies resolve on the destination host:

```sh
rpm -q python3-dbus python3-gobject python3-pyside6 python3-qrcode \
  NetworkManager firewalld iw iproute nftables dnsmasq systemd
```

### 3. Enroll the operator account

Run enrollment as root once. Use a real local, non-root account and the base port(s) of the Sunshine/Apollo instance(s) you use. The example account `alice` and base port `47989` are placeholders; replace them with your values.

```sh
sudo tcv-direct-enroll alice 47989
```

The command authorizes that account and the listed base ports. Multiple base ports may be given separated by spaces. A base port must be between 1024 and 65514, and at activation it must also be currently detected as a local Sunshine/Apollo listener. Useful variants:

```sh
# Also allow Steam Remote Play / Steam Link
sudo tcv-direct-enroll alice 47989 --steam

# Keep an explicit closed list of custom TCP/UDP pairs
sudo tcv-direct-enroll alice 47989 --custom-port tcp/48989 --custom-port udp/48990

# Full enrollment that also enables the one-time custom-port mode
sudo tcv-direct-enroll alice 47989 --allow-custom

# Additive change to an existing single-account enrollment:
# keep its account, base ports, Steam and custom list, and enable custom mode
sudo tcv-direct-enroll --allow-custom
```

Custom pairs use exact `tcp/PORT` or `udp/PORT` syntax, 1–16 unique pairs, ports 1–65535, no ranges, no duplicates and no UDP 67 (reserved for TCV DHCP). Enabling custom mode lets the authorized account choose exact pairs in the app for each session; use the closed `--custom-port` list when you need a fixed allowlist.

Enrollment is single-account and a full command with account and ports **replaces** the previous policy. The additive `--allow-custom` form requires an existing enrollment with one account and preserves the other permissions. Root cannot be enrolled. Reinstalling or upgrading the GUI package alone does not require re-enrollment; run enrollment again only when changing the account or permissions.

### 4. Launch and verify

Launch **TCV Direct** from the desktop application menu, or run `tcv-direct-desktop` as the normal user. Never run the desktop as root. Use the CLI as the enrolled user except for the emergency stop described above.

1. Confirm the **Language** selector: English is the default and Spanish is supported. A language change is saved per user but takes effect only after a full restart of the application (with a tray, stop any active link, exit from the tray and reopen).
2. Select an adapter marked free/idle, an SSID, band, width and channel (or use **Scan channels** / **Select recommended**), the streaming **Service**, a temporary Wi-Fi password and **Assign IP automatically**. Keep the password out of profiles; it is never saved.
3. Press **Activate**. An authorized user should see no administrative password prompt. If a prompt appears, stop and check the enrollment and service rather than granting broader privileges.
4. Join from the tablet with **Show QR** (or the passphrase), wait for the address, and connect with Artemis or Steam Link. The desktop shows the Artemis endpoint for Sunshine/Apollo; in DHCP mode the address is assigned automatically. Static recovery is `10.77.77.2/24`, with gateway `10.77.77.254` only if the client insists.
5. Check `tcv-direct status` or the window status: access point active, zone `block`, expected rules present, client route on the access-point interface, and DHCP running when selected. Confirm the tablet is associated and test playback separately.
6. Press **Stop** (or run `tcv-direct stop`). Verify `status` reports inactive, the session profile and owned rules are gone, and `ip -4 route show default` still uses your management/Ethernet interface. Owned firewall rules also expire after 30 minutes, but the access point and DHCP do not stop automatically.

For detailed operating rules, profiles, custom ports, language and troubleshooting, see [README.md](README.md).

## Installed layout and permission boundary

The RPM installs:

- `/usr/bin/tcv-direct`, `/usr/bin/tcv-direct-desktop`, `/usr/bin/tcv-direct-enroll`
- `/usr/libexec/tcv-direct/tcv_direct/` (Python modules and locale catalogs)
- `/usr/lib/systemd/system/tcv-direct.service`
- `/usr/share/dbus-1/system-services/org.tcv.Direct1.service` and `/usr/share/dbus-1/system.d/org.tcv.Direct1.conf`
- `/usr/share/applications/org.tcv.Direct1.desktop` and `/usr/share/icons/hicolor/scalable/apps/org.tcv.Direct1.svg`

The enrollment policy is stored at `/etc/tcv-direct/operators.json`. The RPM does not own that file and preserves it on upgrade and removal. Runtime session state is root-only under `/run/tcv-direct/` (`0700`); it contains no Wi-Fi passphrase. Per-user settings are under `$XDG_CONFIG_HOME/tcv-direct/` (default `~/.config/tcv-direct/`): `profiles.json` and `language`.

The root service `tcv-direct.service` serves the narrow system D-Bus interface `org.tcv.Direct1` (`Start`, `Status`, `Stop`). It determines the caller UID from the system bus, validates the typed request and enrollment policy itself, requires the selected Sunshine/Apollo base port to be both authorized and detected, requires Steam authorization and detection for Steam, validates exact custom pairs, and limits control of an active session to its owner or root. The clients run unprivileged; there is no root GUI, no broad passwordless network-tool access and no fallback elevation for denied callers. The service runs in a hardened systemd unit (`ProtectSystem=strict`, `ProtectHome=yes`, `NoNewPrivileges=yes`, `PrivateTmp=yes`, `RuntimeDirectoryMode=0700`, `UMask=0077`).

## Upgrade and rollback

### Upgrade

Stop any active session, install the new reviewed RPM with `sudo dnf install ./tcv-direct-<version>.rpm`, and verify dependencies and `tcv-direct status`. The service is D-Bus activated and the package reloads systemd. Existing enrollment and user profiles are kept; re-enroll only if the account or allowed services/ports need to change. Do not install over a registered session.

### Build from source

Build in a Fedora-family development environment with `rpm-build` and tools needed by the spec (`rpmdev-setuptree` or equivalent directory setup is optional). From the repository root:

```sh
mkdir -p ~/rpmbuild/{BUILD,RPMS,SOURCES,SPECS,SRPMS}
git archive --prefix=tcv-direct-0.2.0/ HEAD | gzip > ~/rpmbuild/SOURCES/tcv-direct-0.2.0.tar.gz
rpmbuild -bb packaging/tcv-direct.spec
```

Use the exact reviewed commit or ref instead of `HEAD` when building a release candidate; the archive prefix must match `%setup` (`tcv-direct-0.2.0`). The spec's `Release` is `0.17.alpha`; on a host that defines `%{?dist}`, rpmbuild appends the distribution tag before `.noarch.rpm`. The expected private-preview filename without a host distribution suffix is `tcv-direct-0.2.0-0.17.alpha.noarch.rpm`.

Verify the built package:

```sh
rpm -qpl ~/rpmbuild/RPMS/noarch/tcv-direct-0.2.0-0.17.alpha*.noarch.rpm
rpm -qpR ~/rpmbuild/RPMS/noarch/tcv-direct-0.2.0-0.17.alpha*.noarch.rpm
```

Inspect payload paths and runtime requirements on the destination host. Verify digests with the RPM tooling, and report signature status separately: this private preview is unsigned, so a valid signature is not expected. Before packaging, run the checks in [docs/development.md](docs/development.md) from a fresh checkout or extracted source archive, including the unit suite and offscreen Qt smoke tests.

### Roll back

1. Stop the active session (`tcv-direct status`, `tcv-direct stop`; `sudo tcv-direct stop` only for recovery).
2. Install a previously reviewed RPM, for example:

   ```sh
   sudo dnf downgrade ./tcv-direct-0.2.0-0.15.alpha.noarch.rpm
   ```

   If a local downgrade is not accepted by dnf, use the RPM fallback:

   ```sh
   sudo rpm -Uvh --oldpackage ./tcv-direct-0.2.0-0.15.alpha.noarch.rpm
   ```

3. Verify the installed version, service state and enrollment. The enrollment file at `/etc/tcv-direct/operators.json` is preserved by package operations; keep a copy before changing enrollment if you may roll back across incompatible policy changes. If the older revision rejects the stored policy, re-enroll for that revision.

For source-level rollback, return to the previously reviewed commit/ref, rebuild from an archive of that exact ref, and run the documented checks before installing. No remote publication or deployment is part of this workflow.

## Uninstall and revoke authorization

Stop the link before removing the package:

```sh
tcv-direct status
tcv-direct stop
sudo dnf remove tcv-direct
```

Final removal stops `tcv-direct.service`, and `%preun` refuses if a session is still registered. Package removal keeps:

- `/etc/tcv-direct/operators.json` — authorization can be restored on a later install; revoking it is a separate explicit administrator action: `sudo rm /etc/tcv-direct/operators.json`
- per-user files under `$XDG_CONFIG_HOME/tcv-direct/` — profiles and language preference

Do not delete `/run/tcv-direct/` to force a cleanup. If `stop` reports an incomplete cleanup, fix the reported error and retry `stop` (or use root recovery); the session record is intentionally retained until cleanup succeeds.

## Install and runtime troubleshooting

| Symptom | What to check |
| --- | --- |
| `dnf` refuses install/remove | A session is registered in `/run/tcv-direct/session.json`; stop it first with `tcv-direct stop` or `sudo tcv-direct stop`. |
| Daily Activate or Stop prompts for a password or is denied | Confirm the logged-in account is the enrolled UID (`tcv-direct-enroll`), and check `journalctl -u tcv-direct.service`. Do not grant broad sudo/pkexec rights to work around it. |
| Service unavailable, D-Bus client missing | Check `systemctl status tcv-direct.service`, `journalctl -u tcv-direct.service`, and installed D-Bus packages. Run clients as the normal user, not root. |
| Adapter, channel or width unavailable | Interface must be NetworkManager-managed and disconnected, not the default route, with no conflicting `10.77.77.0/24` route. Radio must advertise AP mode and a non-DFS 20/40/80 MHz candidate; 6 GHz, DFS, 160 and 320 MHz are not supported. Check `iw phy` and `iw dev <iface> info`. |
| Firewall or block-zone error | `firewalld` must be running with a restrictive `block` zone that is not shared with other interfaces or sources. Do not open ports or change Sunshine settings to bypass it. |
| Rules missing after roughly 30 minutes | Session firewall rules (streaming and DHCP) have a 30-minute runtime timeout; the access point does not. Stop and activate again. |
| DHCP not assigning an address | Verify `dnsmasq` is installed and inspect the transient `tcv_<uuid>.service` logs in the journal; only one client is supported. Record failures before trying static recovery. |
| Sunshine/Apollo or Steam not selectable | Detection requires local wildcard IPv4 listeners (and Steam's UDP 27036 discovery socket). An enrolled base port must still be detected at activation. Detection does not verify playback. |
| Custom ports refused | Enable custom mode with the additive `sudo tcv-direct-enroll --allow-custom` on an existing single-account enrollment, or list exact `--custom-port` pairs. Input is validated as one 1–16 pair list. |
| QR not available | Install `python3-qrcode`; the QR is only available in the window that activated the link and holds the passphrase, and is cleared on stop. |
| Language change does not apply | Exit the desktop completely (from the tray if present) and reopen it. The preference is per user; English is default and Spanish is supported. |
| Cleanup failed | Keep the session record, fix the reported NetworkManager/DHCP/firewall issue, and retry `tcv-direct stop`; use `sudo tcv-direct stop` only as root recovery. |

More runtime troubleshooting and operating safety guidance is in [README.md](README.md).
