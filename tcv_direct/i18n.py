"""English source messages, optional packaged translations, per-user preference."""

import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

LOCALES = Path(__file__).with_name("locales")
_messages = {}
_language = "en"


def preference_path():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "tcv-direct" / "language"


def catalogs():
    result = {"en": ("English", {})}
    for path in sorted(LOCALES.glob("*.json")):
        if not re.fullmatch("[a-z]{2,3}(-[A-Z]{2})?", path.stem) or path.stem == "en":
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        name = data.pop("_language", None)
        if isinstance(name, str) and name and all(isinstance(v, str) and v for v in data.values()):
            result[path.stem] = name, data
    return result


def saved_language():
    try:
        return preference_path().read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return "en"


def save_language(code):
    if code not in catalogs():
        raise ValueError(tr("Unknown language"))
    path = preference_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
        tmp.write(code + "\n")
    os.replace(tmp.name, path)


def configure(code=None):
    # Called only by the interactive clients. The system service stays in English.
    global _messages, _language
    available = catalogs()
    requested = code or os.environ.get("TCV_DIRECT_LANG") or saved_language()
    _language = requested if requested in available else "en"
    _messages = available[_language][1]
    return _language


def current_language():
    return _language


def tr(message, **values):
    translated = _messages.get(message, message)
    if not values:
        return translated
    try:
        return translated.format(**values)
    except (ValueError, KeyError, IndexError, AttributeError):
        return message.format(**values)
