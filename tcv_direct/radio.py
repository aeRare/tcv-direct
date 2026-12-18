"""Radio survey heuristics; independent of CLI and host commands."""

import re
from dataclasses import dataclass

from .i18n import tr

BLOCKS_80 = (
    (36, 40, 44, 48),
    (52, 56, 60, 64),
    (100, 104, 108, 112),
    (116, 120, 124, 128),
    (132, 136, 140, 144),
    (149, 153, 157, 161),
    (165, 169, 173, 177),
)
# Modes this release can configure safely; this is not a hardware capability list.
ACTIVATION_WIDTHS = {"2.4": (20,), "5": (20, 40, 80)}


@dataclass(frozen=True)
class Channel:
    number: int
    mhz: int
    ap: bool
    wide: bool
    ht_plus: bool = True
    ht_minus: bool = True


@dataclass(frozen=True)
class Neighbor:
    mhz: int
    signal: int


@dataclass(frozen=True)
class Candidate:
    channel: int
    primaries: tuple[int, ...]
    score: float
    visible: int
    block: tuple[int, ...] = ()


def parse_phy(text: str) -> list[Channel]:
    rows = []
    for mhz, number, flags in re.findall(r"^\s*\* (\d+)(?:\.\d+)? MHz \[(\d+)\](.*)$", text, re.M):
        flags = flags.lower()
        ap = not any(
            flag in flags
            for flag in ("disabled", "no ir", "no-ir", "radar", "no 20mhz", "passive", "no ofdm")
        )
        rows.append(
            Channel(
                int(number),
                int(mhz),
                ap,
                "no 80mhz" not in flags,
                "no ht40+" not in flags,
                "no ht40-" not in flags,
            )
        )
    return rows


def parse_scan(text: str) -> list[Neighbor]:
    rows = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        bssid, frequency, signal = line.rsplit(":", 2)
        bssid = bssid.replace("\\:", ":").upper()
        if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", bssid):
            raise ValueError(tr("Invalid BSSID in scan"))
        neighbor = Neighbor(int(frequency.split()[0]), int(signal))
        if not 0 <= neighbor.signal <= 100:
            raise ValueError(tr("Signal out of range in scan"))
        if bssid not in rows or neighbor.signal > rows[bssid].signal:
            rows[bssid] = neighbor
    return list(rows.values())


def rank(phy: list[Channel], neighbors: list[Neighbor], band: str, width: int) -> list[Candidate]:
    if width not in ACTIVATION_WIDTHS.get(band, ()):
        raise ValueError(tr("Band/width combination not supported"))
    channels = {
        c.number: c
        for c in phy
        if c.ap and (2400 <= c.mhz < 2500 if band == "2.4" else 5000 <= c.mhz < 5900)
    }
    if width == 20:
        groups = [(n,) for n in sorted(channels)]
    elif width == 40:
        groups = [
            g[i : i + 2]
            for g in BLOCKS_80
            for i in (0, 2)
            if all(n in channels for n in g[i : i + 2])
        ]
    else:
        groups = [g for g in BLOCKS_80 if all(n in channels and channels[n].wide for n in g)]
    result = []
    for group in groups:
        primaries = (
            group
            if width != 40
            else tuple(
                n
                for i, n in enumerate(group)
                if (channels[n].ht_minus if i else channels[n].ht_plus)
            )
        )
        if not primaries:
            continue
        freqs = [channels[n].mhz for n in group]
        overlaps = [(a, max(0, 1 - min(abs(a.mhz - f) for f in freqs) / 20)) for a in neighbors]
        visible = [(a, overlap) for a, overlap in overlaps if overlap and a.signal]
        scores = {
            n: sum(
                (a.signal / 100) ** 2 * max(0, 1 - abs(a.mhz - channels[n].mhz) / 20)
                for a, _ in visible
            )
            for n in group
        }
        primary = min(primaries, key=lambda n: (scores[n], n))
        result.append(
            Candidate(
                primary,
                primaries,
                sum((a.signal / 100) ** 2 * o for a, o in visible),
                len(visible),
                group,
            )
        )
    return sorted(result, key=lambda c: (c.score, c.channel))


def recommend(phy, neighbors, options):
    """Favor 5 GHz and more capacity when estimated overlap is comparable."""
    choices = []
    for band, widths in options.items():
        for width in widths:
            rows = rank(phy, neighbors, band, width)
            if rows:
                # Small explicit preferences, in overlap-score units; not throughput.
                cost = (
                    rows[0].score
                    + (0.25 if band == "2.4" else 0)
                    + {20: 0.20, 40: 0.10, 80: 0}[width]
                )
                choices.append((cost, band != "5", -width, rows[0].channel, band, width, rows))
    if not choices:
        raise ValueError(tr("No band, width, and channel combinations are available"))
    return min(choices, key=lambda item: item[:4])[4:]
