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

class FrameworkModelTest(TestCase):

    def setUp(self):
        self.framework = Framework.objects.create(name='Test Framework', version='1', publish_by='Test Publisher',
                                            type=Framework.Type.INTERNATIONAL)

    def test_description_is_optional_and_persisted(self):
        self.assertEqual(self.framework.description, '')
        self.framework.description = 'A risk-based approach for organizations.'
        self.framework.save()
        self.framework.refresh_from_db()
        self.assertEqual(self.framework.description, 'A risk-based approach for organizations.')

    def test_str_representation(self):
        """Test the string representation of the Framework model"""
        self.assertEqual(str(self.framework), 'Test Framework (1)')

    def test_natural_key(self):
        """Test the natural key of the Framework model"""
        self.assertEqual(self.framework.natural_key(), ('Test Framework', '1'))

    def test_get_by_natural_key_does_not_exist(self):
        with self.assertRaises(Framework.DoesNotExist):
            Framework.objects.get_by_natural_key("Non Existing Framework")

    def test_get_type(self):
        """Test the get_type method of the Framework model"""
        self.assertEqual(self.framework.get_type(), 'International Standard')

    def test_get_requirement(self):
        """Test the get_requirements method of the Framework model"""
        requirements = self.framework.get_requirements()
        self.assertEqual(list(requirements), [])

    def test_get_requirements_number(self):
        """Test the get_requirements_number method of the Framework model"""
        requirements_number = self.framework.get_requirements_number()
        self.assertEqual(requirements_number, 0)

    def test_get_root_requirement(self):
        """Test the get_root_requirement method of the Framework model"""
        root_requirement = self.framework.get_root_requirement()
        self.assertEqual(list(root_requirement), [])

    def test_get_first_requirements(self):
        """Test the get_first_requirements method of the Framework model"""
        first_requirements = self.framework.get_first_requirements()
        self.assertEqual(list(first_requirements), [])

    def test_unique_name_and_version(self):
        """Test that the name and version are unique together"""
        framework = Framework(name='Test Framework', version='1', publish_by='Test Publisher', type=Framework.Type.INTERNATIONAL)
        with self.assertRaises(IntegrityError):
            framework.save()

    def test_same_name_different_versions(self):
        second = Framework.objects.create(name=self.framework.name, version='1.1')
        self.assertEqual(second.natural_key(), ('Test Framework', '1.1'))
        self.assertEqual(Framework.objects.get_by_natural_key('Test Framework', '1'), self.framework)
        self.assertEqual(Framework.objects.get_by_natural_key('Test Framework', '1.1'), second)
        with self.assertRaises(Framework.MultipleObjectsReturned):
            Framework.objects.get_by_natural_key('Test Framework')

    def test_legacy_natural_key_for_unambiguous_name(self):
        self.assertEqual(Framework.objects.get_by_natural_key('Test Framework'), self.framework)

    def test_optional_source_url_is_persisted(self):
        self.assertEqual(self.framework.source_url, '')
        self.framework.source_url = 'https://example.org/publication'
        self.framework.save()
        self.framework.refresh_from_db()
        self.assertEqual(self.framework.source_url, 'https://example.org/publication')

    def test_default_version(self):
        """Test if the version field has a default value of the string 0"""
        framework = Framework.objects.create(
            name='Test Framework 2',
            publish_by='Test Publisher 2',
            type=Framework.Type.NATIONAL
        )
        self.assertEqual(framework.version, '0')

    def test_default_type(self):
        """Test if the type field has a default value of 'OTHER'"""
        framework = Framework.objects.create(
            name='Test Framework 3',
            version='1',
            publish_by='Test Publisher 3',
        )
        self.assertEqual(framework.type, Framework.Type.OTHER)


class FrameworkLanguageChoicesTests(TestCase):
    """Minimal sanity checks for Framework.Language.choices()"""
    def test_language_choices_shape(self):
        tuples = Framework.Language.choices()
        self.assertIsInstance(tuples, list)
        if tuples:
            code, label = tuples[0]
            self.assertIsInstance(code, str)
            self.assertLessEqual(len(code), 3)  # usually alpha-2, sometimes others
            self.assertIsInstance(label, str)

