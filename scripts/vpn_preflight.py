"""Probe configured direct TCP VPN endpoints; never send VPN credentials."""
import json
import math
import shlex
import socket
import subprocess
import sys


class UnsupportedProfile(ValueError):
    """A plain TCP connect would not represent this connection setup."""


def parse_endpoints(text):
    """Handle direct remotes, port/proto defaults and connection-block overrides."""
    defaults = {'proto': 'udp', 'port': '1194', 'remotes': [], 'indirect': False}
    current = defaults
    profiles = []
    inline = None
    for raw in text.splitlines():
        line = raw.strip()
        if inline:
            if line == '</'+inline+'>':
                inline = None
            continue
        if line == '<connection>':
            if current is not defaults:
                raise ValueError('Nested connection blocks are unsupported')
            current = dict(defaults, remotes=[])
            continue
        if line == '</connection>':
            if current is defaults:
                raise ValueError('Unexpected connection closing tag')
            profiles.append(current)
            current = defaults
            continue
        if line.startswith('<') and line.endswith('>') and not line.startswith('</'):
            inline = line[1:-1]
            continue
        if not line or line.startswith(('#', ';')):
            continue
        fields = shlex.split(line, comments=True)
        if not fields:
            continue
        option = fields[0].removeprefix('--')
        if option in ('http-proxy', 'socks-proxy', 'remote-random-hostname', 'config', 'proto-force'):
            # Do not diagnose a direct remote as blocked when a proxy or include is used.
            current['indirect'] = True
        elif option in ('proto', 'port', 'rport'):
            if len(fields) != 2:
                raise ValueError('Invalid VPN transport option')
            current['proto' if option == 'proto' else 'port'] = fields[1]
        elif option == 'remote':
            if not 2 <= len(fields) <= 4:
                raise ValueError('Invalid VPN remote option')
            current['remotes'].append(fields[1:])
    if inline or current is not defaults:
        raise ValueError('Unclosed inline or connection block')
    if defaults['remotes']:
        profiles.append(defaults)
    if not profiles:
        raise ValueError('VPN profile has no remote endpoints')
    endpoints = []
    for profile in profiles:
        if profile['indirect']:
            raise UnsupportedProfile('Proxy, included configuration or dynamic transport needs runtime verification')
        for remote in profile['remotes']:
            host = remote[0]
            if host == 'example.com' or host.endswith(('.example.com', '.invalid')):
                raise ValueError('VPN profile still uses an example endpoint')
            port = int(remote[1] if len(remote) > 1 else profile['port'])
            if not 1 <= port <= 65535:
                raise ValueError('VPN port must be between 1 and 65535')
            proto = remote[2] if len(remote) > 2 else profile['proto']
            if proto not in ('tcp', 'tcp4', 'tcp6', 'tcp-client', 'tcp4-client', 'tcp6-client', 'udp', 'udp4', 'udp6'):
                raise UnsupportedProfile('Unsupported VPN transport; use runtime verification')
            family = socket.AF_INET6 if '6' in proto else socket.AF_INET if '4' in proto else socket.AF_UNSPEC
            endpoint = (host, port, 'tcp' if proto.startswith('tcp') else 'udp', family)
            if endpoint not in endpoints:
                endpoints.append(endpoint)
    if not endpoints:
        raise ValueError('VPN profile has no remote endpoints')
    return endpoints


# Run DNS and connect in a child so the parent can bound DNS lookup as well.
_PROBE = '''
import errno,json,socket,sys,time
host,port,family,timeout=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),float(sys.argv[4])
end=time.monotonic()+timeout
print(json.dumps({'stage':'dns'}),flush=True)
try:
    addresses=socket.getaddrinfo(host,port,family,socket.SOCK_STREAM)
except socket.gaierror:
    print(json.dumps({'status':'dns_failed'})); sys.exit(0)
if time.monotonic()>=end:
    print(json.dumps({'status':'dns_timeout'})); sys.exit(0)
print(json.dumps({'stage':'tcp'}),flush=True)
errors=[]
for af,kind,proto,_,address in addresses:
    remaining=end-time.monotonic()
    if remaining<=0:
        errors.append('timeout'); break
    try:
        with socket.socket(af,kind,proto) as conn:
            conn.settimeout(remaining)
            conn.connect(address)
        print(json.dumps({'status':'reachable'})); sys.exit(0)
    except OSError as error:
        errors.append('timeout' if isinstance(error,(TimeoutError,socket.timeout)) else 'refused' if error.errno==errno.ECONNREFUSED else 'no_route' if error.errno in (errno.ENETUNREACH,errno.EHOSTUNREACH) else 'permission_denied' if error.errno in (errno.EPERM,errno.EACCES) else 'network_error')
print(json.dumps({'status':errors[-1] if errors else 'dns_failed'}))
'''


