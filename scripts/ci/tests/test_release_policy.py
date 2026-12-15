"""Pure publication policy tests; no network or publication."""
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.ci.release_policy import (IMAGE, before_push, candidate_lines, check_version, ordered_tags,
                                       require_candidate, select_release)


class ReleasePolicyTests(unittest.TestCase):
    """Validate version tags and fail-closed retry identity."""

    def test_stable_and_beta_tags(self):
        stable = "\n".join(f"{IMAGE}:{tag}" for tag in ("latest", "3", "3.9", "3.9.0"))
        self.assertEqual(ordered_tags("3.9.0", stable), ["3.9.0", "3.9", "3", "latest"])
        self.assertEqual(ordered_tags("3.9.0-beta.3", f"{IMAGE}:3.9.0-beta.3"), ["3.9.0-beta.3"])
        with self.assertRaises(ValueError):
            ordered_tags("3.9.0-beta.3", f"{IMAGE}:latest")

    def test_conflicting_release(self):
        with self.assertRaises(ValueError):
            select_release([{"tag_name": "v3.9.0"}] * 2, "v3.9.0")

    def test_candidate_markers(self):
        sha, digest, checksum = "a" * 40, "sha256:" + "b" * 64, "c" * 64
        release = {"tag_name": "v3.9.0", "target_commitish": sha, "prerelease": False,
                   "body": "\n".join(candidate_lines(sha, digest, "42", checksum))}
        with patch.dict(os.environ, {"GITHUB_SHA": sha, "GITHUB_RUN_ID": "42"}):
            require_candidate(release, "v3.9.0", digest, checksum)
            with self.assertRaises(ValueError):
                require_candidate(release, "v3.9.0", digest, "d" * 64)
            release["target_commitish"] = "e" * 40
            with self.assertRaises(ValueError):
                require_candidate(release, "v3.9.0", digest, checksum)

    @patch("scripts.ci.release_policy.require_fresh_main")
    @patch("scripts.ci.release_policy.selected_version", return_value="3.9.0")
    @patch("scripts.ci.release_policy.tag_object", return_value=None)
    @patch("scripts.ci.release_policy.release_for", return_value=None)
    @patch("scripts.ci.release_policy.remote_digest")
    def test_registry_conflict(self, remote, _release, _tag, _version, _fresh):
        digest, checksum = "sha256:" + "a" * 64, "b" * 64
        remote.return_value = None
        self.assertIsNone(before_push("3.9.0", digest, checksum))
        remote.return_value = digest
        self.assertEqual(before_push("3.9.0", digest, checksum), digest)
        remote.return_value = "sha256:" + "c" * 64
        with self.assertRaises(ValueError):
            before_push("3.9.0", digest, checksum)

    @patch("scripts.ci.release_policy.remote_digest")
    @patch("scripts.ci.release_policy.require_fresh_main")
    @patch("scripts.ci.release_policy.release_for", return_value=None)
    @patch("scripts.ci.release_policy.tag_object")
    @patch("scripts.ci.release_policy.selected_version", return_value="3.9.0")
    def test_existing_version_and_partial_publication(self, _version, tag, _release, _fresh, remote):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "output"
            summary = Path(temporary) / "summary"
            env = {"GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary),
                   "GITHUB_SHA": "a" * 40}
            with patch.dict(os.environ, env):
                tag.return_value = {"type": "commit", "sha": "a" * 40}
                check_version()
                self.assertIn("publish=false", output.read_text(encoding="utf-8"))
                remote.assert_not_called()
                tag.return_value = None
                remote.return_value = "sha256:" + "b" * 64
                with self.assertRaisesRegex(ValueError, "Registry version already exists"):
                    check_version()
                remote.return_value = None
                check_version()
                self.assertIn("publish=true", output.read_text(encoding="utf-8"))
