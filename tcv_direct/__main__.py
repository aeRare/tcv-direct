"""Terminal frontend. Like Qt, it delegates session changes to the system service."""

import argparse
import getpass
import json
import subprocess
import sys

from .client import BusClient
from .core import Request
from .i18n import configure, tr
from .linux import LinuxHost
from .profiles import load as load_profiles
from .profiles import with_defaults

SETTINGS = ("interface", "name", "band", "channel", "width", "port", "dhcp")


def select_mode(host, interface, band, width):
    options = host.radio_options(interface)[0]
    if band is None:
        band = next(
            (
                b
                for b in sorted(options, key=float, reverse=True)
                if options[b] and (width is None or width in options[b])
            ),
            None,
        )
    widths = options.get(band, ())
    if not widths or (width is not None and width not in widths):
        raise ValueError(tr("The radio does not advertise candidates for that band and width"))
    return band, max(widths) if width is None else width


def main(argv=None):
    configure()
    parser = argparse.ArgumentParser(prog="tcv-direct")
    parser.add_argument("--json", action="store_true", help=tr("structured output"))
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("capabilities", "scan", "start", "status", "stop"):
        child = sub.add_parser(command)
        if command in ("capabilities", "scan", "start"):
            child.add_argument("--interface", required=command == "capabilities")
        if command in ("scan", "start"):
            child.add_argument("--band")
            child.add_argument("--width", type=int)
        if command == "start":
            child.add_argument("--profile", help=tr("profile defined in profiles.json"))
            child.add_argument("--name", help=tr("network name (SSID)"))
            child.add_argument(
                "--channel", type=int, help=tr("if omitted, uses the first recommendation")
            )
            child.add_argument("--port", type=int, help=tr("base port of the Sunshine instance"))
            child.add_argument(
                "--dhcp",
                action="store_true",
                default=None,
                help=tr("assigns a local IP to a tablet without sharing Internet"),
            )
    args = parser.parse_args(argv)
    host = LinuxHost()
    engine = BusClient()
    try:
        if args.command == "status":
            result = engine.status()
        elif args.command == "stop":
            result = engine.stop()
        elif args.command == "capabilities":
            result = {"interface": args.interface, "bands": host.radio_capabilities(args.interface)}
            print(json.dumps(result, ensure_ascii=False, indent=None if args.json else 2))
            return 0
        elif args.command == "scan":
            if not args.interface:
                raise ValueError(tr("Specify --interface"))
            band, width = select_mode(host, args.interface, args.band, args.width)
            count, candidates = host.survey(args.interface, band, width)
            result = {
                "method": tr("signal and estimated overlap; does not measure occupancy"),
                "band": band,
                "width_mhz": width,
                "detected_bss": count,
                "candidates": [vars(c) for c in candidates],
            }
        else:
            settings = {}
            if args.profile:
                profiles = load_profiles()
                if args.profile not in profiles:
                    raise ValueError(tr("Unknown profile: {name}", name=args.profile))
                settings.update(profiles[args.profile])
            for key in SETTINGS:
                value = getattr(args, key)
                if value is not None:
                    settings[key] = value
            if "interface" not in settings or "port" not in settings:
                raise ValueError(
                    tr("Specify interface and base port, directly or through a profile")
                )
            settings["band"], settings["width"] = select_mode(
                host, settings["interface"], settings.get("band"), settings.get("width")
            )
            settings = with_defaults(settings)
            if "channel" not in settings:
                count, candidates = host.survey(
                    settings["interface"], settings["band"], settings["width"]
                )
                if not count or not candidates:
                    raise ValueError(
                        tr("No data to recommend; choose an explicit channel after verifying it")
                    )
                settings["channel"] = candidates[0].channel
            req = Request(**settings)
            req.validate()

            if not sys.stdin.isatty():
                raise ValueError(tr("Use an interactive terminal to enter the key"))
            secret = getpass.getpass(tr("Temporary WPA2 key: "))

            result = engine.start(req, secret)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        elif args.command == "scan":
            print(
                tr(
                    "{band} GHz · {width} MHz · {detected} BSS; {method}",
                    band=result["band"],
                    width=result["width_mhz"],
                    detected=result["detected_bss"],
                    method=result["method"],
                )
            )
            if not result["detected_bss"]:
                print(
                    tr(
                        "Empty scan: no signal-based recommendation; only valid candidates are listed."
                    )
                )
            print(tr("Primary | Block | Visible networks | Relative index (lower is better)"))
            for c in result["candidates"]:
                print(
                    f"{c['channel']:>8} | {','.join(map(str, c['block'])):>15} | "
                    f"{c['visible']:>14} | {c['score']:.3f}"
                )
        else:
            for key, value in result.items():
                print(f"{key}: {value}")
            if result.get("active"):
                print(
                    tr("On Android: leave IP on DHCP.")
                    if result.get("dhcp")
                    else tr(
                        "On Android: static IP 10.77.77.2/24; if it requires a gateway, use 10.77.77.254."
                    )
                )
                print(tr("Use stop to close the link and remove its firewall rules."))
        return 0
    except (
        OSError,
        RuntimeError,
        ValueError,
        TypeError,
        KeyError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"tcv-direct: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("tcv-direct: " + tr("cancelled"), file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
