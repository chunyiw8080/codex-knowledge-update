"""Exercise owned-container cleanup through fake runtimes, without running containers."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent.parent
FAKE='''#!/usr/bin/env python3
import json,os,pathlib,sys
args=sys.argv[1:]
with open(os.environ['FAKE_CALLS'],'a') as stream: stream.write(json.dumps(args)+'\\n')
if args[0]=='run':
    if os.environ.get('FAKE_CREATED','1')=='1':
        pathlib.Path(args[args.index('--cidfile')+1]).write_text(os.environ['FAKE_ID']+'\\n')
    if os.environ['FAKE_EXIT']!='0': print('MOCK_ORIGINAL_FAILURE: VPN initialization failed',file=sys.stderr)
    sys.exit(int(os.environ['FAKE_EXIT']))
if args[0]=='inspect':
    mode=os.environ.get('FAKE_INSPECT','exists')
    if mode=='missing': print(os.environ.get('FAKE_MISSING_TEXT','No such container'),file=sys.stderr);sys.exit(1)
    if mode=='unavailable': print('Cannot connect to runtime daemon',file=sys.stderr);sys.exit(1)
    print(json.dumps([{'id':os.environ['FAKE_ID']}]))
elif args[0]=='rm':
    if os.environ.get('FAKE_REMOVE')=='missing': print('No such container',file=sys.stderr);sys.exit(1)
    if os.environ.get('FAKE_REMOVE','0')!='0': print('Removal denied by runtime',file=sys.stderr);sys.exit(8)
'''


class ContainerCleanupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.cache=self.root/'cache'
        self.cache.mkdir()
        self.bin=self.root/'bin'
        self.bin.mkdir()
        for runtime in ('docker','container'):
            executable=self.bin/runtime
            executable.write_text(FAKE)
            executable.chmod(0o700)
        self.calls=self.root/'calls'

    def execute(self,runtime='docker',code=17,**options):
        self.calls.write_text('')
        env=dict(os.environ,PATH=str(self.bin)+os.pathsep+os.environ['PATH'],
                 FAKE_CALLS=str(self.calls),FAKE_ID='a'*64,FAKE_EXIT=str(code))
        env.update(options)
        result=subprocess.run(['bash',str(ROOT/'scripts/run-container.sh'),runtime,str(self.cache),
                               runtime,'run','--rm','--name','my-test','example:image'],
                              env=env,capture_output=True,text=True)
        calls=[json.loads(line) for line in self.calls.read_text().splitlines()]
        return result,calls

    def test_success_and_failure_remove_only_the_recorded_id_for_both_runtimes(self):
        for runtime in ('docker','container'):
            for code in (0,17):
                with self.subTest(runtime=runtime,code=code):
                    result,calls=self.execute(runtime,code)
                    self.assertEqual(result.returncode,code,result.stderr)
                    self.assertEqual(calls[-1],['rm','--force','a'*64])
                    self.assertIn('[CONTAINER_REMOVED]',result.stderr)
                    if code: self.assertIn('MOCK_ORIGINAL_FAILURE',result.stderr)
                    self.assertFalse(list(self.cache.glob('.launch-*')))

    def test_runtime_auto_removal_is_reported_without_deleting_other_containers(self):
        for runtime in ('docker','container'):
            result,calls=self.execute(runtime,FAKE_INSPECT='missing')
            self.assertEqual(result.returncode,17,result.stderr)
            self.assertNotIn('rm',[call[0] for call in calls])
            self.assertIn('already removed',result.stderr)
            self.assertFalse(list(self.cache.glob('.launch-*')))

    def test_docker_missing_object_message_is_recognized_as_already_removed(self):
        result,calls=self.execute(FAKE_INSPECT='missing',FAKE_MISSING_TEXT='error: no such object: '+('a'*64))
        self.assertEqual(result.returncode,17,result.stderr)
        self.assertIn('[CONTAINER_REMOVED]',result.stderr)
        self.assertNotIn('[CONTAINER_CLEANUP_FAILED]',result.stderr)
        self.assertNotIn('rm',[call[0] for call in calls])

    def test_failed_creation_never_removes_a_container_with_a_colliding_name(self):
        result,calls=self.execute(FAKE_CREATED='0')
        self.assertEqual(result.returncode,17)
        self.assertEqual(len(calls),1)
        self.assertIn('[CONTAINER_NOT_CREATED]',result.stderr)

    def test_cleanup_failure_is_reported_and_original_exit_code_is_preserved(self):
        for code,expected in [(17,17),(0,1)]:
            result,calls=self.execute(code=code,FAKE_REMOVE='8')
            self.assertEqual(result.returncode,expected,result.stderr)
            self.assertIn('[CONTAINER_CLEANUP_FAILED]',result.stderr)
            self.assertIn('Removal denied',result.stderr)
            self.assertTrue(list(self.cache.glob('.launch-*/remove.log')))

    def test_concurrent_auto_removal_is_not_reported_as_cleanup_failure(self):
        result,calls=self.execute(FAKE_REMOVE='missing')
        self.assertEqual(result.returncode,17,result.stderr)
        self.assertIn('[CONTAINER_REMOVED]',result.stderr)
        self.assertNotIn('[CONTAINER_CLEANUP_FAILED]',result.stderr)
        self.assertFalse(list(self.cache.glob('.launch-*')))

    def test_unavailable_runtime_is_not_mistaken_for_successful_cleanup(self):
        result,calls=self.execute(FAKE_INSPECT='unavailable')
        self.assertEqual(result.returncode,17)
        self.assertIn('[CONTAINER_CLEANUP_FAILED]',result.stderr)
        self.assertNotIn('[CONTAINER_REMOVED]',result.stderr)

    def test_invalid_creation_id_is_never_used_as_a_deletion_argument(self):
        result,calls=self.execute(FAKE_ID='--all')
        self.assertEqual(result.returncode,17)
        self.assertEqual(len(calls),1)
        self.assertIn('Invalid recorded container ID',result.stderr)


if __name__=='__main__': unittest.main()
