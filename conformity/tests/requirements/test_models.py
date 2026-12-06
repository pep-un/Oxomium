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

class RequirementModelTest(TestCase):
    def setUp(self):
        framework = Framework.objects.create(name='test framework')
        self.requirement1 = Requirement.objects.create(code="m1", name='Requirement 1', framework=framework, title='Requirement 1 Title',
                                               description='Requirement 1 Description')
        self.requirement2 = Requirement.objects.create(code="m2", name='Requirement 2', framework=framework, title='Requirement 2 Title',
                                               description='Requirement 2 Description', parent=self.requirement1)
        self.requirement3 = Requirement.objects.create(code="m3", name='Requirement 3', framework=framework, title='Requirement 3 Title',
                                               description='Requirement 3 Description', parent=self.requirement1)

    def test_str(self):
        self.assertEqual(str(self.requirement1), 'm1: Requirement 1 Title')

    def test_get_by_natural_key(self):
        self.assertEqual(self.requirement1.natural_key(), ('m1',))

    def test_get_descendants(self):
        children = self.requirement1.get_descendants()
        self.assertEqual(len(children), 2)
        self.assertIn(self.requirement2, children)
        self.assertIn(self.requirement3, children)

    def test_requirement_without_framework(self):
        requirement = Requirement(name="Requirement without framework", title="Test requirement without framework")
        with self.assertRaises(Exception):
            requirement.save()


