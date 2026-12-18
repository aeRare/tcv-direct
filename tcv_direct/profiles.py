"""Per-user profiles shared by the desktop and CLI; never store credentials."""

import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path

from .core import Request
from .i18n import tr

FIELDS = set(Request.__dataclass_fields__)


def with_defaults(values):
    """Apply legacy profile defaults after any command-line overrides."""
    settings = dict(values)
    settings.setdefault("band", "5")
    settings.setdefault("width", 20 if settings["band"] == "2.4" else 80)
    settings.setdefault("name", "TCV-Direct")
    settings.setdefault("dhcp", False)
    return settings


def profile_path():
    return (
        Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        / "tcv-direct/profiles.json"
    )


def load(path=None):
    path = profile_path() if path is None else path
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (json.JSONDecodeError, UnicodeError):
        raise ValueError(tr("The profiles file is not valid JSON")) from None
    if not isinstance(data, dict):
        raise ValueError(tr("The profiles file must contain a JSON object"))
    if any(not isinstance(item, dict) or set(item) - FIELDS for item in data.values()):
        raise ValueError(tr("The profiles contain unsupported fields; no profiles were loaded"))
    return data


def put(label, request, path=None):
    path = profile_path() if path is None else path
    if (
        not isinstance(label, str)
        or not label.strip()
        or not label.isprintable()
        or len(label) > 64
    ):
        raise ValueError(tr("The profile name must be 1 to 64 printable characters"))
    request.validate()
    data = load(path)
    data[label] = asdict(request)
    write_json(path, data)
    return data


def write_json(path, data):
    """Atomically update a per-user configuration file."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, delete=False, encoding="utf-8"
    ) as out:
        tmp = Path(out.name)
        try:
            json.dump(data, out, indent=2, ensure_ascii=False)
            out.write("\n")
            out.flush()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
