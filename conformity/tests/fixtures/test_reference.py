from django.core.management import call_command
from django.test import TestCase

from conformity.models import Framework, Requirement


class ReferenceFixtureTests(TestCase):
    def test_legacy_reference_fixtures_load_with_current_models(self):
        for fixture in (
            'fixture-ANSSI-ghis.yaml',
            'fixture-NIST-cybersecurity-framework.yaml',
            'test-policy.yaml',
        ):
            call_command('loaddata', f'conformity/fixtures/{fixture}')

        self.assertEqual(Framework.objects.count(), 3)
        self.assertEqual(Requirement.objects.count(), 175)
        self.assertTrue(Requirement.objects.filter(name='GHIS-TRAIN-OPS').exists())
        self.assertTrue(Requirement.objects.filter(name='CSFLEG-ID-AM-1').exists())
        self.assertTrue(Requirement.objects.filter(name='TEST-A-1').exists())
