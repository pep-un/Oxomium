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
import uuid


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
if os.environ.get("REAL_DOCKER") and (args[0] in ("volume", "ps") or
        (args[0] == "inspect" and ".Config.Labels" in args[2])):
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
        sys.exit(int(os.environ.get("FAIL_INIT", "0")))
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
        (self.root / 'staticfiles').mkdir()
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
        self.assertIn('readonly ROOT=/opt/oxomium-demo PROJECT=', content)
        content = content.replace('readonly ROOT=/opt/oxomium-demo PROJECT=',
                                  f'readonly ROOT={self.root} PROJECT=', 1)
        content = content.replace('readonly TRUSTED_UID=0 RUNTIME_USER=oxomium-demo',
                                  f'readonly TRUSTED_UID={os.getuid()} RUNTIME_USER={pwd.getpwuid(os.getuid()).pw_name}')
        # All identity substitutions are confined to the fake-daemon harness.
        content = content.replace('"$EUID" != 0', '"$EUID" == "$EUID"', 1)
        content = content.replace('readonly SOCKET="/run/user/$EUID/docker.sock"',
                                  f'readonly SOCKET="{self.socket_path}"')
        content = content.replace('export PATH=/usr/sbin:/usr/bin:/sbin:/bin',
                                  f'export PATH={self.bin}:/usr/sbin:/usr/bin:/sbin:/bin')
        content = content.replace('flock -w 120', 'flock -w 1')
        # Host boundary checks are exercised on the real dual-daemon runner.
        content = content.replace("check_host_bounds || fail 'Host resource boundary verification failed'", 'true', 1)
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
                    {'type': 'volume', 'source': 'data', 'target': '/app/data'},
                    {'type': 'volume', 'source': 'media', 'target': '/app/media'},
                    {'type': 'bind', 'source': str(self.root / 'staticfiles'), 'target': '/app/staticfiles'},
                ],
            }},
            'networks': {'default': {'internal': True}},
            'volumes': {name: {
                'name': 'oxomium-demo_' + name,
                'labels': {'oxomium.demo.disposable': 'true'},
            } for name in ('data', 'media')},
        }
        self.config = self.root / 'config.json'
        self.config.write_text(json.dumps(config))
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
                        DOCKER_LOG=str(self.log), CONFIG_JSON=str(self.config), EXPECTED_IMAGE=IMAGE,
                        TEST_SOCKET=str(self.socket_path), DATA_ROOT=str(self.data_root))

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

    def test_foreign_volume_fails_before_rebuild(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, FOREIGN_VOLUME='1')
        self.assertNotEqual(result.returncode, 0)
        self.assert_not_destructive()

    def test_preflight_failure_preserves_instance(self):
        result = self.invoke('release', IMAGE, SHA, STAMP, FAIL_PREFLIGHT='1')
        self.assertNotEqual(result.returncode, 0)
        self.assert_not_destructive()
        self.assertFalse((self.state / 'rebuild-pending').exists())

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
        shutil.copyfile(SCRIPT.parent / 'compose.yaml', self.root / 'compose.yaml')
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

    @unittest.skipUnless(os.environ.get('RUN_REAL_DOCKER_TESTS') == '1',
                         'Requires a disposable Docker CI runner')
    def test_real_volume_isolation(self):
        """Actual volume operations, with application execution mocked.

        The project name is randomized and never uses the production demo name.
        A foreign witness volume and container are kept separate.
        """
        docker = shutil.which('docker')
        self.assertIsNotNone(docker)
        project = 'oxomium-ci-' + uuid.uuid4().hex
        self.script.write_text(self.script.read_text().replace('oxomium-demo', project))
        (self.root / '.demo-instance').write_text(project + '\n')
        self.config.write_text(self.config.read_text().replace('oxomium-demo', project))
        self.env['REAL_DOCKER'] = docker
        names = [project + '_data', project + '_media', project + '_witness']

        def run(*args, check=True):
            return subprocess.run([docker, '--host', 'unix:///var/run/docker.sock', *args],
                                  check=check, capture_output=True, text=True, timeout=90)

        def cleanup(name):
            run('volume', 'rm', name, check=False)

        for name in names:
            self.addCleanup(cleanup, name)
        for role, name in zip(('data', 'media', 'witness'), names):
            owner = project if role != 'witness' else project + '-foreign'
            run('volume', 'create', '--label', 'com.docker.compose.project=' + owner,
                '--label', 'com.docker.compose.volume=' + role,
                '--label', 'oxomium.demo.disposable=true', name)
        # Run only a small, isolated test container to write synthetic markers.
        for name in names:
            run('run', '--rm', '--network', 'none', '--read-only',
                '-v', name + ':/marker', 'alpine:3.23',
                'sh', '-ec', 'printf synthetic > /marker/witness.txt')
        foreign = run('create', '--label', 'com.docker.compose.project=' + project + '-foreign',
                      '-v', names[0] + ':/marker', 'alpine:3.23', 'true').stdout.strip()
        self.addCleanup(lambda: run('rm', '-f', foreign, check=False))
        blocked = self.invoke('release', IMAGE, SHA, STAMP)
        self.assertNotEqual(blocked.returncode, 0)
        self.assert_not_destructive()
        self.assertEqual(run('volume', 'inspect', names[0]).returncode, 0)
        run('rm', foreign)
        result = self.invoke('release', IMAGE, SHA, STAMP)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in names[:2]:
            self.assertNotEqual(run('volume', 'inspect', name, check=False).returncode, 0)
            # Recreate an empty volume with the same name to verify old data is gone.
            run('volume', 'create', name)
            run('run', '--rm', '--network', 'none', '--read-only',
                '-v', name + ':/marker', 'alpine:3.23',
                'test', '!', '-e', '/marker/witness.txt')
        result = run('run', '--rm', '--network', 'none', '--read-only',
                     '-v', names[2] + ':/marker:ro', 'alpine:3.23',
                     'cat', '/marker/witness.txt')
        self.assertEqual(result.stdout, 'synthetic')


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

    def test_trigger_grammar_and_exit_status(self):
        source = (SCRIPT.parent / 'demo-ssh-gate.sh').read_text()
        with tempfile.TemporaryDirectory() as directory:
            stub = Path(directory) / 'rebuild.sh'
            stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit 23\n')
            stub.chmod(0o700)
            gate = Path(directory) / 'gate.sh'
            source = source.replace('== oxomium-demo', '== "$(id -un)"', 1)
            source = source.replace('"$EUID" != 0', '"$EUID" == "$EUID"', 1)
            source = source.replace('/opt/oxomium-demo/rebuild-demo.sh', str(stub))
            gate.write_text(source)
            for request in ('', 'nightly', 'release ' + IMAGE, 'trigger invalid',
                            f'trigger {IMAGE} {SHA} {STAMP} extra', 'sftp',
                            f'trigger {IMAGE} {SHA} {STAMP}\\nother'):
                with self.subTest(request=request):
                    result = subprocess.run(['bash', str(gate)],
                                            env=dict(os.environ, SSH_ORIGINAL_COMMAND=request),
                                            capture_output=True, text=True, check=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, '')
            result = subprocess.run(['bash', str(gate)],
                                    env=dict(os.environ, SSH_ORIGINAL_COMMAND=f'trigger {IMAGE} {SHA} {STAMP}'),
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 23)
            self.assertEqual(result.stdout.splitlines(), ['release', IMAGE, SHA, STAMP])



if __name__ == '__main__':
    unittest.main()
