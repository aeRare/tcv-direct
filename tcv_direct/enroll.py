"""Explicit administrative enrollment; replaces the small local allowlist."""
import argparse
import json
import os
import pwd
import tempfile
from .service import OPERATORS
from .services import custom_ports


def main():
    parser=argparse.ArgumentParser(description='Autoriza una cuenta local y puertos de Sunshine/Apollo para TCV Direct')
    parser.add_argument('user')
    parser.add_argument('ports',nargs='+',type=int)
    parser.add_argument('--steam',action='store_true',help='autoriza Steam Remote Play')
    parser.add_argument('--custom-port',action='append',default=[],metavar='tcp/PUERTO')
    args=parser.parse_args()
    if os.geteuid()!=0:
        parser.error('El alta inicial requiere administración')
    if any(not 1024<=p<=65514 for p in args.ports):
        parser.error('Puerto base fuera de rango')
    try: extra=custom_ports(args.custom_port) if args.custom_port else ()
    except ValueError as exc: parser.error(str(exc))
    try:
        entry=pwd.getpwnam(args.user)
    except KeyError:
        parser.error('La cuenta local no existe')
    if entry.pw_uid==0:
        parser.error('Autoriza una cuenta normal, no root')
    OPERATORS.parent.mkdir(mode=0o755,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=OPERATORS.parent,delete=False) as stream:
        json.dump({'operators':[{'uid':entry.pw_uid,'user':entry.pw_name}], 'ports':sorted(set(args.ports)), 'steam':args.steam,'custom_ports':extra},stream)
        temp=stream.name
    os.replace(temp,OPERATORS)
    print('Cuenta autorizada para TCV Direct; los permisos anteriores de TCV fueron reemplazados.')

if __name__=='__main__': main()
