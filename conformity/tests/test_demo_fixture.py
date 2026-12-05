from django.core.management import call_command
from django.test import TestCase

from conformity.models import Action, Audit, Conformity, Control, ControlPoint, Finding, Framework, Organization


class DemoFixtureTests(TestCase):
    def test_demo_fixture_loads_independently_with_related_sample_data(self):
        call_command('loaddata', 'conformity/fixtures/demo-data.yaml')

        self.assertEqual(Framework.objects.filter(name='Oxomium Demonstration Security Framework').count(), 1)
        self.assertEqual(Organization.objects.count(), 3)
        self.assertEqual(Conformity.objects.count(), 15)
        self.assertEqual(Audit.objects.count(), 2)
        self.assertEqual(Finding.objects.count(), 3)
        self.assertEqual(Action.objects.count(), 2)
        self.assertEqual(Control.objects.count(), 2)
        self.assertEqual(ControlPoint.objects.count(), 3)

        finding = Finding.objects.get(name='Incomplete access recertification')
        action = Action.objects.get(title='Complete quarterly privileged-access recertification')
        self.assertIn(finding, action.associated_findings.all())
