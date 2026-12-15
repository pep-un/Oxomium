"""Regression tests for publication report gates."""
import unittest
from scripts.ci.reports import sanitize_trivy, validate_sbom


class ReportTests(unittest.TestCase):
    """Reject malformed or blocking scan inputs."""

    def test_empty_report(self):
        with self.assertRaises(ValueError):
            sanitize_trivy({"SchemaVersion": 2, "Results": []})

    def test_invalid_result(self):
        with self.assertRaises(ValueError):
            sanitize_trivy({"SchemaVersion": 2, "Results": [{}]})

    def test_blocking_and_redaction(self):
        data = {"SchemaVersion": 2, "Metadata": {"Config": {"Env": ["TOKEN=example"]}},
                "Results": [{"Target": "image", "Class": "os-pkgs",
                             "Vulnerabilities": [{"Severity": "HIGH", "VulnerabilityID": "CVE-test",
                                                  "PkgName": "package"}],
                             "Secrets": [{"Match": "private-value"}]}]}
        report, blocked = sanitize_trivy(data)
        self.assertEqual(blocked, 2)
        self.assertNotIn("private-value", str(report))
        self.assertNotIn("TOKEN", str(report))

    def test_invalid_sbom(self):
        with self.assertRaises(ValueError):
            validate_sbom({"bomFormat": "CycloneDX", "components": []})
