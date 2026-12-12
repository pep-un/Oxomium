"""Host-side safety tests using a disposable directory and fake Docker/curl.

No Docker daemon, SSH connection, real demo directory or destructive host
operation is used. Only the hard-coded installation root is substituted.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'rebuild-demo.sh'
IMAGE = 'docker.io/pepun/oxomium@sha256:' + 'a' * 64
SHA = 'b' * 40
STAMP = '2026-12-12T12:00:00Z'

DOCKER = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ["DOCKER_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")
assert args[:2] == ["--host", "unix:///var/run/docker.sock"]
args = args[2:]
if args[0] == "compose":
    args = args[args.index("-f") + 2:]
    if args[:2] == ["config", "--format"]:
        print(Path(os.environ["CONFIG_JSON"]).read_text())
    elif args[0] == "run":
        if "initialize_demo" in args and "--check-config" in args:
            sys.exit(int(os.environ.get("FAIL_PREFLIGHT", "0")))
        sys.exit(int(os.environ.get("FAIL_INIT", "0")))
    elif args[:2] == ["ps", "-q"]:
        print("demo-container")
elif args[:2] == ["volume", "ls"]:
    if os.environ.get("FOREIGN_VOLUME"):
        print("oxomium-demo_data")
elif args[:2] == ["volume", "inspect"]:
    print("foreign:data:true:local:0")
elif args[:2] == ["image", "inspect"] or args[0] == "inspect":
    print("sha256:local-image")
'''
CURL = '''#!/usr/bin/env python3
import os, sys
from pathlib import Path
args = sys.argv[1:]
assert "--proto" in args and "=https" in args
assert "--location" not in args and "-k" not in args
Path(args[args.index("--output") + 1]).write_text(os.environ["EXPECTED_IMAGE"])
print("200", end="")
'''


class RebuildSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        (self.root / 'staticfiles').mkdir()
        (self.root / '.demo-instance').write_text('oxomium-demo\n')
        (self.root / '.env').write_text('test-only\n')
        (self.root / 'compose.yaml').write_text('test-only\n')
        (self.root / 'health-url').write_text('https://demo.example.org/demo-health/\n')
        self.log = self.root / 'docker.log'
        self.script = self.root / 'rebuild-demo.sh'
        content = SCRIPT.read_text()
        self.assertIn('readonly ROOT=/opt/oxomium-demo PROJECT=', content)
        self.script.write_text(content.replace('readonly ROOT=/opt/oxomium-demo PROJECT=',
                                               f'readonly ROOT={self.root} PROJECT=', 1))
        for name, source in [('docker', DOCKER), ('curl', CURL)]:
            path = self.bin / name
            path.write_text(source)
            path.chmod(0o700)
        config = {
            'name': 'oxomium-demo',
            'services': {'web': {
                'image': IMAGE,
                'environment': {
                    'OXOMIUM_DEMO_INSTANCE': 'true', 'DEBUG': 'False',
                    'DB_NAME': 'data/demo.sqlite3', 'MEDIA_ROOT': '/app/media',
                    'STATIC_ROOT': '/app/staticfiles', 'DEMO_IMAGE_REF': IMAGE,
                    'SESSION_COOKIE_SECURE': 'True', 'SECURE_SSL_REDIRECT': 'True',
                    'SECRET_KEY': 'test-only-key', 'DEMO_PASSWORD': 'test-only-password',
                },
                'ports': [{'host_ip': '127.0.0.1', 'published': '8001', 'target': 8000}],
                'volumes': [
                    {'type': 'volume', 'source': 'data', 'target': '/app/data'},
                    {'type': 'volume', 'source': 'media', 'target': '/app/media'},
                    {'type': 'bind', 'source': str(self.root / 'staticfiles'), 'target': '/app/staticfiles'},
                ],
            }},
            'volumes': {name: {
                'name': 'oxomium-demo_' + name,
                'labels': {'oxomium.demo.disposable': 'true'},
            } for name in ('data', 'media')},
        }
        self.config = self.root / 'config.json'
        self.config.write_text(json.dumps(config))
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
                        DOCKER_LOG=str(self.log), CONFIG_JSON=str(self.config), EXPECTED_IMAGE=IMAGE)

    def invoke(self, *args, **extra_env):
        if not shutil.which('flock'):
            self.skipTest('flock is required')
        return subprocess.run(['bash', str(self.script), *args],
                              env=dict(self.env, **extra_env), capture_output=True,
                              text=True, timeout=20, check=False)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def assert_not_destructive(self):
        self.assertFalse(any('down' in call or 'rm' in call[2:4] for call in self.calls()))

    def test_bad_marker_fails_before_docker(self):
        (self.root / '.demo-instance').write_text('other-project\n')
        result = self.invoke('release', IMAGE, SHA, STAMP)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_foreign_volume_fails_before_rebuild(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, FOREIGN_VOLUME='1')
        self.assertNotEqual(result.returncode, 0)
        self.assert_not_destructive()

    def test_preflight_failure_preserves_instance(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, FAIL_PREFLIGHT='1')
        self.assertNotEqual(result.returncode, 0)
        self.assert_not_destructive()
        self.assertFalse((self.root / 'rebuild-pending').exists())

    def test_failed_initialization_never_starts_web(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, FAIL_INIT='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.root / 'rebuild-pending').exists())
        self.assertFalse(any('up' in call for call in self.calls()))
        self.assertFalse((self.root / 'deployed-release').exists())
        self.assertNotEqual(self.invoke('nightly').returncode, 0)

    def test_success_and_nightly_use_same_digest(self):
        result = self.invoke('release', IMAGE, SHA, STAMP)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / 'deployed-release').read_text().strip(),
                         f'{IMAGE} {SHA} {STAMP}')
        self.assertFalse((self.root / 'rebuild-pending').exists())
        result = self.invoke('nightly')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call[-1] for call in self.calls() if 'pull' in call],
                         [IMAGE, IMAGE])

    def test_superseded_release_is_rejected(self):
        (self.root / 'deployed-release').write_text(f'{IMAGE} {SHA} {STAMP}\n')
        result = self.invoke('release', IMAGE, SHA, '2026-12-11T12:00:00Z')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main()
