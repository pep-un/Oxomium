"""Host-side safety tests using a disposable directory and fake Docker/curl.

No Docker daemon, SSH connection, real demo directory or destructive host
operation is used. Only the hard-coded installation root is substituted.
"""
import fcntl
import json
import os
import pwd
from pathlib import Path
import shutil
import socket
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
assert args[:2] == ["--host", "unix://" + os.environ["TEST_SOCKET"]]
args = args[2:]
if os.environ.get("REAL_DOCKER") and args[0] in ("ps", "inspect"):
    os.execv(os.environ["REAL_DOCKER"], [os.environ["REAL_DOCKER"],
             "--host", "unix:///var/run/docker.sock", *args])
if args[0] == "info":
    if os.environ.get("DAEMON_UNAVAILABLE"):
        sys.exit(1)
    print(json.dumps({"SecurityOptions": ["name=seccomp"] if os.environ.get("ROOTFUL_DAEMON") else ["name=rootless"],
                      "DockerRootDir": os.environ.get("WRONG_DATA_ROOT", os.environ["DATA_ROOT"]),
                      "CgroupDriver": "systemd", "CgroupVersion": "2", "MemoryLimit": True,
                      "CpuCfsQuota": True, "PidsLimit": not bool(os.environ.get("MISSING_CGROUP"))}))
elif args[0] == "compose":
    args = args[args.index("-f") + 2:]
    if args[:2] == ["config", "--format"]:
        print(Path(os.environ["CONFIG_JSON"]).read_text())
    elif args[0] == "run":
        if "--entrypoint" in args and args[args.index("--entrypoint") + 1] == "python":
            failure = "FAIL_CLEAR" if "shutil.rmtree" in args[-2] else "FAIL_PROBE"
        else:
            failure = "FAIL_INIT"
        sys.exit(int(os.environ.get(failure, "0")))
    elif args[0] == "down":
        pass
    elif args[:2] == ["ps", "-q"]:
        print("demo-container")
elif args[0] == "run":
    assert "--network" in args and "none" in args and "--read-only" in args
    assert "-v" not in args and "--volume" not in args and "--mount" not in args
    assert "--env-file" not in args
    assert "--check-config" in args
    sys.exit(int(os.environ.get("FAIL_PREFLIGHT", "0")))
elif args == ["ps", "-aq"] and os.environ.get("FOREIGN_MOUNT"):
    print("foreign-container")
elif args == ["inspect", "foreign-container"]:
    print(json.dumps([{"Config": {"Labels": {}}, "Mounts": [
        {"Source": os.environ["STORAGE"] + "/data"}]}]))
elif args[:2] == ["image", "inspect"] or args[0] == "inspect":
    print("sha256:local-image")
