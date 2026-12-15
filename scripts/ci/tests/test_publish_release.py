"""Test GitHub draft and asset decisions with no remote mutation."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.ci.oci_candidate import sha256
from scripts.ci.publish_release import check_assets, main
from scripts.ci.release_policy import candidate_lines


class PublishReleaseTests(unittest.TestCase):
    """Verify remote metadata before upload or publishing."""

    def test_asset_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "asset").write_bytes(b"test")
            digest = "sha256:" + sha256(directory / "asset")
            release = {"assets": [{"name": "asset", "state": "uploaded", "digest": digest}]}
            self.assertEqual(check_assets(release, directory, {"asset"}), {"asset"})
            release["assets"][0]["digest"] = "sha256:" + "0" * 64
            with self.assertRaises(ValueError):
                check_assets(release, directory, {"asset"})

    def test_wrong_draft_blocks_all_writes(self):
        sha, digest, checksum = "a" * 40, "sha256:" + "b" * 64, "c" * 64
        draft = {"tag_name": "v3.9.0", "target_commitish": "d" * 40, "prerelease": False,
                 "draft": True, "body": "\n".join(candidate_lines(sha, digest, "42", checksum))}
        env = {"GITHUB_SHA": sha, "GITHUB_RUN_ID": "42", "OCI_DIGEST": digest,
               "ASSET_CHECKSUM": checksum, "RUNNER_TEMP": "/tmp"}
        with patch.dict(os.environ, env), \
                patch("scripts.ci.publish_release.selected_version", return_value="3.9.0"), \
                patch("scripts.ci.publish_release.asset_checksums", return_value=checksum), \
                patch("scripts.ci.publish_release.require_fresh_main"), \
                patch("scripts.ci.publish_release.remote_digest", return_value=digest), \
                patch("scripts.ci.publish_release.release_for", return_value=draft), \
                patch("scripts.ci.publish_release.gh") as mutation:
            with self.assertRaises(ValueError):
                main()
            mutation.assert_not_called()
