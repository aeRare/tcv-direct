"""Streaming service choices and strict custom port parsing."""

import re

from .i18n import tr

STEAM_PORTS = ("udp/27031", "udp/27036", "tcp/27036", "tcp/27037")


def custom_ports(entries):
    if not isinstance(entries, (tuple, list)) or not 1 <= len(entries) <= 16:
        raise ValueError(tr("Custom mode requires 1 to 16 individual ports"))
    result = []
    for entry in entries:
        match = (
            re.fullmatch(r"(tcp|udp)/([1-9][0-9]{0,4})", entry) if isinstance(entry, str) else None
        )
        if not match or int(match[2]) > 65535:
            raise ValueError(tr("Use tcp/PORT or udp/PORT, between 1 and 65535, without ranges"))
        if entry in result:
            raise ValueError(tr("Duplicate ports are not allowed"))
        if entry == "udp/67":
            raise ValueError(tr("UDP 67 is reserved for TCV Direct DHCP"))
        result.append(entry)
    return tuple(result)


def steam_detected(text):
    for line in text.splitlines():
        cols = line.split(maxsplit=5)
        if (
            len(cols) == 6
            and cols[0] == "UNCONN"
            and cols[3] in ("0.0.0.0:27036", "*:27036")
            and re.search(r'\("steam",pid=\d+,', cols[5], re.I)
        ):
            return True
    return False


def authorize_custom(policy, entries):
    wanted = custom_ports(entries)
    if policy.get("allow_custom") is True:
        return
    missing = [port for port in wanted if port not in policy.get("custom_ports", [])]
    if missing:
        raise PermissionError(
            tr(
                "Custom mode is not enabled for these ports: {ports}. "
                "Authorize the mode once with tcv-direct-enroll --allow-custom.",
                ports=", ".join(missing),
            )
        )


def parse_custom_text(text):
    """Accept one or more explicit protocol/port pairs; do not infer protocols."""
    entries = []
    for part in re.split(r"[,;\n]+", text.strip()):
        part = part.strip()
        if not part:
            continue
        match = re.fullmatch(r"(tcp|udp)\s*[/ :]+\s*([0-9]{1,5})", part, re.I)
        if not match:
            raise ValueError(
                tr("Invalid entry: {entry}. Use TCP/48989 or UDP 48998.", entry=part[:60])
            )
        entry = f"{match[1].lower()}/{match[2]}"
        if entry not in entries:
            entries.append(entry)
    return custom_ports(entries)
