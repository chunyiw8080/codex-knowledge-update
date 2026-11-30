#!/usr/bin/env python3
"""Update mounted Git checkouts from a plain text list, without running repo code."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
import uuid


def log(message):
    print(message, flush=True)


def canonical_url(value):
    """Use SSH authentication for HTTPS GitLab-style URLs; never accept passwords."""
    if value.startswith(('https://', 'ssh://')):
        parsed = urlsplit(value)
        if parsed.query or parsed.fragment or parsed.password or not parsed.hostname:
            raise ValueError('Repository URL must not contain credentials, query or fragment')
        if parsed.scheme == 'https':
            if parsed.username or parsed.port not in (None, 443):
                raise ValueError('Only standard HTTPS URLs without embedded credentials are supported')
        elif parsed.username not in (None, 'git') or parsed.port not in (None, 22):
            raise ValueError('SSH URLs must use git and port 22')
        host, project = parsed.hostname, parsed.path.lstrip('/')
    else:
        match = re.fullmatch(r'git@([A-Za-z0-9.-]+):(.+)', value)
        if not match:
            raise ValueError('Use an HTTPS repository URL or git@host:group/repo.git')
        host, project = match.groups()
    if not re.fullmatch(r'[A-Za-z0-9.-]+', host):
        raise ValueError('Invalid Git host')
    project = project.removesuffix('.git') if hasattr(project, 'removesuffix') else (project[:-4] if project.endswith('.git') else project)
    parts = project.split('/')
    if len(parts) < 2 or any(not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', part) or part in ('.', '..') for part in parts):
        raise ValueError('Invalid repository group/path')
    return 'git@{}:{}.git'.format(host.lower(), '/'.join(parts)), host.lower(), parts[-1]


def parse_list(text):
    repositories = []
    folders, urls = set(), set()
    for line_number, line in enumerate(text.splitlines(), 1):
        fields = shlex.split(line, comments=True)
        if not fields:
            continue
        if len(fields) not in (1, 2, 3):
            raise ValueError('Line {}: expected URL [branch] [directory-name]'.format(line_number))
        try:
            url, host, name = canonical_url(fields[0])
        except ValueError as error:
            raise ValueError('Line {}: {}'.format(line_number, error)) from error
        branch = fields[1] if len(fields) >= 2 else None
        if branch == '-':
            branch = None
        folder = fields[2] if len(fields) == 3 else name
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', folder):
            raise ValueError('Line {}: directory must be one safe name under /repos'.format(line_number))
        if branch and (branch.startswith('-') or any(c.isspace() for c in branch)):
            raise ValueError('Line {}: invalid branch'.format(line_number))
        if folder in folders or url in urls:
            raise ValueError('Line {}: duplicate repository or destination'.format(line_number))
        folders.add(folder)
        urls.add(url)
        repositories.append({'url': url, 'host': host, 'directory': folder, 'branch': branch})
    if not repositories:
        raise ValueError('Repository list is empty')
    return repositories


def command(arguments, timeout=30, capture=True):
    options = {'start_new_session': True, 'text': True}
    if capture:
        options.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    process = subprocess.Popen(arguments, **options)
    try:
        if capture:
            output, errors = process.communicate(timeout=timeout)
        else:
            process.wait(timeout=timeout)
            output, errors = '', ''
    except BaseException:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=5)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        raise
    if process.returncode:
        detail = (errors or output).strip()[-2000:]
        raise RuntimeError('Git/validation command failed (exit {}){}'.format(process.returncode, ': '+detail if detail else ''))
    return output.strip()


def git_at(path, *arguments, **options):
    return command(['git', '-c', 'safe.directory='+str(path), '-c', 'core.hooksPath=/dev/null', '-C', str(path), *arguments], **options)


def default_branch(url, timeout):
    output = command(['git', 'ls-remote', '--symref', url, 'HEAD'], timeout=timeout)
    for line in output.splitlines():
        match = re.fullmatch(r'ref: refs/heads/(.+)\s+HEAD', line)
        if match:
            return match.group(1)
    raise ValueError('Cannot discover remote default branch; specify it in repositories.txt')


def validate_host(host):
    command(['ssh-keygen', '-F', host, '-f', '/root/.ssh/known_hosts'])
    addresses = command(['getent', 'ahostsv4', host], timeout=15)
    ips = sorted({line.split()[0] for line in addresses.splitlines() if line.split()})
    if not ips:
        raise ValueError('No IPv4 address for '+host)
    for address in ips:
        route = command(['ip', '-4', 'route', 'get', address])
        if not re.search(r'\bdev\s+tun0\b', route):
            raise ValueError('Repository host is not routed through the VPN: '+host)
    if not Path('/run/vpn/routes-ready').exists():
        raise ValueError('VPN routes are no longer ready')


def update_repository(repository, root, timeout):
    root = Path(root).resolve()
    target = root / repository['directory']
    if target.is_symlink():
        raise ValueError('Destination must not be a symlink')
    if target.exists() and (not target.is_dir() or target.resolve().parent != root):
        raise ValueError('Invalid destination directory')
    branch = repository['branch']
    before = None
    # Check local edits before making network calls or changing Git metadata.
    if target.exists():
        if not (target / '.git').is_dir():
            raise ValueError('Existing destination is not a regular Git checkout; refusing to overwrite it')
        if git_at(target, 'status', '--porcelain', '--untracked-files=normal'):
            raise ValueError('Local changes exist; leaving this repository unchanged')
        origin = git_at(target, 'remote', 'get-url', 'origin')
        if canonical_url(origin)[0] != repository['url']:
            raise ValueError('Existing origin does not match the listed repository')
    if not branch:
        branch = default_branch(repository['url'], timeout)
    command(['git', 'check-ref-format', 'refs/heads/'+branch])
    if target.exists():
        if git_at(target, 'branch', '--show-current') != branch:
            raise ValueError('Current branch differs from requested branch '+branch)
        before = git_at(target, 'rev-parse', 'HEAD')
        # Use the SSH URL explicitly without changing an existing HTTPS origin.
        # The explicit refspec also refreshes origin's tracking ref.
        git_at(target, 'pull', '--ff-only', '--no-rebase', '--no-autostash', '--progress',
               repository['url'], 'refs/heads/'+branch+':refs/remotes/origin/'+branch,
               timeout=timeout, capture=False)
        after = git_at(target, 'rev-parse', 'HEAD')
        remote = git_at(target, 'rev-parse', 'refs/remotes/origin/'+branch)
        if after != remote:
            raise ValueError('Local commits are ahead of remote; retained without reset')
        status = 'unchanged' if before == after else 'updated'
    else:
        temporary = Path(tempfile.mkdtemp(prefix='.clone-'+target.name+'-', dir=str(root)))
        try:
            command(['git', '-c', 'core.hooksPath=/dev/null', 'clone', '--progress', '--depth=1',
                     '--single-branch', '--branch', branch, '--', repository['url'], str(temporary)],
                    timeout=timeout, capture=False)
            if target.exists() or target.is_symlink():
                raise ValueError('Destination appeared during clone; refusing to replace it')
            temporary.rename(target)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)
        after = git_at(target, 'rev-parse', 'HEAD')
        status = 'cloned'
    return {'status': status, 'branch': branch, 'before': before, 'after': after, 'path': str(target)}


def run_batch(repositories, root, timeout, updater=update_repository, validator=validate_host):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    locks = root / '.vpn-sync-locks'
    if locks.is_symlink():
        raise ValueError('Lock directory must not be a symlink')
    locks.mkdir(exist_ok=True)
    results = []
    for repository in repositories:
        item = dict(repository)
        log('Processing: '+repository['directory'])
        try:
            with (locks / (repository['directory']+'.lock')).open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                validator(repository['host'])
                item.update(updater(repository, root, timeout))
        except Exception as error:
            item.update(status='failed', error=str(error))
            log('FAILED: {}: {}'.format(repository['directory'], error))
        else:
            log('{}: {} {}'.format(item['status'].upper(), item['directory'], item['after']))
        results.append(item)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--list', required=True)
    parser.add_argument('--root', default='/repos')
    parser.add_argument('--results', default='/out/repos')
    parser.add_argument('--profile', default='unknown')
    parser.add_argument('--timeout', type=int, default=1800)
    parser.add_argument('--validate-only', action='store_true')
    arguments = parser.parse_args()
    repositories = parse_list(Path(arguments.list).read_text(encoding='utf-8-sig'))
    if arguments.validate_only:
        for repository in repositories:
            if repository['branch']:
                command(['git', 'check-ref-format', 'refs/heads/'+repository['branch']])
        log('Valid repository list: {} repositories'.format(len(repositories)))
        return 0
    if arguments.timeout <= 0:
        raise ValueError('Timeout must be positive')
    def interrupted(signum, frame):
        raise SystemExit(128+signum)
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    results = run_batch(repositories, arguments.root, arguments.timeout)
    output = Path(arguments.results)
    output.mkdir(parents=True, exist_ok=True)
    report = {'vpn_profile': arguments.profile, 'repositories': results,
              'success': all(item['status'] != 'failed' for item in results)}
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]+'.json'
    (output/name).write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    temporary = output / ('.latest-'+uuid.uuid4().hex)
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    temporary.replace(output/'latest.json')
    log('Summary: {} succeeded, {} failed; {}'.format(
        sum(item['status'] != 'failed' for item in results),
        sum(item['status'] == 'failed' for item in results), output/'latest.json'))
    return 0 if report['success'] else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as error:
        print('ERROR: '+str(error), file=sys.stderr)
        raise SystemExit(1)
