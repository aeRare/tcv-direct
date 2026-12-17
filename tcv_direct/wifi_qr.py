"""Wi-Fi QR data for Android's built-in network sharing format."""

from .i18n import tr


def payload(ssid: str, secret: str) -> str:
    def escaped(value):
        if not value or not value.isprintable() or value.endswith("\\"):
            raise ValueError(
                tr("The QR code needs a printable name and key that do not end with a backslash.")
            )
        return "".join(("\\" if c in '\\;,:"' else "") + c for c in value)

    return f"WIFI:T:WPA;S:{escaped(ssid)};P:{escaped(secret)};;"


def matrix(ssid: str, secret: str) -> list[list[bool]]:
    try:
        from qrcode import QRCode
    except ImportError:
        raise RuntimeError(
            tr("Install the QR dependency included in the package before using this function.")
        ) from None
    code = QRCode(border=4)
    code.add_data(payload(ssid, secret))
    return code.get_matrix()
