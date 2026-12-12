"""Regression tests for the CI-only rebuild script adaptation."""
from pathlib import Path
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / 'rebuild-demo.sh'
ADAPTER = Path(__file__).with_name('render_rebuild.py')
PROJECT = 'oxomium-e2e-abc123'


class RenderRebuildTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='oxomium-demo-ci.')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / 'install'
        self.root.mkdir()

    def render(self, source=SOURCE, project=PROJECT, root=None):
        return subprocess.run(
            ['python3', str(ADAPTER), str(source), str(root or self.root), project],
            check=False, capture_output=True, text=True, timeout=10,
        )

    def test_overlapping_project_name_preserves_exact_root_and_guards(self):
        original = SOURCE.read_text(encoding='utf-8')
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = {
            'readonly ROOT=/opt/docker/rootless/oxomium-demo PROJECT=oxomium-demo':
                f'readonly ROOT={self.root} PROJECT={PROJECT}',
            r"readonly IMAGE_PATTERN='^docker\.io/pepun/oxomium@sha256:[0-9a-f]{64}$'":
                r"readonly IMAGE_PATTERN='^(10\.0\.2\.2|127\.0\.0\.1):5000/oxomium@sha256:[0-9a-f]{64},
            'require(c.get("name") == "oxomium-demo")':
                f'require(c.get("name") == "{PROJECT}")',
            'readonly STORAGE=/var/opt/oxomium-demo/storage STATE=/var/opt/oxomium-demo/state':
                f'readonly STORAGE={self.root}/storage STATE={self.root}/state',
            'readonly DATA_ROOT=/var/lib/docker-rootless':
                f'readonly DATA_ROOT={self.root}/docker-data/engine',
        }
        original_lines = original.splitlines()
        actual_lines = result.stdout.splitlines()
        self.assertEqual(len(original_lines), len(actual_lines))
        self.assertEqual(actual_lines, [expected.get(line, line) for line in original_lines])
        self.assertEqual(sum(a != b for a, b in zip(original_lines, actual_lines)), 5)
        self.assertIn('oxomium-demo-ci.', str(self.root))
        self.assertEqual(SOURCE.read_text(encoding='utf-8'), original)
        syntax = subprocess.run(['bash', '-n'], input=result.stdout,
                                capture_output=True, text=True, check=False)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

    def test_changed_production_contract_fails_closed(self):
        altered = self.root / 'changed.sh'
        altered.write_text(SOURCE.read_text(encoding='utf-8').replace(
            'readonly ROOT=/opt/docker/rootless/oxomium-demo PROJECT=oxomium-demo',
            'readonly ROOT=/unexpected PROJECT=oxomium-demo',
        ), encoding='utf-8')
        result = self.render(source=altered)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn('Unexpected production script contract', result.stderr)

    def test_production_project_and_noncanonical_root_are_rejected(self):
        invalid_project = self.render(project='oxomium-demo')
        self.assertNotEqual(invalid_project.returncode, 0)
        self.assertEqual(invalid_project.stdout, '')
        alias = self.root.parent / 'alias'
        alias.symlink_to(self.root, target_is_directory=True)
        invalid_root = self.render(root=alias)
        self.assertNotEqual(invalid_root.returncode, 0)
        self.assertEqual(invalid_root.stdout, '')
",
            'require(c.get("name") == "oxomium-demo")':
                f'require(c.get("name") == "{PROJECT}")',
            'readonly STORAGE=/var/opt/oxomium-demo/storage STATE=/var/opt/oxomium-demo/state':
                f'readonly STORAGE={self.root}/storage STATE={self.root}/state',
            'readonly DATA_ROOT=/var/lib/docker-rootless':
                f'readonly DATA_ROOT={self.root}/docker-data/engine',
        }
        original_lines = original.splitlines()
        actual_lines = result.stdout.splitlines()
        self.assertEqual(len(original_lines), len(actual_lines))
        self.assertEqual(actual_lines, [expected.get(line, line) for line in original_lines])
        self.assertEqual(sum(a != b for a, b in zip(original_lines, actual_lines)), 5)
        self.assertIn('oxomium-demo-ci.', str(self.root))
        self.assertEqual(SOURCE.read_text(encoding='utf-8'), original)
        syntax = subprocess.run(['bash', '-n'], input=result.stdout,
                                capture_output=True, text=True, check=False)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

    def test_changed_production_contract_fails_closed(self):
        altered = self.root / 'changed.sh'
        altered.write_text(SOURCE.read_text(encoding='utf-8').replace(
            'readonly ROOT=/opt/docker/rootless/oxomium-demo PROJECT=oxomium-demo',
            'readonly ROOT=/unexpected PROJECT=oxomium-demo',
        ), encoding='utf-8')
        result = self.render(source=altered)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn('Unexpected production script contract', result.stderr)

    def test_production_project_and_noncanonical_root_are_rejected(self):
        invalid_project = self.render(project='oxomium-demo')
        self.assertNotEqual(invalid_project.returncode, 0)
        self.assertEqual(invalid_project.stdout, '')
        alias = self.root.parent / 'alias'
        alias.symlink_to(self.root, target_is_directory=True)
        invalid_root = self.render(root=alias)
        self.assertNotEqual(invalid_root.returncode, 0)
        self.assertEqual(invalid_root.stdout, '')
