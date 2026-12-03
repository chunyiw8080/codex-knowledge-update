from pathlib import Path
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent


class ImageScriptTests(unittest.TestCase):
    def test_tags_use_image_digest_and_preserve_manifest(self):
        digest = 'sha256:' + 'abcdef01' + '2' * 56
        for arch in ('amd64', 'arm64'):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                docker = root/'docker'
                docker.write_text('#!/usr/bin/env python3\n'
                                  'import json,os,sys\n'
                                  'with open(os.environ["CALLS"],"a") as f: f.write(json.dumps(sys.argv[1:])+"\\n")\n'
                                  'if sys.argv[1:3] == ["image", "inspect"]: print("linux/"+os.environ["ARCH"])\n'
                                  'elif "inspect" in sys.argv: print(json.dumps({"digest":os.environ["DIGEST"]}))\n')
                docker.chmod(0o700)
                environment = dict(os.environ, PATH=str(root)+os.pathsep+os.environ['PATH'],
                                   CALLS=str(root/'calls'), DIGEST=digest, ARCH=arch,
                                   GITHUB_OUTPUT=str(root/'output'), GITHUB_STEP_SUMMARY=str(root/'summary'))
                subprocess.run(['bash', str(ROOT/'scripts/publish-image-tags.sh'),
                                'ghcr.io/example/image', digest, arch], env=environment, check=True, capture_output=True)
                calls = [json.loads(line) for line in (root/'calls').read_text().splitlines()]
                self.assertIn('--prefer-index=false', calls[1])
                self.assertIn('ghcr.io/example/image:abcdef01-'+arch, calls[1])
                self.assertNotIn('ghcr.io/example/image:latest', calls[1])
                self.assertIn('ghcr.io/example/image@'+digest, calls[1])
                self.assertIn('tag=abcdef01-'+arch, (root/'output').read_text())
                environment['ARCH'] = 'amd64' if arch == 'arm64' else 'arm64'
                (root/'calls').write_text('')
                rejected = subprocess.run(['bash', str(ROOT/'scripts/publish-image-tags.sh'),
                                           'ghcr.io/example/image', digest, arch], env=environment, capture_output=True)
                self.assertEqual(rejected.returncode, 1)
                self.assertNotIn('imagetools', (root/'calls').read_text())

    def test_pull_uses_full_digest_reference_without_running_container(self):
        digest = 'sha256:' + '3' * 64
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            container = root/'container'
            container.write_text('#!/usr/bin/env python3\n'
                                 'import json,os,sys\n'
                                 'with open(os.environ["CALLS"],"w") as f: json.dump(sys.argv[1:],f)\n')
            container.chmod(0o700)
            environment = dict(os.environ, PATH=str(root)+os.pathsep+os.environ['PATH'],
                               CALLS=str(root/'calls'), IMAGE_REPOSITORY='ghcr.io/example/image', IMAGE_ARCH='arm64')
            subprocess.run(['bash', str(ROOT/'pull-image.sh'), digest], env=environment,
                           check=True, capture_output=True)
            args = json.loads((root/'calls').read_text())
            self.assertEqual(args, ['image', 'pull', '--platform', 'linux/arm64',
                                    'ghcr.io/example/image@'+digest])

    def test_pull_accepts_matching_architecture_and_rejects_other_tags(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = root/'container'
            runtime.write_text('#!/bin/sh\nexit 0\n')
            runtime.chmod(0o700)
            environment = dict(os.environ, PATH=str(root)+os.pathsep+os.environ['PATH'], IMAGE_ARCH='arm64')
            for version, expected in [('abcdef01-arm64', 0), ('abcdef01-amd64', 2), ('abcdef01', 2), ('latest', 2)]:
                result = subprocess.run(['bash', str(ROOT/'pull-image.sh'), version], env=environment, capture_output=True)
                self.assertEqual(result.returncode, expected, version)

    def test_publish_rejects_git_sha1_or_incomplete_digest(self):
        result = subprocess.run(['bash', str(ROOT/'scripts/publish-image-tags.sh'),
                                 'ghcr.io/example/image', '1' * 40, 'arm64'], capture_output=True)
        self.assertEqual(result.returncode, 2)


if __name__ == '__main__':
    unittest.main()
