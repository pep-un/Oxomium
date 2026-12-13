"""Regression tests for the shared application version."""
from pathlib import Path
from tempfile import TemporaryDirectory

from django.template import Context, Template
from django.test import SimpleTestCase, override_settings

from conformity.context_processors import application_version


class ApplicationVersionTests(SimpleTestCase):
    def test_reads_current_version(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            with override_settings(BASE_DIR=base):
                (base / "VERSION").write_text("3.9.0-beta.3\n", encoding="utf-8")
                self.assertEqual(application_version(None), {"oxomium_version": "3.9.0-beta.3"})
                (base / "VERSION").write_text("3.9.0\n", encoding="utf-8")
                self.assertEqual(application_version(None), {"oxomium_version": "3.9.0"})

    def test_missing_or_unreadable_version(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            with override_settings(BASE_DIR=base):
                self.assertEqual(application_version(None), {"oxomium_version": ""})
                (base / "VERSION").write_bytes(b"\xff")
                self.assertEqual(application_version(None), {"oxomium_version": ""})

    def test_template_autoescapes_version(self):
        template = Template("{{ oxomium_version }}")
        self.assertEqual(template.render(Context({"oxomium_version": "<script>"})), "&lt;script&gt;")
