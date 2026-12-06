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

class ActionLifecycleTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Org A")

    def test_action_basic_helpers_and_save_side_effects(self):
        a = Action.objects.create(title="T", organization=self.org, status=Action.Status.ANALYSING)
        self.assertTrue(a.is_in_progress())
        self.assertFalse(a.is_completed())
        # saving with ENDED should flip active False
        a.status = Action.Status.ENDED
        a.save()
        self.assertFalse(a.active)
        # and __str__ should include organization and title
        s = str(a)
        self.assertIn("T", s)