'''
CURL = '''#!/usr/bin/env python3
import os, sys
from pathlib import Path
args = sys.argv[1:]
assert args[0] == "-q" and "--proto" in args and "=https" in args
assert "--location" not in args and "-k" not in args
Path(args[args.index("--output") + 1]).write_text(os.environ.get("HEALTH_BODY", os.environ["EXPECTED_IMAGE"]))
print(os.environ.get("HEALTH_STATUS", "200"), end="")
'''


class RebuildSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.storage = self.root / 'storage'
        self.storage.mkdir()
        for name in ('data', 'media', 'staticfiles'):
            (self.storage / name).mkdir()
        (self.storage / '.demo-storage').write_text('oxomium-demo\n')
        (self.root / '.demo-instance').write_text('oxomium-demo\n')
        (self.root / '.env').write_text('test-only\n')
        (self.root / '.env').chmod(0o640)
        self.state = self.root / 'state'
        self.data_root = self.root / 'docker-data' / 'engine'
        self.state.mkdir(mode=0o700)
        self.data_root.parent.mkdir(mode=0o700)
        self.data_root.mkdir(mode=0o700)
        self.socket_path = self.root / 'docker.sock'
        sock = socket.socket(socket.AF_UNIX)
        sock.bind(str(self.socket_path))
        self.addCleanup(sock.close)
        (self.root / 'compose.yaml').write_text('test-only\n')
        (self.root / 'health-url').write_text('https://demo.example.org/demo-health/\n')
        self.log = self.root / 'docker.log'
        self.script = self.root / 'rebuild-demo.sh'
        content = SCRIPT.read_text()
        self.assertIn('readonly ROOT=/opt/docker/rootless/oxomium-demo PROJECT=', content)
        content = content.replace('readonly ROOT=/opt/docker/rootless/oxomium-demo PROJECT=',
                                  f'readonly ROOT={self.root} PROJECT=', 1)
        content = content.replace('readonly TRUSTED_UID=0 RUNTIME_USER=docker-rootless',
                                  f'readonly TRUSTED_UID={os.getuid()} RUNTIME_USER={pwd.getpwuid(os.getuid()).pw_name}')
        content = content.replace(
            'readonly STORAGE=/var/opt/oxomium-demo/storage STATE=/var/opt/oxomium-demo/state',
            f'readonly STORAGE={self.storage} STATE={self.state}')
        content = content.replace('readonly DATA_ROOT=/var/lib/docker-rootless',
                                  f'readonly DATA_ROOT={self.data_root}')
        content = content.replace(
            '[[ "$(stat -c \'%u\' "$(dirname "$ROOT")")" == "$TRUSTED_UID" ]]',
            '[[ "$TRUSTED_UID" == "$EUID" ]]')
        # All identity substitutions are confined to the fake-daemon harness.
        content = content.replace('"$EUID" != 0', '"$EUID" == "$EUID"', 1)
        content = content.replace('readonly SOCKET="/run/user/$EUID/docker.sock"',
                                  f'readonly SOCKET="{self.socket_path}"')
        content = content.replace('export PATH=/usr/sbin:/usr/bin:/sbin:/bin',
                                  f'export PATH={self.bin}:/usr/sbin:/usr/bin:/sbin:/bin')
        content = content.replace('flock -w 120', 'flock -w 1')
        # Host boundary checks are exercised on the real dual-daemon runner.
        content = content.replace("check_host_bounds || fail 'Host resource boundary verification failed'", 'true', 1)
        content = content.replace('\ncheck_host_bounds\n', '\ntrue\n')
        self.script.write_text(content)
        for name, source in [('docker', DOCKER), ('curl', CURL)]:
            path = self.bin / name
            path.write_text(source)
            path.chmod(0o700)
        (self.bin / 'sleep').write_text('#!/bin/sh\nexit 0\n')
        (self.bin / 'sleep').chmod(0o700)
        config = {
            'name': 'oxomium-demo',
            'services': {'web': {
                'image': IMAGE,
                'cpus': 2.0, 'mem_limit': 1073741824, 'pids_limit': 128,
                'read_only': True,
                'tmpfs': ['/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777'],
                'logging': {'driver': 'json-file', 'options': {'max-size': '10m', 'max-file': '3'}},
                'cap_drop': ['ALL'], 'security_opt': ['no-new-privileges:true'],
                'networks': {'default': None},
                'environment': {
                    'OXOMIUM_DEMO_INSTANCE': 'true', 'DEBUG': 'False',
                    'DB_NAME': 'data/demo.sqlite3', 'MEDIA_ROOT': '/app/media',
                    'STATIC_ROOT': '/app/staticfiles', 'DEMO_IMAGE_REF': IMAGE,
                    'SESSION_COOKIE_SECURE': 'True', 'SECURE_SSL_REDIRECT': 'True',
                    'SESSION_COOKIE_HTTPONLY': 'True', 'SECURE_HSTS_SECONDS': '31536000',
                    'SECRET_KEY': 'test-only-key', 'DEMO_PASSWORD': 'test-only-password',
                },
                'ports': [{'host_ip': '127.0.0.1', 'published': '8001', 'target': 8000}],
                'volumes': [
                    {'type': 'bind', 'source': str(self.storage / name),
                     'target': '/app/' + name, 'bind': {'create_host_path': False}}
                    for name in ('data', 'media', 'staticfiles')
                ],
            }},
            'networks': {'default': {'internal': True}},
        }
        self.config = self.root / 'config.json'
        self.config.write_text(json.dumps(config))
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
                        DOCKER_LOG=str(self.log), CONFIG_JSON=str(self.config), EXPECTED_IMAGE=IMAGE,
                        TEST_SOCKET=str(self.socket_path), DATA_ROOT=str(self.data_root),
                        STORAGE=str(self.storage))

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

    def test_lock_contention_fails_before_docker(self):
        with (self.state / '.rebuild.lock').open('w') as handle:
            (self.state / '.rebuild.lock').chmod(0o600)
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.invoke('release', IMAGE, SHA, STAMP)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_insecure_configuration_fails_before_rebuild(self):
        config = json.loads(self.config.read_text())
        config['services']['web']['privileged'] = True
        self.config.write_text(json.dumps(config))
        result = self.invoke('release', IMAGE, SHA, STAMP)
        self.assertNotEqual(result.returncode, 0)
        self.assert_not_destructive()

    def test_world_writable_config_is_rejected(self):
        (self.root / 'compose.yaml').chmod(0o666)
        result = self.invoke('release', IMAGE, SHA, STAMP)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_failed_https_stops_web_and_preserves_pending_marker(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, HEALTH_STATUS='302')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.state / 'rebuild-pending').exists())
        self.assertFalse((self.state / 'deployed-release').exists())
        self.assertTrue(any('stop' in call for call in self.calls()))

    def test_wrong_digest_fails_https(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, HEALTH_BODY='different-image')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.state / 'deployed-release').exists())

    def test_daemon_guard_rejects_rootful_wrong_storage_and_missing_limits(self):
        for env in ({'ROOTFUL_DAEMON': '1'}, {'WRONG_DATA_ROOT': '/var/lib/docker'},
                    {'MISSING_CGROUP': '1'}, {'DAEMON_UNAVAILABLE': '1'}):
            with self.subTest(env=env):
                result = self.invoke('release', IMAGE, SHA, STAMP, **env)
                self.assertNotEqual(result.returncode, 0)
                self.assert_not_destructive()
                self.assertFalse((self.state / 'rebuild-pending').exists())

    def test_missing_or_symlink_socket_fails_closed(self):
        self.socket_path.unlink()
        self.assertNotEqual(self.invoke('release', IMAGE, SHA, STAMP).returncode, 0)
        self.socket_path.symlink_to('/var/run/docker.sock')
        self.assertNotEqual(self.invoke('release', IMAGE, SHA, STAMP).returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_external_network_is_rejected(self):
        config = json.loads(self.config.read_text())
        config['networks']['default']['internal'] = False
        self.config.write_text(json.dumps(config))
        self.assertNotEqual(self.invoke('release', IMAGE, SHA, STAMP).returncode, 0)
        self.assert_not_destructive()

    def test_bad_marker_fails_before_docker(self):
        (self.root / '.demo-instance').write_text('other-project\n')
        result = self.invoke('release', IMAGE, SHA, STAMP)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_foreign_mount_fails_before_rebuild(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, FOREIGN_MOUNT='1')
        self.assertNotEqual(result.returncode, 0)
        self.assert_not_destructive()

    def test_preflight_failure_preserves_instance(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, FAIL_PREFLIGHT='1')
        self.assertNotEqual(result.returncode, 0)
        self.assert_not_destructive()
        self.assertFalse((self.state / 'rebuild-pending').exists())

    def test_daemon_mount_probe_failure_preserves_instance(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, FAIL_PROBE='1')
        self.assertNotEqual(result.returncode, 0)
        self.assert_not_destructive()
        self.assertFalse((self.state / 'rebuild-pending').exists())

    def test_failed_storage_clear_never_starts_web(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, FAIL_CLEAR='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.state / 'rebuild-pending').exists())
        self.assertFalse(any('up' in call for call in self.calls()))

    def test_failed_initialization_never_starts_web(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, FAIL_INIT='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.state / 'rebuild-pending').exists())
        self.assertFalse(any('up' in call for call in self.calls()))
        self.assertFalse((self.state / 'deployed-release').exists())
        self.assertNotEqual(self.invoke('nightly').returncode, 0)

    def test_success_and_nightly_use_same_digest(self):
        result = self.invoke('release', IMAGE, SHA, STAMP)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.state / 'deployed-release').read_text().strip(),
                         f'{IMAGE} {SHA} {STAMP}')
        self.assertFalse((self.state / 'rebuild-pending').exists())
        result = self.invoke('nightly')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call[-1] for call in self.calls() if 'pull' in call],
                         [IMAGE, IMAGE])

    def test_superseded_release_is_rejected(self):
        (self.state / 'deployed-release').write_text(f'{IMAGE} {SHA} {STAMP}\n')
        (self.state / 'deployed-release').chmod(0o600)
        result = self.invoke('release', IMAGE, SHA, '2026-12-11T12:00:00Z')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])


    @unittest.skipUnless(os.environ.get('RUN_REAL_DOCKER_TESTS') == '1',
                         'Requires a disposable Docker CI runner')
    def test_real_compose_configuration_matches_guard(self):
        docker = shutil.which('docker')
        self.assertIsNotNone(docker)
        (self.root / 'compose.yaml').write_text(
            (SCRIPT.parent / 'compose.yaml').read_text().replace(
                '/var/opt/oxomium-demo/storage', str(self.storage)))
        env_text = (SCRIPT.parent / 'env.example').read_text()
        env_text = env_text.replace('replace-with-a-unique-secret', 'synthetic-key')
        env_text = env_text.replace('replace-with-a-demo-password', 'synthetic-password')
        (self.root / '.env').write_text(env_text)
        result = subprocess.run([docker, 'compose', '--project-name', 'oxomium-demo',
                                 '--project-directory', str(self.root),
                                 '--env-file', str(self.root / '.env'),
                                 '-f', str(self.root / 'compose.yaml'), 'config', '--format', 'json'],
                                env=dict(os.environ, OXOMIUM_IMAGE_REF=IMAGE),
                                capture_output=True, text=True, timeout=30, check=True)
        self.config.write_text(result.stdout)
        result = self.invoke('release', IMAGE, SHA, STAMP)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_read_only_or_auto_created_bind_is_rejected(self):
        baseline = self.config.read_text()
        for kind in ('rootfs', 'bind'):
            with self.subTest(kind=kind):
                config = json.loads(baseline)
                if kind == 'rootfs':
                    config['services']['web']['read_only'] = False
                else:
                    config['services']['web']['volumes'][0]['bind']['create_host_path'] = True
                self.config.write_text(json.dumps(config))
                self.assertNotEqual(self.invoke('release', IMAGE, SHA, STAMP).returncode, 0)
                self.assert_not_destructive()

    @unittest.skipUnless(os.environ.get('RUN_REAL_DOCKER_TESTS') == '1',
                         'Requires a disposable Docker CI runner')
    def test_real_foreign_bind_consumer_blocks_reset(self):
        docker = shutil.which('docker')
        self.assertIsNotNone(docker)
        self.env['REAL_DOCKER'] = docker
        def run(*args, check=True):
            return subprocess.run([docker, '--host', 'unix:///var/run/docker.sock', *args],
                                  check=check, capture_output=True, text=True, timeout=90)
        marker = self.storage / 'data' / 'witness.txt'
        marker.write_text('synthetic')
        foreign = run('create', '--mount', f'type=bind,src={self.storage},dst=/witness,readonly',
                      'alpine:3.23', 'true').stdout.strip()
        self.addCleanup(lambda: run('rm', '-f', foreign, check=False))
        self.assertNotEqual(self.invoke('release', IMAGE, SHA, STAMP).returncode, 0)
        self.assert_not_destructive()
        self.assertEqual(marker.read_text(), 'synthetic')


class ReleaseInputTests(unittest.TestCase):
    def test_release_tag_validation(self):
        script = SCRIPT.parents[2] / 'scripts' / 'validate_release_tag.sh'
        for tag in ('v3.8', 'v3.9.0', 'v3.9.0-beta.1', 'v0.0.0-rc.2'):
            with self.subTest(tag=tag):
                self.assertEqual(subprocess.run(['bash', str(script), tag],
                                 capture_output=True, check=False).returncode, 0)
        for tag in ('latest', 'v03.9.0', 'v3.9.0-01', 'v3.9.0+build',
                    'v3.9.0-beta..1', 'v3.9.0 beta', 'v3.9.0;echo'):
            with self.subTest(tag=tag):
                self.assertNotEqual(subprocess.run(['bash', str(script), tag],
                                    capture_output=True, check=False).returncode, 0)

if __name__ == '__main__':
    unittest.main()
