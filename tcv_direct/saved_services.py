"""Per-user named port sets; never consumed by the privileged service."""

import json

from .i18n import tr
from .profiles import profile_path, write_json
from .services import custom_ports


def service_path():
    return profile_path().with_name("services.json")


def valid_name(name):
    return isinstance(name, str) and 0 < len(name.strip()) <= 64 and name.isprintable()


def load(path=None):
    path = service_path() if path is None else path
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not all(valid_name(name) for name in data):
            raise ValueError
        return {name: custom_ports(ports) for name, ports in data.items()}
    except FileNotFoundError:
        return {}
    except ValueError as exc:
        raise ValueError(tr("The saved services file is invalid.")) from exc


def add(name, ports, path=None):
    path = service_path() if path is None else path
    if not valid_name(name):
        raise ValueError(tr("Enter a service name of 1 to 64 printable characters."))
    name = name.strip()
    data = load(path)
    if any(existing.casefold() == name.casefold() for existing in data):
        raise ValueError(tr("A saved service already uses that name."))
    data[name] = custom_ports(ports)
    write_json(path, data)
    return data
