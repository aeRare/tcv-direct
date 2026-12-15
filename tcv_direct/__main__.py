"""Terminal frontend; the GUI can import the same Engine without invoking CLI."""
import argparse
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys

from .core import Engine, Request
from .linux import LinuxHost


def main(argv=None):
    parser = argparse.ArgumentParser(prog='tcv-direct')
    parser.add_argument('--json', action='store_true', help='salida estructurada')
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('scan','start','status','stop'):
        child = sub.add_parser(command)
        if command in ('scan','start'):
            child.add_argument('--interface')
            child.add_argument('--band', choices=('2.4','5'))
            child.add_argument('--width', type=int, choices=(20,40,80))
        if command == 'start':
            child.add_argument('--profile', help='perfil definido en profiles.json')
            child.add_argument('--name', help='nombre de la red (SSID)')
            child.add_argument('--channel', type=int, help='si se omite, usa la primera recomendación')
            child.add_argument('--port', type=int, help='puerto base de la instancia Sunshine')
            child.add_argument('--dhcp', action='store_true', default=None, help='asigna IP local a una tablet sin compartir Internet')
    args = parser.parse_args(argv)
    host = LinuxHost(firewall_admin=True)
    state = Path(os.environ.get('XDG_STATE_HOME', Path.home()/'.local/state'))/'tcv-direct/session.json'
    engine = Engine(host, state)
    try:
        if os.geteuid() == 0:
            raise ValueError('Ejecuta tcv-direct como usuario normal; solo firewalld usa sudo')
        if args.command == 'status':
            result = engine.status()
        elif args.command == 'stop':
            if engine.read():
                subprocess.run(['sudo','-v'],check=True)
            engine.stop()
            result = {'active':False}
        elif args.command == 'scan':
            if not args.interface:
                raise ValueError('Indica --interface')
            band = args.band or '5'
            width = args.width or (20 if band == '2.4' else 80)
            count, candidates = host.survey(args.interface, band, width)
            result = {'method':'señal y solapamiento estimado; no mide ocupación', 'band':band,'width_mhz':width,
                      'detected_bss':count, 'candidates':[vars(c) for c in candidates]}
        else:
            settings = {}
            if args.profile:
                config = Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))/'tcv-direct/profiles.json'
                settings.update(json.loads(config.read_text())[args.profile])
            for key in ('interface','name','band','channel','width','port','dhcp'):
                if getattr(args,key) is not None:
                    settings[key] = getattr(args,key)
            if 'interface' not in settings or 'port' not in settings:
                raise ValueError('Indica interfaz y puerto base, directamente o mediante perfil')
            settings.setdefault('band','5'); settings.setdefault('name','TCV-Direct')
            settings.setdefault('width',20 if settings['band']=='2.4' else 80)
            if 'channel' not in settings:
                count, candidates = host.survey(settings['interface'],settings['band'],settings['width'])
                if not count or not candidates:
                    raise ValueError('Sin datos para recomendar; elige un canal explícito después de verificarlo')
                settings['channel'] = candidates[0].channel
            req = Request(**settings)
            req.validate()
            host.check_start(req)
            if not sys.stdin.isatty():
                raise ValueError('Usa una terminal interactiva para ingresar la clave')
            secret = getpass.getpass('Clave WPA2 temporal: ')
            subprocess.run(['sudo','-v'],check=True)
            result = engine.start(req, secret)
        if args.json:
            print(json.dumps(result,ensure_ascii=False))
        elif args.command == 'scan':
            print(f"{result['band']} GHz · {result['width_mhz']} MHz · {result['detected_bss']} BSS; {result['method']}")
            if not result['detected_bss']:
                print('Escaneo vacío: no hay recomendación basada en señales; solo se listan candidatos válidos.')
            print('Primario | Bloque | Redes visibles | Índice relativo (menor es mejor)')
            for c in result['candidates']:
                print(f"{c['channel']:>8} | {','.join(map(str,c['block'])):>15} | {c['visible']:>14} | {c['score']:.3f}")
        else:
            for key,value in result.items():
                print(f'{key}: {value}')
            if result.get('active'):
                print('En Android: deja la IP en DHCP.' if result.get('dhcp') else
                      'En Android: IP estática 10.77.77.2/24; si exige puerta de enlace, usa 10.77.77.254.')
                print('Las aperturas de streaming caducan a los 30 minutos; usa stop al terminar.')
        return 0
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        print(f'tcv-direct: {exc}',file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('tcv-direct: cancelado',file=sys.stderr)
        return 130

if __name__ == '__main__':
    raise SystemExit(main())
