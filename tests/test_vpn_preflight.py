"""VPN preflight uses local TCP listeners and mocks; never connects to real VPNs."""
from pathlib import Path
import socket
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'scripts'))
from vpn_preflight import check_network, parse_endpoints, probe_tcp


class VpnPreflightTests(unittest.TestCase):
    def test_ports_protocol_overrides_and_inline_secrets(self):
        profile = '''client
proto tcp-client
rport 443
remote primary.internal
remote secondary.internal 1194 udp4
<key>
remote SECRET-CONTENT 1
</key>
'''
        self.assertEqual(parse_endpoints(profile), [('primary.internal',443,'tcp',socket.AF_UNSPEC),
                                                   ('secondary.internal',1194,'udp',socket.AF_INET)])
        self.assertEqual(parse_endpoints('remote vpn.internal\n')[0][1:3], (1194,'udp'))

    def test_connection_blocks_inherit_defaults_at_their_position(self):
        profile='''proto tcp4-client
port 443
<connection>
remote first.internal
</connection>
proto udp6
rport 1194
<connection>
remote second.internal
</connection>
<connection>
remote third.internal 8443 tcp6
</connection>
'''
        self.assertEqual(parse_endpoints(profile), [('first.internal',443,'tcp',socket.AF_INET),
                         ('second.internal',1194,'udp',socket.AF_INET6), ('third.internal',8443,'tcp',socket.AF_INET6)])

    def test_multiple_tcp_remotes_allow_a_reachable_fallback(self):
        probe=Mock(side_effect=['timeout','reachable'])
        self.assertTrue(check_network('proto tcp-client\nremote first.internal 1111\nremote second.internal 2222\n', probe=probe))
        self.assertEqual(probe.call_count,2)
        self.assertFalse(check_network('proto tcp-client\nremote only.internal 1111\n',probe=Mock(return_value='refused')))

    def test_failure_feedback_identifies_target_code_and_reason(self):
        cases={'dns_timeout':('VPN_DNS_TIMEOUT','DNS resolution exceeded'),
               'dns_failed':('VPN_DNS_FAILED','DNS lookup failed'),
               'timeout':('VPN_TCP_TIMEOUT','timed out'),
               'refused':('VPN_TCP_REFUSED','connection refused'),
               'no_route':('VPN_NO_ROUTE','host/network unreachable'),
               'permission_denied':('VPN_PERMISSION_DENIED','local policy'),
               'probe_error':('VPN_PROBE_ERROR','probe itself failed')}
        for status,(code,reason) in cases.items():
            with self.subTest(status=status), patch('builtins.print') as output:
                self.assertFalse(check_network('proto tcp-client\nremote vpn.internal 50828\n',probe=Mock(return_value=status)))
                text=' '.join(str(call) for call in output.call_args_list)
                for expected in (code,reason,'vpn.internal:50828','VPN_PORT_UNREACHABLE'):
                    self.assertIn(expected,text)

    def test_udp_and_proxy_profiles_remain_explicitly_inconclusive(self):
        probe=Mock(side_effect=AssertionError('Must not probe UDP or a direct host behind a proxy'))
        with patch('builtins.print') as output:
            self.assertTrue(check_network('remote vpn.internal 1194 udp\n',probe=probe))
            self.assertTrue(check_network('proto tcp-client\nremote vpn.internal 443\nhttp-proxy proxy.internal 3128\n',probe=probe))
            self.assertTrue(any('INCONCLUSIVE' in str(call) for call in output.call_args_list))
        probe.assert_not_called()

    def test_real_tcp_connect_and_refusal_on_loopback(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0))
            listener.listen(1)
            port=listener.getsockname()[1]
            self.assertEqual(probe_tcp('127.0.0.1',port,socket.AF_INET,1),'reachable')
        with socket.socket() as reserved:
            reserved.bind(('127.0.0.1',0))
            self.assertIn(probe_tcp('127.0.0.1',reserved.getsockname()[1],socket.AF_INET,1),('refused','timeout'))

    def test_dns_and_connect_deadline_is_bounded_by_parent(self):
        for stage, expected in [('dns','dns_timeout'),('tcp','timeout')]:
            output=('{"stage":"'+stage+'"}\n').encode()
            with patch('vpn_preflight.subprocess.run',side_effect=subprocess.TimeoutExpired('probe',1,output=output)):
                self.assertEqual(probe_tcp('vpn.internal',1194,socket.AF_UNSPEC,1),expected)
        with patch('vpn_preflight.subprocess.run',side_effect=PermissionError('execution denied')):
            self.assertEqual(probe_tcp('vpn.internal',1194,socket.AF_UNSPEC,1),'probe_error')
        with patch('vpn_preflight.subprocess.run',return_value=subprocess.CompletedProcess([],0,'{"status":"dns_failed"}')):
            self.assertEqual(probe_tcp('vpn.internal',1194,socket.AF_UNSPEC,1),'dns_failed')

    def test_bad_profile_and_timeout_do_not_start_probes(self):
        for value in [0,-1,61,float('nan')]:
            with self.assertRaises(ValueError): check_network('remote vpn.internal\n',timeout=value)
        for profile in ['remote vpn.internal 65536\n','<connection>\nremote vpn.internal\n','proto tcp-client\n']:
            with self.assertRaises(ValueError): parse_endpoints(profile)


if __name__=='__main__': unittest.main()
