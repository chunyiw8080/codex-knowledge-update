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
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            docker = root/'docker'
            docker.write_text('#!/usr/bin/env python3\n'
                              'import json,os,sys\n'
                              'with open(os.environ["CALLS"],"a") as f: f.write(json.dumps(sys.argv[1:])+"\\n")\n'
                              'if "inspect" in sys.argv: print(json.dumps({"digest":os.environ["DIGEST"]}))\n')
            docker.chmod(0o700)
            environment = dict(os.environ, PATH=str(root)+os.pathsep+os.environ['PATH'],
                               CALLS=str(root/'calls'), DIGEST=digest,
                               GITHUB_OUTPUT=str(root/'output'), GITHUB_STEP_SUMMARY=str(root/'summary'))
            subprocess.run(['bash', str(ROOT/'scripts/publish-image-tags.sh'),
                            'ghcr.io/example/image', digest], env=environment, check=True, capture_output=True)
            calls = [json.loads(line) for line in (root/'calls').read_text().splitlines()]
            self.assertIn('--prefer-index=false', calls[0])
            self.assertIn('ghcr.io/example/image:abcdef01', calls[0])
            self.assertIn('ghcr.io/example/image:latest', calls[0])
            self.assertIn('ghcr.io/example/image@'+digest, calls[0])
            self.assertIn('tag=abcdef01', (root/'output').read_text())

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
                               CALLS=str(root/'calls'), IMAGE_REPOSITORY='ghcr.io/example/image')
            subprocess.run(['bash', str(ROOT/'pull-image.sh'), digest], env=environment,
                           check=True, capture_output=True)
            args = json.loads((root/'calls').read_text())
            self.assertEqual(args, ['image', 'pull', '--platform', 'linux/arm64',
                                    'ghcr.io/example/image@'+digest])

    def test_publish_rejects_git_sha1_or_incomplete_digest(self):
        result = subprocess.run(['bash', str(ROOT/'scripts/publish-image-tags.sh'),
                                 'ghcr.io/example/image', '1' * 40], capture_output=True)
        self.assertEqual(result.returncode, 2)


if __name__ == '__main__':
    unittest.main()
