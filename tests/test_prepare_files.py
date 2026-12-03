"""Exercise the user handoff and launcher mounts entirely offline."""
import os
from pathlib import Path
import shlex
import socket
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent


class FilePreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='file-preparation-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.workspace = self.root/'private workspace'
        self.key = self.root/'test-key'
        self.marker = self.root/'container-was-called'
        bin_dir = self.root/'bin'
        bin_dir.mkdir()
        fake = bin_dir/'docker'
        fake.write_text('#!/bin/sh\n: > "$CONTAINER_TEST_MARKER"\nexit 99\n')
        fake.chmod(0o700)
        self.env = dict(os.environ)
        for key in ('VPN_CONFIG_DIR', 'KNOWN_HOSTS_PATH', 'SSH_KEY_PATH', 'IMAGE_TAG'):
            self.env.pop(key, None)
        self.env['VPN_PREFLIGHT_TIMEOUT']='0.5'
        self.env.update(PATH=str(bin_dir)+os.pathsep+os.environ['PATH'],
                        SSH_KEY_PATH=str(self.key), CONTAINER_TEST_MARKER=str(self.marker))

    def run_script(self, script, *args):
        return subprocess.run(['bash', str(ROOT/script), *map(str, args)],
                              env=self.env, capture_output=True, text=True)

    def prepare(self):
        return self.run_script('prepare-files.sh', '--work-dir', self.workspace)

    def inputs(self):
        self.assertEqual(self.prepare().returncode, 0)
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(self.key)], check=True)
        pub = Path(str(self.key)+'.pub').read_text().split()
        data = {
            'repo.txt': 'https://git.internal.test/team/docs\n',
            'openvpn-cn.conf': 'client\ndev tun\n<connection>\nremote vpn.internal.test 1194\n</connection>\n',
            'vpn.auth': 'fixture-user\nfixture-password\n',
            'known_hosts': 'git.internal.test '+pub[0]+' '+pub[1]+'\n',
        }
        for name, text in data.items():
            path = self.workspace/name
            path.write_text(text)
            path.chmod(0o600)

    def test_prepare_creates_only_directories_and_preserves_existing_data(self):
        self.assertEqual(self.prepare().returncode, 0)
        self.assertEqual({p.name for p in self.workspace.iterdir()}, {'repos'})
        self.assertEqual(stat.S_IMODE((self.workspace/'repos').stat().st_mode), 0o700)
        secret = self.workspace/'vpn.auth'
        secret.write_text('existing data')
        self.workspace.chmod(0o750)
        self.assertEqual(self.prepare().returncode, 0)
        self.assertEqual(secret.read_text(), 'existing data')
        self.assertEqual(stat.S_IMODE(self.workspace.stat().st_mode), 0o750)
        self.assertFalse(self.marker.exists())

    def test_missing_files_are_reported_together_without_starting_container(self):
        self.prepare()
        result = self.run_script('run-repos.sh', '--work-dir', self.workspace, '--profile', 'cn')
        self.assertNotEqual(result.returncode, 0)
        for path in ('openvpn-cn.conf', 'vpn.auth', 'known_hosts', 'repo.txt', str(self.key)):
            self.assertIn(path, result.stderr)
        self.assertFalse(self.marker.exists())
        self.assertFalse((self.workspace/'cache').exists())

    def test_placeholder_inputs_are_rejected_before_launch(self):
        self.inputs()
        (self.workspace/'repo.txt').write_text('https://git.example.com/team/docs\n')
        (self.workspace/'vpn.auth').write_text('YOUR_VPN_USERNAME\nYOUR_VPN_PASSWORD\n')
        result = self.run_script('run-repos.sh', '--work-dir', self.workspace, '--profile', 'cn')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('example', result.stderr)
        self.assertNotIn('YOUR_VPN_PASSWORD', result.stderr+result.stdout)
        self.assertFalse(self.marker.exists())

    def test_dry_run_mounts_selected_workspace_for_both_modes(self):
        self.inputs()
        for script, extra in [('run-repos.sh', []), ('run-sync.sh', ['--repo-url', 'https://git.internal.test/team/docs'])]:
            with self.subTest(script=script):
                result = self.run_script(script, '--work-dir', self.workspace, '--profile', 'cn', '--dry-run', *extra)
                self.assertEqual(result.returncode, 0, result.stderr)
                command = shlex.split(result.stdout.splitlines()[-1])
                self.assertEqual(command[0:2], ['docker', 'run'])
                self.assertIn('NET_ADMIN', command)
                self.assertIn('/dev/net/tun:/dev/net/tun', command)
                for mount in [str(self.workspace/'cache')+':/cache', str(self.workspace/'output')+':/out',
                              str(self.workspace/'vpn.auth')+':/run/secrets/vpn.auth:ro']:
                    self.assertIn(mount, command)
                if script == 'run-repos.sh':
                    self.assertIn(str(self.workspace/'repos')+':/repos', command)
                    self.assertIn(str(self.workspace/'repo.txt')+':/run/config/repositories.txt:ro', command)
                self.assertNotIn('fixture-password', result.stdout+result.stderr)
                self.assertFalse(self.marker.exists())
                self.assertFalse((self.workspace/'cache').exists())
                self.assertFalse((self.workspace/'output').exists())

    def test_legacy_list_and_explicit_overrides_remain_usable(self):
        self.inputs()
        legacy = self.workspace/'repositories.txt'
        (self.workspace/'repo.txt').rename(legacy)
        self.env['VPN_CONFIG_DIR'] = str(self.workspace)
        result = self.run_script('run-repos.sh', '--profile', 'cn', '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(str(legacy)+':/run/config/repositories.txt:ro', shlex.split(result.stdout.splitlines()[-1]))
        target = self.root/'custom checkouts'
        for flags in [ ['--repos-dir', target, '--work-dir', self.workspace],
                       ['--work-dir', self.workspace, '--repos-dir', target] ]:
            result = self.run_script('run-repos.sh', *flags, '--repos-file', legacy, '--profile', 'cn', '--dry-run')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(str(target)+':/repos', shlex.split(result.stdout.splitlines()[-1]))
        self.assertFalse(target.exists())

    def test_unreachable_vpn_is_rejected_before_either_launcher_runs(self):
        self.inputs()
        with socket.socket() as reserved:
            reserved.bind(('127.0.0.1',0))
            port=reserved.getsockname()[1]
            (self.workspace/'openvpn-cn.conf').write_text('proto tcp-client\nremote 127.0.0.1 '+str(port)+'\n')
            for script,extra in [('run-repos.sh',[]),('run-sync.sh',['--repo-url','https://git.internal.test/team/docs'])]:
                result=self.run_script(script,'--work-dir',self.workspace,'--profile','cn',*extra)
                self.assertEqual(result.returncode,1,result.stdout+result.stderr)
                self.assertIn('no configured TCP endpoint is reachable',result.stderr)
                self.assertIn('[SYNC_ABORTED]',result.stderr)
                self.assertIn('Container not created',result.stderr)
                self.assertFalse(self.marker.exists())
                self.assertFalse((self.workspace/'cache').exists())

    def test_reachable_vpn_passes_preflight_before_runtime_invocation(self):
        self.inputs()
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0))
            listener.listen(1)
            port=listener.getsockname()[1]
            (self.workspace/'openvpn-cn.conf').write_text('proto tcp-client\nremote 127.0.0.1 '+str(port)+'\n')
            result=self.run_script('run-repos.sh','--work-dir',self.workspace,'--profile','cn')
            self.assertEqual(result.returncode,99,result.stdout+result.stderr)
            self.assertTrue(self.marker.exists())
            self.assertIn('VPN TCP endpoint is reachable',result.stdout)

    def test_external_certificate_and_missing_host_key_are_reported(self):
        self.inputs()
        (self.workspace/'openvpn-cn.conf').write_text('remote vpn.internal.test\nca elsewhere.crt\n')
        (self.workspace/'known_hosts').write_text('unrelated-host placeholder\n')
        result = self.run_script('prepare-files.sh', '--work-dir', self.workspace, '--check', '--profile', 'cn')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('external certificate/key', result.stderr)
        self.assertIn('no trusted record', result.stderr)
        self.assertFalse(self.marker.exists())


if __name__ == '__main__':
    unittest.main()
