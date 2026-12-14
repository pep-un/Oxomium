from django.core.management import call_command
from django.test import TestCase

from conformity.models import Framework, Requirement


ISO_NAME = 'ISO 27001:2022 - Information security management systems'
ANNEX_NAME = 'ISO 27001:2022 - Annex A - Information security controls'
ISO_VERSION = '2022'


class ISO27001FixtureTests(TestCase):
    def test_clause_fixture_loads_without_annex_a(self):
        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml')
        framework = Framework.objects.get(name=ISO_NAME, version=ISO_VERSION)
        self.assertEqual(Requirement.objects.filter(framework=framework).count(), 31)
        self.assertTrue(Requirement.objects.filter(name='ISO27001:2022-4-1').exists())
        self.assertFalse(Framework.objects.filter(name=ANNEX_NAME).exists())

    def test_annex_fixture_loads_separately(self):
        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-annex-a.yaml')
        annex = Framework.objects.get(name=ANNEX_NAME, version=ISO_VERSION)
        self.assertEqual(
            Requirement.objects.filter(framework=annex, name__regex=r'^ISO27001A:2022-A-\d+-\d+$').count(),
            93,
        )
        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml')
        self.assertEqual(Framework.objects.count(), 2)
        self.assertEqual(Requirement.objects.filter(framework=annex).count(), 99)
        root = Requirement.objects.get(framework=annex, code='ISO27001A:2022')
        self.assertEqual(root.get_descendants().count(), 98)
        self.assertTrue(Requirement.objects.filter(name='ISO27001A:2022-A-5-1').exists())
        self.assertTrue(Requirement.objects.filter(name='ISO27001:2022-10-2').exists())

    def test_split_fixtures_preserve_existing_frameworks_and_tree_ids(self):
        framework = Framework.objects.create(pk=7000, name=ISO_NAME, version=ISO_VERSION, publish_by='ISO')
        root = Requirement.objects.create(
            pk=7001, framework=framework, code='ISO27001:2022',
            title='Information security management systems',
        )
        existing_framework = Framework.objects.create(pk=7002, name='Existing customer framework')
        existing_requirement = Requirement.objects.create(
            pk=7003, framework=existing_framework, code='OLD', title='Existing requirement',
        )
        original_tree_id = existing_requirement.tree_id
        for suffix in ('clauses', 'annex-a'):
            call_command('loaddata', f'conformity/fixtures/fixture-ISO-27001-2022-{suffix}.yaml')
        root.refresh_from_db()
        existing_requirement.refresh_from_db()
        self.assertEqual(root.pk, 7001)
        self.assertEqual(root.get_descendants().count(), 30)
        self.assertEqual(existing_requirement.tree_id, original_tree_id)
        self.assertEqual(Requirement.objects.filter(framework=framework).count(), 31)