def probe_tcp(host, port, family, timeout):
    try:
        result = subprocess.run([sys.executable, '-c', _PROBE, host, str(port), str(int(family)), str(timeout)],
                                capture_output=True, text=True, timeout=timeout+0.5)
    except subprocess.TimeoutExpired as error:
        output = error.output or b''
        if isinstance(output, bytes):
            output = output.decode('utf-8', errors='replace')
        try:
            stage = json.loads(output.splitlines()[-1]).get('stage')
        except (ValueError, IndexError, AttributeError):
            return 'probe_error'
        return 'dns_timeout' if stage == 'dns' else 'timeout' if stage == 'tcp' else 'probe_error'
    except OSError:
        return 'probe_error'
    if result.returncode:
        return 'probe_error'
    try:
        return json.loads(result.stdout.splitlines()[-1])['status']
    except (ValueError, KeyError, IndexError):
        return 'probe_error'


def check_network(text, timeout=30, probe=probe_tcp):
    if not math.isfinite(timeout) or not 0 < timeout <= 60:
        raise ValueError('VPN preflight timeout must be greater than 0 and at most 60 seconds')
    try:
        endpoints = parse_endpoints(text)
    except UnsupportedProfile as error:
        print('VPN network preflight INCONCLUSIVE: '+str(error))
        return True
    unknown = False
    for host, port, transport, family in endpoints:
        if transport == 'udp':
            unknown = True
            print('VPN network preflight INCONCLUSIVE: UDP {}:{} needs an OpenVPN handshake; UDP nc -z is not proof.'.format(host, port))
            continue
        print('Checking VPN TCP endpoint {}:{} (up to {:g}s including DNS)...'.format(host, port, timeout), flush=True)
        status = probe(host, port, family, timeout)
        if status == 'reachable':
            print('VPN TCP endpoint is reachable; VPN TLS/authentication and Git access are not yet verified.')
            return True
        details = {
            'dns_timeout': ('VPN_DNS_TIMEOUT', 'DNS resolution exceeded the preflight deadline; verify DNS response time before diagnosing a blocked port'),
            'dns_failed': ('VPN_DNS_FAILED', 'DNS lookup failed; verify the VPN hostname and DNS service'),
            'timeout': ('VPN_TCP_TIMEOUT', 'TCP connect timed out after DNS resolved; check Wi-Fi outbound-port policy, routing and server availability'),
            'refused': ('VPN_TCP_REFUSED', 'connection refused; check the server listener or active firewall rejection'),
            'no_route': ('VPN_NO_ROUTE', 'host/network unreachable; check the local route and gateway'),
            'permission_denied': ('VPN_PERMISSION_DENIED', 'local policy denied the socket connection; check firewall or execution permissions'),
            'probe_error': ('VPN_PROBE_ERROR', 'the TCP probe itself failed; verify the Python/execution environment'),
            'network_error': ('VPN_NETWORK_ERROR', 'network connection failed; check the local network and server status'),
        }
        code, reason = details.get(status, details['network_error'])
        print('[{}] VPN TCP endpoint {}:{}: {}'.format(code, host, port, reason), file=sys.stderr)
    if unknown:
        print('VPN network preflight remains INCONCLUSIVE; no TCP endpoint passed, but UDP fallback still needs runtime verification.')
        return True
    print('[VPN_PORT_UNREACHABLE] VPN server port connection failed: no configured TCP endpoint is reachable. Stop synchronization.', file=sys.stderr)
    return False
