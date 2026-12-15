"""Isolated integrity tests for the OCI handoff."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import io
import tarfile
import unittest
from unittest.mock import patch

from scripts.ci.oci_candidate import MANIFEST, CONFIG, main, pack, unpack, verify_layout, verify_runtime


def descriptor(layout, content, media_type):
    """Create one synthetic OCI blob descriptor."""
    digest = hashlib.sha256(content).hexdigest()
    (layout / "blobs" / "sha256" / digest).write_bytes(content)
    return {"mediaType": media_type, "digest": "sha256:" + digest, "size": len(content)}


def sample(layout):
    """Create a minimal, single-manifest OCI layout."""
    (layout / "blobs" / "sha256").mkdir(parents=True)
    (layout / "oci-layout").write_text('{"imageLayoutVersion":"1.0.0"}', encoding="utf-8")
    layer = descriptor(layout, b"layer", "application/vnd.oci.image.layer.v1.tar")
    config = descriptor(layout, json.dumps({"rootfs": {"type": "layers",
                        "diff_ids": [layer["digest"]]}}).encode(), CONFIG)
    manifest = descriptor(layout, json.dumps({"schemaVersion": 2, "mediaType": MANIFEST,
                          "config": config, "layers": [layer]}).encode(), MANIFEST)
    (layout / "index.json").write_text(json.dumps({"schemaVersion": 2, "manifests": [manifest]}),
                                       encoding="utf-8")
    return manifest["digest"]


class CandidateTests(unittest.TestCase):
    """Exercise exact identity, tampering and missing data."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.layout = self.root / "layout"
        self.digest = sample(self.layout)
        env = patch.dict(os.environ, {"GITHUB_REPOSITORY": "pep-un/Oxomium", "GITHUB_SHA": "a" * 40,
                                      "GITHUB_RUN_ID": "42", "GITHUB_RUN_ATTEMPT": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.candidate = self.root / "candidate"
        self.meta = pack(self.layout, self.candidate, "3.9.0-beta.3")

    def verify(self, version="3.9.0-beta.3"):
        """Unpack using producer metadata."""
        unpack(self.candidate, self.root / "unpacked", version, "1",
               self.digest, self.meta["archive_sha256"])

    def test_roundtrip(self):
        self.verify()
        self.assertEqual(verify_layout(self.root / "unpacked")[0], self.digest)

    def test_tampered_transfer(self):
        with (self.candidate / "oci.tar").open("ab") as stream:
            stream.write(b"bad")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.verify()

    def test_wrong_version(self):
        with self.assertRaisesRegex(ValueError, "identity"):
            self.verify("3.9.1")

    def test_missing_blob(self):
        (self.layout / "blobs" / "sha256" / self.digest.split(":")[1]).unlink()
        with self.assertRaisesRegex(ValueError, "blob"):
            verify_layout(self.layout)

    def test_layout_directory_symlink(self):
        real_blobs = self.root / "external-blobs"
        (self.layout / "blobs").rename(real_blobs)
        (self.layout / "blobs").symlink_to(real_blobs, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "directory"):
            verify_layout(self.layout)

    def test_unexpected_archive_path(self):
        archive = self.candidate / "oci.tar"
        with tarfile.open(archive, "a") as tar:
            member = tarfile.TarInfo("../outside")
            member.size = 1
            tar.addfile(member, io.BytesIO(b"x"))
        checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.meta["archive_sha256"] = checksum
        (self.candidate / "candidate.json").write_text(json.dumps(self.meta), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "archive member"):
            self.verify()
        self.assertFalse((self.root / "outside").exists())

    def test_cli_rejects_path_and_image_arguments(self):
        for command in (["pack", "/tmp/input", "/tmp/output"],
                        ["runtime", "--help-image"], ["verify", "/tmp/input"]):
            with self.subTest(command=command), patch("sys.argv", ["oci_candidate", *command]):
                with self.assertRaises(SystemExit) as result:
                    main()
                self.assertEqual(result.exception.code, 2)

    @patch("scripts.ci.oci_candidate.subprocess.check_output")
    def test_fixed_runtime_image(self, inspect):
        _, config_digest, layers = verify_layout(self.layout)
        inspect.return_value = json.dumps([{"Id": config_digest, "RootFS": {"Layers": layers}}])
        self.assertEqual(verify_runtime(self.layout), config_digest)
        inspect.assert_called_once_with(["docker", "image", "inspect", "oxomium:validated"])
