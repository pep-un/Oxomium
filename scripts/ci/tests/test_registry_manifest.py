"""Mock registry responses; unknown transport states never allow a new build."""
import hashlib
import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts.ci.registry_manifest import remote_digest


class RegistryTests(unittest.TestCase):
    """Differentiate confirmed missing manifests from errors."""

    @patch("scripts.ci.registry_manifest.urlopen")
    def test_digest(self, request):
        body = b'{"schemaVersion":2}'
        digest = "sha256:" + hashlib.sha256(body).hexdigest()
        manifest = io.BytesIO(body)
        manifest.headers = {"Docker-Content-Digest": digest}
        request.side_effect = [io.BytesIO(b'{"token":"test-token"}'), manifest]
        self.assertEqual(remote_digest("pepun/oxomium", "3.9.0"), digest)

    @patch("scripts.ci.registry_manifest.urlopen")
    def test_missing_and_failed(self, request):
        for status, code, missing in ((404, "MANIFEST_UNKNOWN", True),
                                     (404, "NAME_UNKNOWN", False),
                                     (401, "UNAUTHORIZED", False),
                                     (429, "TOOMANYREQUESTS", False)):
            error = HTTPError("https://registry-1.docker.io", status, "test",
                              {}, io.BytesIO(json.dumps({"errors": [{"code": code}]}).encode()))
            request.side_effect = [io.BytesIO(b'{"token":"test-token"}'), error]
            if missing:
                self.assertIsNone(remote_digest("pepun/oxomium", "3.9.0"))
            else:
                with self.assertRaises(HTTPError):
                    remote_digest("pepun/oxomium", "3.9.0")
