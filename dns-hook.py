#!/usr/bin/env python3
"""Apply VPN DNS only inside the Linux guest; restore it on disconnect."""
import os
from pathlib import Path
import sys

from vpn_helpers import dns_config

state = Path("/run/vpn")
resolver = Path("/etc/resolv.conf")
backup = state / "resolv.conf.before-vpn"
ready = state / "routes-ready"
event = os.environ.get("script_type", "")
if event == "route-up":
    config = dns_config(os.environ, os.environ.get("VPN_DNS", ""))
    if config is not None:
        if not backup.exists():
            backup.write_bytes(resolver.read_bytes() if resolver.exists() else b"")
        try:
            # Write in place, so a resolver bind mount is also supported if writable.
            resolver.write_text(config)
        except OSError:
            print("Cannot apply VPN DNS to guest /etc/resolv.conf", file=sys.stderr)
            raise
    ready.touch()
elif event in ("route-pre-down", "down"):
    ready.unlink(missing_ok=True)
    if backup.exists():
        resolver.write_bytes(backup.read_bytes())
