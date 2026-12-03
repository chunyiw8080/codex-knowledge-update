#!/usr/bin/env python3
"""Check the explicit public source set; never inspect or print private configs."""
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_FILES = {
    'prepare-files.sh', 'scripts/prepare_files.py', 'scripts/vpn_preflight.py', 'scripts/run-container.sh', 'tests/test_container_cleanup.py', 'tests/test_vpn_preflight.py', 'tests/test_prepare_files.py',
    '.gitignore', '.dockerignore', 'Dockerfile', 'README.md', 'build.sh',
    'entrypoint.sh', 'run-repos.sh', 'run-sync.sh', 'sync_repos.py',
    'vpn_helpers.py', 'dns-hook.py', 'repositories.txt', 'openvpn-cn.conf',
    'openvpn-jp.conf', 'vpn.auth', 'known_hosts.example',
    'tests/test_helpers.py', 'tests/test_sync_repos.py',
    'scripts/check_public_files.py',
    '.github/workflows/build-image.yml', 'pull-image.sh',
    'scripts/prepare-build-context.sh', 'scripts/publish-image-tags.sh',
    'tests/test_image_scripts.py', 'skills/skill-cn.md', 'skills/SKILL.md',
}


def main():
    result = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '-z'], capture_output=True)
    tracked = set(result.stdout.decode().strip('\0').split('\0')) if result.returncode == 0 and result.stdout else PUBLIC_FILES
    errors = []
    for name in sorted(tracked):
        if name not in PUBLIC_FILES:
            errors.append(name+': not in the public source allowlist')
            continue
        path = ROOT/name
        if path.is_symlink() or not path.is_file():
            errors.append(name+': missing, non-regular or symlink')
            continue
        text = path.read_text(encoding='utf-8')
        if re.search(r'-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----', text):
            errors.append(name+': private key material detected')
        if re.search(r'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})', text):
            errors.append(name+': token-like value detected')
    if (ROOT/'vpn.auth').read_text() != 'YOUR_VPN_USERNAME\nYOUR_VPN_PASSWORD\n':
        errors.append('vpn.auth: must remain the public placeholder')
    for name in ('openvpn-cn.conf', 'openvpn-jp.conf'):
        text = (ROOT/name).read_text()
        if 'REPLACE_WITH_YOUR_CLIENT_PRIVATE_KEY' not in text or 'example.com' not in text:
            errors.append(name+': must remain an example profile')
        if '-----BEGIN CERTIFICATE-----' in text:
            errors.append(name+': actual certificates must remain in ignored local config')
    for raw in (ROOT/'repositories.txt').read_text().splitlines():
        value = raw.split('#', 1)[0].strip()
        if not value:
            continue
        host = urlsplit(value.split()[0]).hostname or ''
        if not host.endswith('.example.com'):
            errors.append('repositories.txt: only example domains belong in the public template')
    if errors:
        print('\n'.join(errors), file=sys.stderr)
        return 1
    print('Public source check passed: {} files; config templates contain placeholders.'.format(len(tracked)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
