from django.core.management import call_command
from django.test import TestCase

from conformity.models import Framework, Requirement


class ISO27001FixtureTests(TestCase):
    def test_iso27001_2022_fixture_loads_annex_a_controls(self):
        call_command('loaddata', 'conformity/fixtures/iso-27001.yaml')

        framework = Framework.objects.get(name='ISO 27001')
        self.assertEqual(framework.version, 2022)

        controls = Requirement.objects.filter(
            framework=framework,
            code__regex=r'^A\.\d+\.\d+$',
        )
        self.assertEqual(controls.count(), 93)
        self.assertTrue(controls.filter(code='A.5.1').exists())
        self.assertTrue(controls.filter(code='A.8.34').exists())
