"""Per-user profiles shared by the desktop and CLI; never store credentials."""
import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path
from .core import Request

FIELDS = set(Request.__dataclass_fields__)


def profile_path():
    return Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))/'tcv-direct/profiles.json'


def load(path=None):
    path = profile_path() if path is None else path
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    if not isinstance(data,dict):
        raise ValueError('El archivo de perfiles debe contener un objeto JSON')
    if any(not isinstance(item,dict) or set(item)-FIELDS for item in data.values()):
        raise ValueError('Hay campos no admitidos en los perfiles; no se cargaron')
    return data


def put(label, request, path=None):
    path = profile_path() if path is None else path
    if not label.strip() or not label.isprintable() or len(label)>64:
        raise ValueError('El nombre del perfil debe tener entre 1 y 64 caracteres imprimibles')
    request.validate()
    data=load(path); data[label]=asdict(request)
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False,encoding='utf-8') as out:
        tmp=Path(out.name)
        try:
            json.dump(data,out,indent=2,ensure_ascii=False); out.write('\n'); out.flush()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    return data
