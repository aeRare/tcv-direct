"""Interface-scoped DHCP and a per-session forwarding guard."""

from uuid import UUID

from .core import DHCP_CLIENTS


def session_name(uuid: str) -> str:
    return "tcv_" + UUID(uuid).hex


def isolation_rules(req, uuid):
    req.validate()
    table = session_name(uuid)
    return (
        f"table inet {table} {{\n"
        " chain forward_guard {\n  type filter hook forward priority -10; policy accept;\n"
        f'  iifname "{req.interface}" drop\n  oifname "{req.interface}" drop\n'
        " }\n}\n"
    )


def dnsmasq_args(req):
    req.validate()
    return [
        "--keep-in-foreground",
        "--conf-file=/dev/null",
        "--pid-file=",
        "--port=0",
        "--interface=" + req.interface,
        "--bind-interfaces",
        "--leasefile-ro",
        "--dhcp-broadcast",
        f"--dhcp-range={DHCP_CLIENTS[0]},{DHCP_CLIENTS[-1]},255.255.255.0,1h",
        "--dhcp-option=3",
        "--dhcp-option=6",
    ]
