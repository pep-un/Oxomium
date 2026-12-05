from django.core.management import call_command
from django.test import TestCase

from conformity.models import (
    Action,
    Audit,
    Conformity,
    Control,
    ControlPoint,
    Finding,
    Framework,
    Organization,
    Requirement,
)


class DemoFixtureTests(TestCase):
    def test_demo_data_loads_on_an_empty_database(self):
        call_command('loaddata', 'conformity/fixtures/demo-data.yaml')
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

    def test_demo_data_preserves_existing_rows_without_primary_key_collisions(self):
        existing_framework = Framework.objects.create(
            pk=7000,
            name='Existing customer framework',
            publish_by='Existing customer',
        )
        existing_requirement = Requirement.objects.create(
            framework=existing_framework,
            code='OLD',
            title='Existing requirement',
        )
        existing_organization = Organization.objects.create(
            pk=7001,
            name='Existing customer organization',
        )

        call_command('loaddata', 'conformity/fixtures/demo-data.yaml')

        existing_framework.refresh_from_db()
        existing_organization.refresh_from_db()
        existing_requirement.refresh_from_db()
        self.assertEqual(existing_framework.name, 'Existing customer framework')
        self.assertEqual(existing_organization.name, 'Existing customer organization')
        demo_root = Requirement.objects.get(name='DEMO')
        self.assertNotEqual(demo_root.tree_id, existing_requirement.tree_id)
        self.assertEqual(Framework.objects.count(), 2)
        self.assertEqual(Organization.objects.count(), 4)
        self.assertEqual(ControlPoint.objects.filter(control__organization__name__contains='Demo').count(), 3)
