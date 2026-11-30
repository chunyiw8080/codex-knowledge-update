from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from sync_repos import canonical_url, parse_list, run_batch, update_repository


class ListTests(unittest.TestCase):
    def test_comments_https_and_branch_defaults(self):
        result = parse_list('# comment\n\nhttps://git.example/group/base\n'
                            'git@git.example:group/builders.git release builders-local # comment\n')
        self.assertEqual(result[0]['url'], 'git@git.example:group/base.git')
        self.assertIsNone(result[0]['branch'])
        self.assertEqual(result[1]['branch'], 'release')
        self.assertEqual(result[1]['directory'], 'builders-local')

    def test_duplicates_paths_and_embedded_credentials_are_rejected(self):
        for value in ('https://git.example/g/a\nhttps://git.example/g/a.git',
                      'https://git.example/g/a main ../escape',
                      'https://user:password@git.example/g/a',
                      'https://git.example/g/a\nhttps://git.example/h/a'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_list(value)

    def test_failure_does_not_prevent_next_repository(self):
        repositories = parse_list('https://git.example/g/first\nhttps://git.example/g/second')
        def updater(repository, root, timeout):
            if repository['directory'] == 'first':
                raise ValueError('local changes')
            return {'status': 'unchanged', 'after': 'abc'}
        with tempfile.TemporaryDirectory() as root:
            result = run_batch(repositories, root, 10, updater, lambda host: None)
        self.assertEqual([item['status'] for item in result], ['failed', 'unchanged'])


class CheckoutTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.remote = self.root/'remote.git'
        self.work = self.root/'source'
        self.checkouts = self.root/'checkouts'
        self.checkouts.mkdir()
        self.git('init', '--bare', '--initial-branch=main', str(self.remote))
        self.git('init', '--initial-branch=main', str(self.work))
        self.git('-C', str(self.work), 'remote', 'add', 'origin', str(self.remote))
        self.push('first')
        fake = self.root/'fake-ssh.py'
        fake.write_text('#!'+sys.executable+'\nimport os,subprocess\n'
                        'raise SystemExit(subprocess.call(["git-upload-pack",os.environ["TEST_REMOTE"]]))\n')
        fake.chmod(0o700)
        self.environment = patch.dict(os.environ, {'GIT_SSH_COMMAND': str(fake),
                                                   'GIT_SSH_VARIANT': 'ssh',
                                                   'TEST_REMOTE': str(self.remote),
                                                   'GIT_TERMINAL_PROMPT': '0'})
        self.environment.start()
        self.repository = parse_list('https://unit.invalid/group/source')[0]

    def tearDown(self):
        self.environment.stop()
        self.temporary.cleanup()

    def git(self, *arguments):
        return subprocess.check_output(['git', '-c', 'user.name=Offline Test',
                                        '-c', 'user.email=test@example.invalid',
                                        '-c', 'commit.gpgsign=false', *arguments], stderr=subprocess.STDOUT, text=True)

    def push(self, content):
        (self.work/'document.md').write_text(content)
        self.git('-C', str(self.work), 'add', 'document.md')
        self.git('-C', str(self.work), 'commit', '-m', content)
        self.git('-C', str(self.work), 'push', 'origin', 'main')

    def test_clone_then_fast_forward_with_existing_https_origin(self):
        initial = update_repository(self.repository, self.checkouts, 30)
        self.assertEqual(initial['status'], 'cloned')
        target = self.checkouts/'source'
        self.git('-C', str(target), 'remote', 'set-url', 'origin', 'https://unit.invalid/group/source')
        self.push('second')
        result = update_repository(self.repository, self.checkouts, 30)
        self.assertEqual(result['status'], 'updated')
        self.assertEqual((target/'document.md').read_text(), 'second')
        self.assertEqual(self.git('-C', str(target), 'remote', 'get-url', 'origin').strip(), 'https://unit.invalid/group/source')
        self.assertEqual(update_repository(self.repository, self.checkouts, 30)['status'], 'unchanged')

    def test_dirty_checkout_is_preserved(self):
        update_repository(self.repository, self.checkouts, 30)
        target = self.checkouts/'source'
        (target/'document.md').write_text('local edits')
        with self.assertRaisesRegex(ValueError, 'Local changes'):
            update_repository(self.repository, self.checkouts, 30)
        self.assertEqual((target/'document.md').read_text(), 'local edits')

    def test_symlink_destination_is_rejected(self):
        (self.checkouts/'source').symlink_to(self.work, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            update_repository(self.repository, self.checkouts, 30)

    def test_divergent_local_commits_are_not_merged_or_reset(self):
        update_repository(self.repository, self.checkouts, 30)
        target = self.checkouts/'source'
        (target/'local.md').write_text('local commit')
        self.git('-C', str(target), 'add', 'local.md')
        self.git('-C', str(target), 'commit', '-m', 'local commit')
        before = self.git('-C', str(target), 'rev-parse', 'HEAD').strip()
        self.push('remote second')
        with self.assertRaises(RuntimeError):
            update_repository(self.repository, self.checkouts, 30)
        self.assertEqual(self.git('-C', str(target), 'rev-parse', 'HEAD').strip(), before)
        self.assertEqual((target/'local.md').read_text(), 'local commit')


if __name__ == '__main__':
    unittest.main()
