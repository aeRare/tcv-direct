"""Linux adapter. All mutations are scoped to a temporary NM UUID and rich rules."""

import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from .core import CLIENT, GATEWAY, INTERFACE_RE, profile_args, validate_interface
from .dhcp import dnsmasq_args, isolation_rules, session_name
from .discovery import parse_listeners
from .i18n import tr
from .radio import ACTIVATION_WIDTHS, parse_phy, parse_scan, rank
from .services import steam_detected


class LinuxHost:
    def __init__(self, firewall_admin=False):
        self.firewall_admin = firewall_admin
        self.defaults = None

    def run(self, *args, check=True, input=None):
        env = dict(os.environ, LC_ALL="C")
        timeout = 90 if "/usr/bin/pkexec" in args else 35
        p = subprocess.run(
            args, env=env, text=True, input=input, capture_output=True, timeout=timeout
        )
        if check and p.returncode:
            raise RuntimeError(f"{args[0]}: {p.stderr.strip() or p.stdout.strip() or p.returncode}")
        return p

    def nm(self, *args):
        return self.run("nmcli", "-w", "20", *args).stdout.strip()

    def device(self, iface):
        return self.nm("-g", "GENERAL.STATE", "device", "show", iface).split()[0]

    def info(self, iface):
        return self.run("iw", "dev", iface, "info").stdout

    def adapters(self):
        result = []
        for line in self.nm("-t", "-f", "DEVICE,TYPE", "device", "status").splitlines():
            iface, _, kind = line.rpartition(":")
            if kind != "wifi" or not INTERFACE_RE.fullmatch(iface):
                continue
            product = self.nm("-g", "GENERAL.PRODUCT", "device", "show", iface)
            ap = self.nm("-g", "WIFI-PROPERTIES.AP", "device", "show", iface) == "yes"
            result.append(
                (
                    iface,
                    product if product not in ("", "--") else tr("Wi-Fi adapter"),
                    ap,
                    self.device(iface) == "30",
                )
            )
        return result

    def streaming_hosts(self):
        return parse_listeners(self.run("ss", "-H", "-ltnp").stdout)

    def has_steam(self):
        return steam_detected(self.run("ss", "-H", "-lunp").stdout)

    def phy(self, iface):
        validate_interface(iface)
        match = re.search(r"^\s*wiphy (\d+)", self.info(iface), re.M)
        if not match:
            raise ValueError(tr("Could not identify the interface radio"))
        phy = self.run("iw", "phy", "phy" + match[1], "info").stdout
        if not re.search(r"^\s*\* AP\s*$", phy, re.M):
            raise ValueError(tr("The radio does not advertise AP mode"))
        return phy

    def radio_capabilities(self, iface, *, phy=None):
        raw = self.phy(iface) if phy is None else phy
        if not re.search(r"^\s*\* AP\s*$", raw, re.M):
            raise ValueError(tr("The radio does not advertise AP mode"))
        bands = {}
        ranges = (("2.4", 2400, 2500), ("5", 5000, 5925), ("6", 5925, 7126), ("60", 57000, 71000))
        for part in re.split(r"^\s*Band \d+:", raw, flags=re.M):
            channels = parse_phy(part)
            if not channels:
                continue
            # HE/EHT data is listed per interface type; managed-only data is not AP evidence.
            ap_caps = [
                block
                for kind, block in re.findall(
                    r"(HE|EHT) Iftypes:([^\n]*(?:\n(?![ \t]*(?:HE|EHT) Iftypes:)[^\n]*)*)", part
                )
                if "AP" in re.findall(r"[\w/-]+", block.partition("\n")[0])
            ]
            modern = "\n".join(ap_caps)
            for band, low, high in ranges:
                rows = [channel for channel in channels if low <= channel.mhz < high]
                if not rows:
                    continue
                widths = {20} if band != "60" else set()
                if "HT20/HT40" in part or "HE40/2.4GHz" in modern:
                    widths.add(40)
                if "VHT Capabilities" in part or (
                    band in ("5", "6") and "HE40/HE80/5GHz" in modern
                ):
                    widths.update((40, 80))
                if re.search(r"\bHE160/", modern) or re.search(
                    r"Supported Channel Width:[ \t]*(?:160 ?MHz)", part
                ):
                    widths.update((40, 80, 160))
                if band == "6" and re.search(r"\b320MHz in 6GHz\b", modern):
                    widths.update((40, 80, 160, 320))
                policy = ACTIVATION_WIDTHS.get(band, ())
                selectable = tuple(w for w in policy if w in widths and rank(rows, [], band, w))
                restrictions = []
                if not policy or widths.difference(policy):
                    restrictions.append("activation_policy")
                if any(not channel.ap for channel in rows) or any(
                    w in widths and w not in selectable for w in policy
                ):
                    restrictions.append("channel_restrictions")
                bands[band] = {
                    "channels_reported": len(rows),
                    "channels_ap_candidates": sum(channel.ap for channel in rows),
                    "widths_reported_mhz": tuple(sorted(widths)),
                    "selectable_widths_mhz": selectable,
                    "limitations": restrictions,
                }
        return bands

    def radio_options(self, iface, *, phy=None):
        bands = self.radio_capabilities(iface, phy=phy)
        six = bands.get("6", {})
        return (
            {band: row["selectable_widths_mhz"] for band, row in bands.items()},
            six.get("channels_reported", 0),
            six.get("channels_ap_candidates", 0),
        )

    def survey(self, iface, band, width, *, scan=True):
        phy = self.phy(iface)
        if width not in self.radio_options(iface, phy=phy)[0].get(band, ()):
            raise ValueError(tr("The radio does not advertise candidates for that band and width"))
        neighbors = self.scan_neighbors(iface) if scan else []
        return len(neighbors), rank(parse_phy(phy), neighbors, band, width)

    def scan_neighbors(self, iface):
        if self.device(iface) != "30":
            raise ValueError(
                tr(
                    "Only scan while the Wi-Fi interface is disconnected; an active session is not interrupted"
                )
            )
        return parse_scan(
            self.nm(
                "-t",
                "-f",
                "BSSID,FREQ,SIGNAL",
                "device",
                "wifi",
                "list",
                "ifname",
                iface,
                "--rescan",
                "yes",
            )
        )

    def routes(self):
        return {
            family: json.loads(
                self.run("ip", family, "-j", "route", "show", "table", "all", "default").stdout
            )
            for family in ("-4", "-6")
        }

    def check_start(self, req):
        if self.device(req.interface) != "30":
            raise ValueError(tr("The interface must be managed and disconnected"))
        self.defaults = self.routes()
        if any(r.get("dev") == req.interface for rows in self.defaults.values() for r in rows):
            raise ValueError(tr("The interface is used by a default route"))
        existing = json.loads(
            self.run(
                "ip", "-4", "-j", "route", "show", "table", "all", "match", "10.77.77.0/24"
            ).stdout
        )
        if any(r.get("dst") != "default" for r in existing):
            raise ValueError(tr("The TCV subnet overlaps an existing route"))
        _, candidates = self.survey(req.interface, req.band, req.width, scan=False)
        if not any(req.channel in row.primaries for row in candidates):
            raise ValueError(tr("The channel/width is not among this radio's non-DFS candidates"))
        zone = self.run("firewall-cmd", "--info-zone=block").stdout
        if not re.search(r"^\s*target:\s*(?:%%REJECT%%|REJECT)\s*$", zone, re.M):
            raise ValueError(tr("Could not verify a restrictive block zone"))
        if req.dhcp:
            self.system_binary("dnsmasq")
        if req.dhcp or req.service != "sunshine":
            self.system_binary("nft")
            if not self.firewall_admin and os.geteuid() != 0:
                self.system_binary("pkexec")
            for field in ("interfaces", "sources"):
                values = re.search(r"^\s*" + field + r":[ \t]*(.*)$", zone, re.M)
                if not values or set(values[1].split()) - (
                    {req.interface} if field == "interfaces" else set()
                ):
                    raise ValueError(
                        tr(
                            "This service requires the block zone not to be shared with other interfaces or sources"
                        )
                    )

    @staticmethod
    def system_binary(name):
        for directory in ("/usr/sbin", "/usr/bin"):
            binary = Path(directory) / name
            if binary.is_file() and os.access(binary, os.X_OK):
                return str(binary)
        raise ValueError(
            tr("Missing {name}; install the system package before enabling automatic IP", name=name)
        )

    def admin(self, executable, *args, input=None, check=True):
        prefix = (
            ()
            if os.geteuid() == 0
            else (self.system_binary("sudo"), "-n")
            if self.firewall_admin
            else (self.system_binary("pkexec"),)
        )
        return self.run(*prefix, self.system_binary(executable), *args, input=input, check=check)

    def isolate(self, req, uuid):
        self.admin("nft", "-f", "-", input=isolation_rules(req, uuid))

    def unisolate(self, uuid):
        self.admin("nft", "destroy", "table", "inet", session_name(uuid))

    def dhcp_start(self, req, uuid):
        unit = session_name(uuid) + ".service"
        self.admin(
            "systemd-run",
            "--quiet",
            "--collect",
            "--unit=" + unit,
            "--service-type=exec",
            self.system_binary("dnsmasq"),
            *dnsmasq_args(req),
            "--log-facility=-",
        )
        endpoint = re.compile(r"%" + re.escape(req.interface) + r":67\s")
        for _ in range(12):
            if not self.dhcp_running(uuid):
                break
            if endpoint.search(self.run("ss", "-H", "-lun").stdout):
                return
            time.sleep(0.25)
        raise RuntimeError(
            tr(
                "Local DHCP did not open UDP 67 on the interface; check the journal of {unit}",
                unit=unit,
            )
        )

    def dhcp_running(self, uuid):
        return (
            self.run(
                "systemctl", "is-active", "--quiet", session_name(uuid) + ".service", check=False
            ).returncode
            == 0
        )

    def dhcp_stop(self, uuid):
        unit = session_name(uuid) + ".service"
        load = self.run(
            "systemctl", "show", "-p", "LoadState", "--value", unit, check=False
        ).stdout.strip()
        if load == "not-found":
            return
        self.admin("systemctl", "stop", unit)
        if self.dhcp_running(uuid):
            raise RuntimeError(tr("Local DHCP is still active: {unit}", unit=unit))

    def add(self, req, uuid):
        self.nm(*profile_args(req, uuid))

    def up(self, req, uuid, secret):
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
        if (
            not runtime.is_dir()
            or runtime.stat().st_uid != os.getuid()
            or runtime.stat().st_mode & 0o077
        ):
            raise ValueError(tr("No private runtime directory was found"))
        with tempfile.TemporaryDirectory(prefix="tcv-key-", dir=runtime) as directory:
            path = Path(directory) / "key"
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as file:
                file.write("802-11-wireless-security.psk:" + secret + "\n")
            try:
                self.nm(
                    "connection",
                    "up",
                    "uuid",
                    uuid,
                    "ifname",
                    req.interface,
                    "passwd-file",
                    str(path),
                )
            except RuntimeError:
                raise RuntimeError(
                    tr("NetworkManager did not activate the AP; check the NetworkManager journal")
                ) from None

    def inspect(self, req, uuid):
        active = self.nm("-t", "-f", "UUID,DEVICE", "connection", "show", "--active").splitlines()
        info = self.info(req.interface)
        match = re.search(r"channel (\d+) \((\d+) MHz\), width: (\d+) MHz", info)
        zone = self.run(
            "firewall-cmd", f"--get-zone-of-interface={req.interface}", check=False
        ).stdout.strip()
        route = json.loads(self.run("ip", "-4", "-j", "route", "get", CLIENT).stdout)[0]
        stations = self.run("iw", "dev", req.interface, "station", "dump", check=False)
        return {
            "active": f"{uuid}:{req.interface}" in active,
            "ssid": req.name,
            "interface": req.interface,
            "ap": bool(re.search(r"^\s*type AP\s*$", info, re.M)),
            "channel": int(match[1]) if match else None,
            "frequency_mhz": int(match[2]) if match else None,
            "width_mhz": int(match[3]) if match else None,
            "zone": zone,
            "client_route": route.get("dev"),
            "client_source": route.get("prefsrc"),
            "stations": len(re.findall(r"^Station ", stations.stdout, re.M))
            if not stations.returncode
            else None,
            "artemis": f"{GATEWAY}:{req.port}" if req.service == "sunshine" else None,
            "service": req.service,
            "gateway": GATEWAY,
            "client_ip": CLIENT + "/24",
        }

    def verify(self, req, uuid):
        status = self.inspect(req, uuid)
        if not (
            status["active"]
            and status["ap"]
            and status["zone"] == "block"
            and status["client_route"] == req.interface
            and status["client_source"] == GATEWAY
            and self.routes() == self.defaults
        ):
            raise ValueError(tr("Could not verify the access point, routes or firewall zone."))
        if (status["channel"], status["width_mhz"]) != (req.channel, req.width):
            raise ValueError(
                tr(
                    "Requested channel {channel} / {width} MHz; Wi-Fi started on {actual_channel} / {actual_width} MHz. Try another channel or width.",
                    channel=req.channel,
                    width=req.width,
                    actual_channel=status["channel"],
                    actual_width=status["width_mhz"],
                )
            )
        return status

    def rule(self, rule, action):
        prefix = ("sudo", "-n") if self.firewall_admin and action != "query" else ()
        p = self.run(
            *prefix,
            "firewall-cmd",
            "--zone=block",
            f"--{action}-rich-rule={rule}",
            check=False,
        )
        if action == "query" and p.returncode in (0, 1) and p.stdout.strip() in ("yes", "no"):
            return p.stdout.strip() == "yes"
        if p.returncode:
            raise RuntimeError(
                "firewalld: " + (p.stderr.strip() or p.stdout.strip() or str(p.returncode))
            )
        return True

    def delete(self, uuid):
        all_profiles = self.nm("-g", "UUID", "connection", "show").splitlines()
        if uuid in all_profiles:
            self.nm("connection", "delete", "uuid", uuid)
        if uuid in self.nm("-g", "UUID", "connection", "show").splitlines():
            raise RuntimeError(tr("The temporary profile is still present"))
