#!/usr/bin/env python3
"""Small, offline-testable helpers. Never print VPN credentials or key material."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import shlex
import sys


def normalize_profile(text):
    """Translate removed server-certificate checks; preserve inline key blocks."""
    lines = text.splitlines()
    parsed = []
    block = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("</"):
            block = None
            continue
        if stripped.startswith("<"):
            block = stripped[1:].split(">", 1)[0]
            continue
        if block or not stripped or stripped.startswith(("#", ";")):
            continue
        words = shlex.split(stripped, comments=True)
        if words:
            parsed.append((index, words))
    cipher_lines = [i for i, words in parsed if words[0] == "data-ciphers"]
    has_modern_check = any(words[0] == "remote-cert-tls" for _, words in parsed)
    remove = set(cipher_lines[:-1])  # OpenVPN's existing last-value behavior.
    for index, words in parsed:
        if words[0] == "ns-cert-type":
            if words != ["ns-cert-type", "server"]:
                raise ValueError("Unsupported legacy certificate check; review the profile")
            if has_modern_check:
                remove.add(index)
            else:
                lines[index] = "remote-cert-tls server"
                has_modern_check = True
    return "\n".join(line for i, line in enumerate(lines) if i not in remove) + "\n"


def dns_config(environment, fallback=""):
    """Read OpenVPN-pushed DHCP options without evaluating shell text."""
    servers = []
    domains = []
    for name in sorted(environment):
        if not name.startswith("foreign_option_"):
            continue
        words = shlex.split(environment[name])
        if len(words) < 3 or words[0] != "dhcp-option":
            continue
        if words[1] in ("DNS", "DNS6"):
            servers.append(str(ipaddress.ip_address(words[2])))
        elif words[1] in ("DOMAIN", "DOMAIN-SEARCH"):
            for domain in words[2:]:
                if not domain or len(domain) > 253 or any(
                    c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-"
                    for c in domain
                ):
                    raise ValueError("Invalid pushed DNS search domain")
                domains.append(domain)
    if fallback.strip():
        # Explicit VPN_DNS takes precedence over pushed servers.
        servers = [str(ipaddress.ip_address(value)) for value in fallback.split()]
    if not servers:
        return None
    rows = ["# Generated inside the disposable VPN container"]
    rows += ["nameserver " + server for server in dict.fromkeys(servers)]
    if domains:
        rows.append("search " + " ".join(dict.fromkeys(domains)))
    rows.append("options timeout:2 attempts:2")
    return "\n".join(rows) + "\n"


def write_manifest(repository, output, commit, branch, profile, repository_url=""):
    root = Path(repository)
    records = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            records.append({"path": relative, "type": "symlink", "target": os.readlink(path)})
        elif path.is_file():
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            records.append({"path": relative, "type": "file", "sha256": digest.hexdigest()})
    if not records:
        raise ValueError("Refusing to export an empty repository snapshot")
    manifest = {
        "repository": repository_url,
        "commit": commit,
        "branch": branch,
        "vpn_profile": profile,
        "entries": records,
    }
    Path(output).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return len(records)


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != "normalize":
        raise SystemExit("Usage: vpn_helpers.py normalize INPUT OUTPUT")
    Path(sys.argv[3]).write_text(normalize_profile(Path(sys.argv[2]).read_text()))
