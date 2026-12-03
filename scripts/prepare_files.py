#!/usr/bin/env python3
"""Prepare a user-selected private workspace, then check files and optionally probe VPN TCP endpoints."""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sync_repos import canonical_url, parse_list
from vpn_preflight import check_network

PROJECT = Path(__file__).resolve().parent.parent


def absolute_path(value):
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError('Provide the absolute workspace path chosen by the user')
    return path.resolve()


def initialize(work_dir):
    root = absolute_path(work_dir)
    if root == Path(root.anchor) or root == Path.home():
        raise ValueError('Choose a dedicated workspace directory')
    if root == PROJECT or PROJECT in root.parents:
        relative = str(root.relative_to(PROJECT))+'/'
        ignored = subprocess.run(['git', '-C', str(PROJECT), 'check-ignore', '--no-index', relative],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        if not ignored:
            raise ValueError('Choose a workspace outside the public checkout or inside its ignored .local directory')
    if (root/'repos').is_symlink():
        raise ValueError('repos must not be a symlink')
    # Protect newly created directories without chmod-ing existing user directories.
    previous = os.umask(0o077)
    try:
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        (root/'repos').mkdir(exist_ok=True, mode=0o700)
    finally:
        os.umask(previous)
    print('Workspace: '+str(root))
    print('Repository destination: '+str(root/'repos'))
    print('File preparation is waiting for the user. Put these files in the workspace:')
    print('  repo.txt               repository URLs, one per line')
    print('  openvpn-cn.conf        the selected cn VPN profile; or openvpn-jp.conf for jp')
    print('  vpn.auth               username on line 1, password on line 2')
    print('  known_hosts            verified Git server public host keys')
    print('Keep the SSH private key at its existing location; use SSH_KEY_PATH if needed.')
    print('No example credentials were copied. No VPN, image pull or container was started.')
    return root


def example_host(host):
    return host == 'example.com' or host.endswith(('.example.com', '.invalid'))


def profile_problem(text):
    if 'REPLACE_WITH_' in text or 'YOUR_VPN_' in text:
        return 'VPN profile still contains example placeholders'
    remotes = []
    secret_tag = None
    inline = {'ca', 'cert', 'key', 'tls-auth', 'tls-crypt', 'secret', 'auth-user-pass'}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('</'):
            if secret_tag == line[2:].split('>', 1)[0]:
                secret_tag = None
            continue
        if line.startswith('<'):
            tag = line[1:].split('>', 1)[0]
            if tag in inline:
                secret_tag = tag
            continue
        if secret_tag or not line or line.startswith(('#', ';')):
            continue
        fields = shlex.split(line, comments=True)
        if fields and fields[0] == 'remote' and len(fields) > 1:
            remotes.append(fields[1])
        if fields and fields[0] in {'ca', 'cert', 'key', 'tls-auth', 'tls-crypt', 'pkcs12'}:
            if len(fields) > 1 and fields[1] != '[inline]':
                return 'VPN profile references external certificate/key files; use inline data or adapt the mounts first'
    if not remotes:
        return 'VPN profile has no remote server'
    if any(example_host(host) for host in remotes):
        return 'VPN profile still points to an example server'
    return None


def check_files(config_dir, profile, repos_file=None, known_hosts=None, ssh_key=None, snapshot_url=None):
    root = Path(config_dir).expanduser().resolve()
    if repos_file is None:
        selected = root/'repo.txt'
        repos_file = selected if selected.exists() else root/'repositories.txt'
        if not repos_file.exists():
            repos_file = selected
    repos_file = Path(repos_file).expanduser().resolve()
    known_hosts = Path(known_hosts).expanduser().resolve() if known_hosts else root/'known_hosts'
    ssh_key = Path(ssh_key).expanduser().resolve() if ssh_key else Path.home()/'.ssh/id_ed25519'
    files = {'VPN profile': root/('openvpn-'+profile+'.conf'), 'VPN authentication': root/'vpn.auth',
             'trusted Git host keys': known_hosts, 'SSH private key': ssh_key}
    if snapshot_url is None:
        files['repository list'] = repos_file
    problems = []
    available = {}
    for label, path in files.items():
        try:
            available[label] = path.is_file() and path.stat().st_size > 0
        except OSError:
            available[label] = False
        if not available[label]:
            problems.append('Missing or empty {}: {}'.format(label, path))
    hosts = set()
    try:
        if snapshot_url:
            hosts.add(canonical_url(snapshot_url)[1])
        elif available.get('repository list'):
            repositories = parse_list(repos_file.read_text(encoding='utf-8-sig'))
            hosts.update(item['host'] for item in repositories)
        if any(example_host(host) for host in hosts):
            problems.append('Repository list/URL still uses example hosts')
    except (ValueError, UnicodeError, OSError) as error:
        problems.append('Repository list/URL is invalid; check URL, branch and destination format')
    if available['VPN profile']:
        try:
            problem = profile_problem(files['VPN profile'].read_text())
            if problem:
                problems.append(problem)
        except (ValueError, UnicodeError, OSError):
            problems.append('VPN profile could not be parsed')
    if available['VPN authentication']:
        try:
            rows = files['VPN authentication'].read_text().splitlines()
            if len(rows) != 2 or not all(rows):
                problems.append('vpn.auth must contain exactly two nonempty lines')
            elif any('YOUR_' in row or 'REPLACE_WITH_' in row for row in rows):
                problems.append('vpn.auth still contains example credentials')
        except (UnicodeError, OSError):
            problems.append('vpn.auth could not be read')
    if available['trusted Git host keys']:
        for host in sorted(hosts):
            if example_host(host):
                continue
            result = subprocess.run(['ssh-keygen', '-F', host, '-f', str(known_hosts)],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if result.returncode:
                problems.append('known_hosts has no trusted record for '+host)
    if available['SSH private key']:
        result = subprocess.run(['ssh-keygen', '-y', '-P', '', '-f', str(ssh_key)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode:
            problems.append('SSH private key is invalid, encrypted, or has unsuitable permissions; check the key/agent setup')
    if problems:
        print('File preparation is not complete; do not start synchronization:', file=sys.stderr)
        for problem in problems:
            print('- '+problem, file=sys.stderr)
        return False
    print('Offline file check passed. Configuration: '+str(root))
    if snapshot_url is None:
        print('Repository list: '+str(repos_file))
    print('Offline file checks did not access the network. VPN and repository access still require runtime verification.')
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-dir')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--check-network', action='store_true', help='with --check, probe actual VPN TCP endpoints without VPN authentication')
    parser.add_argument('--network-timeout', type=float, default=30, help='DNS/connect deadline per endpoint, 0 < seconds <= 60')
    parser.add_argument('--profile', choices=('cn', 'jp'))
    parser.add_argument('--config-dir')
    parser.add_argument('--repos-file')
    parser.add_argument('--known-hosts')
    parser.add_argument('--ssh-key')
    parser.add_argument('--snapshot-url')
    args = parser.parse_args()
    if args.check_network and not args.check:
        parser.error('--check-network requires --check')
    if not args.check:
        if not args.work_dir:
            parser.error('First ask the user for a workspace, then provide --work-dir ABSOLUTE_PATH')
        initialize(args.work_dir)
        return 0
    if not args.profile or not (args.config_dir or args.work_dir):
        parser.error('--check requires --profile and --work-dir or --config-dir')
    config = args.config_dir or absolute_path(args.work_dir)
    if not check_files(config, args.profile, args.repos_file, args.known_hosts,
                       args.ssh_key or os.environ.get('SSH_KEY_PATH'), args.snapshot_url):
        return 1
    if args.check_network:
        text = (Path(config)/('openvpn-'+args.profile+'.conf')).read_text()
        return 0 if check_network(text, args.network_timeout) else 1
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, UnicodeError, OSError) as error:
        print('ERROR: '+str(error), file=sys.stderr)
        raise SystemExit(1)
