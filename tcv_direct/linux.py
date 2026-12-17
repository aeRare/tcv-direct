"""Linux adapter. All mutations are scoped to a temporary NM UUID and rich rules."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from .core import CLIENT, GATEWAY, profile_args
from .radio import MODES, parse_phy, parse_scan, rank
from .discovery import parse_listeners
from .dhcp import dnsmasq_args, isolation_rules, session_name
from .services import steam_detected


class LinuxHost:
    def __init__(self, firewall_admin=False):
        self.firewall_admin = firewall_admin
        self.defaults = None

    def run(self, *args, check=True, input=None):
        env = dict(os.environ, LC_ALL='C')
        p = subprocess.run(args, env=env, text=True, input=input, capture_output=True, timeout=90 if '/usr/bin/pkexec' in args else 35)
        if check and p.returncode:
            raise RuntimeError(f'{args[0]}: {p.stderr.strip() or p.stdout.strip() or p.returncode}')
        return p

    def nm(self, *args):
        return self.run('nmcli','-w','20',*args).stdout.strip()

    def device(self, iface):
        return self.nm('-g','GENERAL.STATE','device','show',iface).split()[0]

    def info(self, iface):
        return self.run('iw','dev',iface,'info').stdout

    def adapters(self):
        result = []
        for line in self.nm('-t','-f','DEVICE,TYPE','device','status').splitlines():
            iface, _, kind = line.rpartition(':')
            if kind != 'wifi' or not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}', iface):
                continue
            product = self.nm('-g','GENERAL.PRODUCT','device','show',iface)
            ap = self.nm('-g','WIFI-PROPERTIES.AP','device','show',iface) == 'yes'
            result.append((iface, product if product not in ('','--') else 'Adaptador Wi-Fi',
                           ap, self.device(iface) == '30'))
        return result

    def streaming_hosts(self):
        return parse_listeners(self.run('ss','-H','-ltnp').stdout)

    def has_steam(self):
        return steam_detected(self.run('ss','-H','-lunp').stdout)

    def phy(self, iface):
        if not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}', iface):
            raise ValueError('Interfaz inválida')
        match = re.search(r'^\s*wiphy (\d+)', self.info(iface), re.M)
        if not match:
            raise ValueError('No se identificó la radio de la interfaz')
        phy = self.run('iw','phy','phy'+match[1],'info').stdout
        if not re.search(r'^\s*\* AP\s*$', phy, re.M):
            raise ValueError('La radio no anuncia modo AP')
        return phy

    def radio_options(self, iface, *, phy=None):
        if phy is None:
            phy = self.phy(iface)
        channels = parse_phy(phy)
        five = next((part for part in re.split(r'^\s*Band \d+:', phy, flags=re.M)
                     if any(5000 <= c.mhz < 5900 for c in parse_phy(part))), '')
        options = {band: tuple(w for w in widths if (w == 20 or (w == 40 and 'HT20/HT40' in five)
                                                     or (w == 80 and 'VHT Capabilities' in five))
                                      and rank(channels, [], band, w)) for band,widths in MODES.items()}
        six = [c for c in channels if 5925 <= c.mhz <= 7125]
        return options, len(six), sum(c.ap for c in six)

    def survey(self, iface, band, width, *, scan=True):
        phy = self.phy(iface)
        if width not in self.radio_options(iface, phy=phy)[0].get(band, ()):
            raise ValueError('La radio no anuncia candidatos para esa banda y ancho')
        neighbors = self.scan_neighbors(iface) if scan else []
        return len(neighbors), rank(parse_phy(phy), neighbors, band, width)

    def scan_neighbors(self,iface):
        if self.device(iface) != '30':
            raise ValueError('Solo se escanea con la interfaz Wi-Fi desconectada; no se interrumpe una sesión')
        return parse_scan(self.nm('-t','-f','BSSID,FREQ,SIGNAL','device','wifi','list',
                                  'ifname',iface,'--rescan','yes'))

    def routes(self):
        return {family: json.loads(self.run('ip',family,'-j','route','show','table','all','default').stdout)
                for family in ('-4','-6')}

    def check_start(self, req):
        if self.device(req.interface) != '30':
            raise ValueError('La interfaz debe estar gestionada y desconectada')
        self.defaults = self.routes()
        if any(r.get('dev') == req.interface for rows in self.defaults.values() for r in rows):
            raise ValueError('La interfaz se usa para una ruta por defecto')
        existing = json.loads(self.run('ip','-4','-j','route','show','table','all',
                                       'match','10.77.77.0/24').stdout)
        if any(r.get('dst') != 'default' for r in existing):
            raise ValueError('La subred de TCV se solapa con una ruta existente')
        _, candidates = self.survey(req.interface, req.band, req.width, scan=False)
        if not any(req.channel in row.primaries for row in candidates):
            raise ValueError('El canal/ancho no está entre los candidatos no DFS de esta radio')
        zone = self.run('firewall-cmd','--info-zone=block').stdout
        if not re.search(r'^\s*target:\s*(?:%%REJECT%%|REJECT)\s*$',zone,re.M):
            raise ValueError('No se pudo verificar una zona block restrictiva')
        if req.dhcp:
            self.system_binary('dnsmasq')
        if req.dhcp or req.service!='sunshine':
            self.system_binary('nft')
            if not self.firewall_admin and os.geteuid() != 0:
                self.system_binary('pkexec')
            for field in ('interfaces','sources'):
                values = re.search(r'^\s*'+field+r':[ \t]*(.*)$',zone,re.M)
                if not values or set(values[1].split()) - ({req.interface} if field == 'interfaces' else set()):
                    raise ValueError('Este servicio requiere que la zona block no se comparta con otras interfaces o fuentes')

    @staticmethod
    def system_binary(name):
        for directory in ('/usr/sbin','/usr/bin'):
            binary = Path(directory)/name
            if binary.is_file() and os.access(binary,os.X_OK):
                return str(binary)
        raise ValueError(f'Falta {name}; instala el paquete del sistema antes de activar IP automática')

    def admin(self, executable, *args, input=None, check=True):
        prefix = (() if os.geteuid()==0 else
                  (self.system_binary('sudo'),'-n') if self.firewall_admin else (self.system_binary('pkexec'),))
        return self.run(*prefix,self.system_binary(executable),*args,input=input,check=check)

    def isolate(self, req, uuid):
        self.admin('nft','-f','-',input=isolation_rules(req,uuid))

    def unisolate(self, uuid):
        self.admin('nft','destroy','table','inet',session_name(uuid))

    def dhcp_start(self, req, uuid):
        unit = session_name(uuid)+'.service'
        self.admin('systemd-run','--quiet','--collect','--unit='+unit,'--service-type=exec',
                   self.system_binary('dnsmasq'),*dnsmasq_args(req),'--log-facility=-')
        endpoint = re.compile(r'%'+re.escape(req.interface)+r':67\s')
        for _ in range(12):
            if not self.dhcp_running(uuid):
                break
            if endpoint.search(self.run('ss','-H','-lun').stdout):
                return
            time.sleep(.25)
        raise RuntimeError('El DHCP local no abrió UDP 67 en la interfaz; revisa el journal de '+unit)

    def dhcp_running(self, uuid):
        return self.run('systemctl','is-active','--quiet',session_name(uuid)+'.service',check=False).returncode == 0

    def dhcp_stop(self, uuid):
        unit = session_name(uuid)+'.service'
        load = self.run('systemctl','show','-p','LoadState','--value',unit,check=False).stdout.strip()
        if load == 'not-found':
            return
        self.admin('systemctl','stop',unit)
        if self.dhcp_running(uuid):
            raise RuntimeError('El DHCP local sigue activo: '+unit)

    def add(self, req, uuid):
        self.nm(*profile_args(req, uuid))

    def up(self, req, uuid, secret):
        runtime = Path(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}'))
        if not runtime.is_dir() or runtime.stat().st_uid != os.getuid() or runtime.stat().st_mode & 0o077:
            raise ValueError('No se encontró un directorio de runtime privado')
        with tempfile.TemporaryDirectory(prefix='tcv-key-', dir=runtime) as directory:
            path = Path(directory) / 'key'
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w') as file:
                file.write('802-11-wireless-security.psk:'+secret+'\n')
            try:
                self.nm('connection','up','uuid',uuid,'ifname',req.interface,'passwd-file',str(path))
            except RuntimeError:
                raise RuntimeError('NetworkManager no activó el AP; revisa el journal de NetworkManager') from None

    def inspect(self, req, uuid):
        active = self.nm('-t','-f','UUID,DEVICE','connection','show','--active').splitlines()
        info = self.info(req.interface)
        m = re.search(r'channel (\d+) \((\d+) MHz\), width: (\d+) MHz',info)
        zone = self.run('firewall-cmd',f'--get-zone-of-interface={req.interface}',check=False).stdout.strip()
        route = json.loads(self.run('ip','-4','-j','route','get',CLIENT).stdout)[0]
        stations = self.run('iw','dev',req.interface,'station','dump',check=False)
        return {'active':f'{uuid}:{req.interface}' in active, 'ssid':req.name,
                'interface':req.interface,'ap':bool(re.search(r'^\s*type AP\s*$',info,re.M)),
                'channel':int(m[1]) if m else None,'frequency_mhz':int(m[2]) if m else None,
                'width_mhz':int(m[3]) if m else None,'zone':zone,'client_route':route.get('dev'),
                'client_source':route.get('prefsrc'),'stations':len(re.findall(r'^Station ',stations.stdout,re.M)) if not stations.returncode else None,
                'artemis':f'{GATEWAY}:{req.port}' if req.service=='sunshine' else None,
                'service':req.service,'gateway':GATEWAY,'client_ip':CLIENT+'/24'}

    def verify(self, req, uuid):
        s = self.inspect(req,uuid)
        if not (s['active'] and s['ap'] and s['zone']=='block' and s['client_route']==req.interface
                and s['client_source']==GATEWAY and s['channel']==req.channel and s['width_mhz']==req.width
                and self.routes()==self.defaults):
            raise ValueError(f'AP/rutas/firewall no coinciden con lo solicitado: {s}')
        return s

    def rule(self, rule, action):
        prefix = ('sudo','-n') if self.firewall_admin and action != 'query' else ()
        p = self.run(*prefix,'firewall-cmd','--zone=block',f'--{action}-rich-rule={rule}',
                     *(['--timeout=30m'] if action=='add' else []),check=False)
        if action=='query' and p.returncode in (0,1) and p.stdout.strip() in ('yes','no'):
            return p.stdout.strip()=='yes'
        if p.returncode:
            raise RuntimeError('firewalld: '+(p.stderr.strip() or p.stdout.strip() or str(p.returncode)))
        return True

    def delete(self, uuid):
        all_profiles = self.nm('-g','UUID','connection','show').splitlines()
        if uuid in all_profiles:
            self.nm('connection','delete','uuid',uuid)
        if uuid in self.nm('-g','UUID','connection','show').splitlines():
            raise RuntimeError('El perfil temporal sigue presente')
