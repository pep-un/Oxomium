from calendar import monthrange
from datetime import timedelta
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.urls import NoReverseMatch

from conformity.models import *

import random
from statistics import mean

# pylint: disable=no-member

class AttachmentModelLightTests(TestCase):
    """
    Very light sanity check for Attachment.
    We avoid strict content-type assertions to remain platform-agnostic.
    The stored filename may include a random suffix, so we only assert suffix.
    """
    def test_str_returns_filename_suffix(self):
        f = SimpleUploadedFile("hello.txt", b"hello world", content_type="text/plain")
        att = Attachment.objects.create(file=f)
        s = str(att)
        # Should at least end with ".txt"
        self.assertTrue(s.endswith(".txt"))
        # And must contain "hello" as the original base name
        self.assertIn("hello", s)


