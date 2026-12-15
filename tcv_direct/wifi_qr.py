"""Wi-Fi QR data for Android's built-in network sharing format."""


def payload(ssid: str, secret: str) -> str:
    def escaped(value):
        if not value or not value.isprintable() or value.endswith('\\'):
            raise ValueError('El QR necesita un nombre y una clave imprimibles que no terminen en barra invertida.')
        return ''.join(('\\' if c in '\\;,:"' else '') + c for c in value)
    return f'WIFI:T:WPA;S:{escaped(ssid)};P:{escaped(secret)};;'


def matrix(ssid: str, secret: str) -> list[list[bool]]:
    try:
        from qrcode import QRCode
    except ImportError:
        raise RuntimeError('Instala la dependencia QR incluida en el paquete antes de usar esta función.') from None
    code = QRCode(border=4)
    code.add_data(payload(ssid, secret))
    return code.get_matrix()
