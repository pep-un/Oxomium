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

class OrganizationModelTest(TestCase):
    def setUp(self):
        self.framework1 = Framework.objects.create(name="Framework 1", version=1, publish_by="Publisher 1")
        self.framework2 = Framework.objects.create(name="Framework 2", version=2, publish_by="Publisher 2")
        self.requirement1 = Requirement.objects.create(code='1', name='Test Requirement 1', framework=self.framework1)
        self.requirement2 = Requirement.objects.create(code='2000', name='Test Requirement 2', framework=self.framework2)
        self.requirement3 = Requirement.objects.create(code='2100', name='Test Requirement 2.1',
                                               framework=self.framework2, parent=self.requirement2)
        self.requirement4 = Requirement.objects.create(code='2110', name='Test Requirement 2.1.1',
                                               framework=self.framework2, parent=self.requirement3)
        self.requirement5 = Requirement.objects.create(code='2120', name='Test Requirement 2.1.2',
                                               framework=self.framework2, parent=self.requirement4)
        self.requirement6 = Requirement.objects.create(code='2200', name='Test Requirement 2.2',
                                               framework=self.framework2, parent=self.requirement2)
        self.organization = Organization.objects.create(name="Organization 1", administrative_id="Admin ID 1",
                                                        description="Organization 1 description")

    def test_str_representation(self):
        self.assertEqual(str(self.organization), "Organization 1")

    def test_natural_key(self):
        self.assertEqual(self.organization.natural_key(), ("Organization 1",))

    def test_get_absolute_url(self):
        self.assertEqual(self.organization.get_absolute_url(), '/organization/')

    def test_add_remove_conformity(self):
        # Add the frameworks to the organization
        self.organization.add_conformity(self.framework1)
        self.organization.add_conformity(self.framework2)

        # Check if the conformity is created for the frameworks
        conformities = Conformity.objects.filter(organization=self.organization)
        self.assertEqual(conformities.count(), 6)

        # Remove conformity for framework1
        self.organization.remove_conformity(self.framework2)
        conformities = Conformity.objects.filter(organization=self.organization)
        self.assertEqual(conformities.count(), 1)

    def test_get_framworks(self):
        self.organization.applicable_frameworks.add(self.framework1)
        self.organization.applicable_frameworks.add(self.framework2)
        frameworks = self.organization.get_frameworks()
        self.assertIn(self.framework1, frameworks)
        self.assertIn(self.framework2, frameworks)


