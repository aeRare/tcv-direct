"""Explicit administrative enrollment; replaces the small local allowlist."""

import argparse
import json
import os
import pwd
import tempfile
from pathlib import Path

from .i18n import tr
from .service import OPERATORS
from .services import custom_ports


def main():
    parser = argparse.ArgumentParser(
        description=tr("Authorize a local account and Sunshine/Apollo ports for TCV Direct")
    )
    parser.add_argument("user", nargs="?")
    parser.add_argument("ports", nargs="*", type=int)
    parser.add_argument("--steam", action="store_true", help=tr("authorize Steam Remote Play"))
    parser.add_argument("--custom-port", action="append", default=[], metavar=tr("tcp/PORT"))
    parser.add_argument(
        "--allow-custom",
        action="store_true",
        help=tr(
            "allows this account to choose TCP/UDP hotspot ports without another authorization"
        ),
    )
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error(tr("Initial enrollment requires administrator privileges"))
    if args.user is None:
        if not args.allow_custom or args.steam or args.custom_port:
            parser.error(
                tr(
                    "Specify an account and ports, or use only --allow-custom to extend the existing enrollment"
                )
            )
        try:
            policy = json.loads(OPERATORS.read_text(encoding="utf-8"))
            operators = policy.get("operators") if isinstance(policy, dict) else None
            if not isinstance(operators, list) or len(operators) != 1:
                raise ValueError(tr("An existing enrollment with a single account is required"))
        except (json.JSONDecodeError, UnicodeError):
            parser.error(tr("The existing enrollment file is not valid JSON"))
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        policy["allow_custom"] = True
        save(policy)
        print(tr("Custom mode authorized; previous TCV Direct permissions were preserved."))
        return
    if not args.ports:
        parser.error(tr("Specify at least one base port"))
    if any(not 1024 <= p <= 65514 for p in args.ports):
        parser.error(tr("Base port out of range"))
    try:
        extra = custom_ports(args.custom_port) if args.custom_port else ()
    except ValueError as exc:
        parser.error(str(exc))
    try:
        entry = pwd.getpwnam(args.user)
    except KeyError:
        parser.error(tr("The local account does not exist"))
    if entry.pw_uid == 0:
        parser.error(tr("Authorize a regular account, not root"))
    save(
        {
            "operators": [{"uid": entry.pw_uid, "user": entry.pw_name}],
            "ports": sorted(set(args.ports)),
            "steam": args.steam,
            "custom_ports": extra,
            "allow_custom": args.allow_custom,
        }
    )
    print(tr("Account authorized for TCV Direct; previous TCV permissions were replaced."))


def save(policy):
    OPERATORS.parent.mkdir(mode=0o755, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=OPERATORS.parent, delete=False, encoding="utf-8"
    ) as stream:
        tmp = Path(stream.name)
        try:
            json.dump(policy, stream)
            stream.flush()
            tmp.replace(OPERATORS)
        finally:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
