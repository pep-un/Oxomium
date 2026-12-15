"""Regression cases for independent PR path decisions."""
import unittest
from scripts.ci.detect_changes import decisions


class ChangeDetectionTests(unittest.TestCase):
    """Preserve existing coverage and cover shared infrastructure."""

    def test_scopes(self):
        for path, expected in (
            ("docs/main.md", (False, False)),
            ("compose.yaml", (True, False)),
            ("requirements.txt", (False, True)),
            ("Dockerfile", (True, True)),
            ("conformity/fixtures/frameworks.yaml", (True, False)),
            ("deploy/demo/rebuild-demo.sh", (True, False)),
            (".github/actions/docker-lint/action.yml", (True, True)),
            ("scripts/ci/verify_oci.py", (True, True)),
            (".github/workflows/ci-pull-request.yml", (True, True)),
            (".github/workflows/validate-pr.yml", (True, True)),
            ("conformity/models.py", (False, False)),
        ):
            with self.subTest(path=path):
                match = decisions([path])
                self.assertEqual((bool(match["docker"]), bool(match["oci"])), expected)

    def test_combination(self):
        self.assertEqual(decisions(["compose.yaml", "requirements.txt"]),
                         {"docker": ["compose.yaml"], "oci": ["requirements.txt"]})
