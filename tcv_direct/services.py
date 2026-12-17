"""Streaming service choices and strict custom port parsing."""
import re

STEAM_PORTS = ('udp/27031', 'udp/27036', 'tcp/27036', 'tcp/27037')


def custom_ports(entries):
    if not isinstance(entries, (tuple, list)) or not 1 <= len(entries) <= 16:
        raise ValueError('Personalizado requiere de 1 a 16 puertos individuales')
    result=[]
    for entry in entries:
        match=re.fullmatch(r'(tcp|udp)/([1-9][0-9]{0,4})', entry) if isinstance(entry,str) else None
        if not match or int(match[2])>65535:
            raise ValueError('Usa tcp/PUERTO o udp/PUERTO, entre 1 y 65535, sin rangos')
        if entry in result:
            raise ValueError('No se admiten puertos duplicados')
        if entry == 'udp/67':
            raise ValueError('UDP 67 está reservado al DHCP de TCV Direct')
        result.append(entry)
    return tuple(result)


def steam_detected(text):
    for line in text.splitlines():
        cols=line.split(maxsplit=5)
        if (len(cols)==6 and cols[0]=='UNCONN' and cols[3] in ('0.0.0.0:27036','*:27036')
                and re.search(r'\("steam",pid=\d+,',cols[5],re.I)):
            return True
    return False


def authorize_custom(policy, entries):
    wanted=custom_ports(entries)
    if policy.get('allow_custom') is True:
        return
    missing=[port for port in wanted if port not in policy.get('custom_ports',[])]
    if missing:
        raise PermissionError('Modo Personalizado no habilitado para estos puertos: '+', '.join(missing)
                              +'. Autoriza el modo una sola vez con tcv-direct-enroll --allow-custom.')


def parse_custom_text(text):
    """Accept one or more explicit protocol/port pairs; do not infer protocols."""
    entries=[]
    for part in re.split(r'[,;\n]+',text.strip()):
        part=part.strip()
        if not part: continue
        match=re.fullmatch(r'(tcp|udp)\s*[/ :]+\s*([0-9]{1,5})',part,re.I)
        if not match:
            raise ValueError(f'Entrada inválida: {part[:60]}. Usa TCP/48989 o UDP 48998.')
        entry=f'{match[1].lower()}/{match[2]}'
        if entry not in entries: entries.append(entry)
    return custom_ports(entries)
