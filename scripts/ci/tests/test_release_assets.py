"""Verify the exact public asset set and reject tampering."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts.ci.release_assets import asset_checksums, asset_names


class AssetTests(unittest.TestCase):
    """Test checksum generation and verification without remote calls."""

    def test_tampering(self):
        version = "3.9.0"
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            tarball, source, image, report = asset_names(version)
            (directory / tarball).write_bytes(b"synthetic tarball")
            sbom = {"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
                    "components": [{"name": "component", "type": "library"}]}
            for filename in (source, image):
                (directory / filename).write_text(json.dumps(sbom), encoding="utf-8")
            (directory / report).write_text(json.dumps({
                "SchemaVersion": 2, "ArtifactType": "container_image",
                "Results": [{"Target": "image", "Class": "os-pkgs", "Vulnerabilities": []}]
            }), encoding="utf-8")
            checksum = asset_checksums(directory, version)
            self.assertEqual(asset_checksums(directory, version, verify=True), checksum)
            (directory / tarball).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "checksums"):
                asset_checksums(directory, version, verify=True)
