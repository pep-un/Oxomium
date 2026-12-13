from django.core.management import call_command
from django.test import TestCase

from conformity.models import Framework, Requirement


class ISO27001FixtureTests(TestCase):
    def test_clause_fixture_loads_without_annex_a(self):
        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml')

        framework = Framework.objects.get(name='ISO 27001')
        self.assertEqual(framework.version, 2022)
        self.assertEqual(Requirement.objects.filter(framework=framework).count(), 31)
        self.assertTrue(Requirement.objects.filter(name='ISO27S22-4-1').exists())
        self.assertFalse(Requirement.objects.filter(name='ISO27S22-A-5-1').exists())

    def test_annex_fixture_loads_separately_and_merges_with_clauses(self):
        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-annex-a.yaml')

        framework = Framework.objects.get(name='ISO 27001')
        self.assertEqual(framework.version, 2022)
        self.assertEqual(
            Requirement.objects.filter(framework=framework, name__regex=r'^ISO27S22-A-\d+-\d+).count(),
            93,
        )

        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml')

        root = Requirement.objects.get(framework=framework, code='ISO27S22')
        self.assertEqual(Framework.objects.filter(name='ISO 27001').count(), 1)
        self.assertEqual(Requirement.objects.filter(framework=framework).count(), 129)
        self.assertEqual(root.get_descendants().count(), 128)
        self.assertTrue(Requirement.objects.filter(name='ISO27S22-A-5-1').exists())
        self.assertTrue(Requirement.objects.filter(name='ISO27S22-10-2').exists())

    def test_split_fixtures_preserve_existing_frameworks_and_tree_ids(self):
        framework = Framework.objects.create(
            pk=7000,
            name='ISO 27001',
            version=2022,
            publish_by='International Organization for Standardization',
        )
        root = Requirement.objects.create(
            pk=7001,
            framework=framework,
            code='ISO27S22',
            title='Information security management systems',
        )
        existing_framework = Framework.objects.create(
            pk=7002,
            name='Existing customer framework',
            publish_by='Existing customer',
        )
        existing_requirement = Requirement.objects.create(
            pk=7003,
            framework=existing_framework,
            code='OLD',
            title='Existing requirement',
        )
        original_tree_id = existing_requirement.tree_id

        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml')
        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-annex-a.yaml')

        framework.refresh_from_db()
        root.refresh_from_db()
        existing_framework.refresh_from_db()
        existing_requirement.refresh_from_db()
        self.assertEqual(framework.pk, 7000)
        self.assertEqual(root.pk, 7001)
        self.assertEqual(root.get_descendants().count(), 128)
        self.assertEqual(existing_framework.name, 'Existing customer framework')
        self.assertEqual(existing_requirement.name, 'OLD')
        self.assertEqual(existing_requirement.tree_id, original_tree_id)
        self.assertEqual(Requirement.objects.filter(framework=framework).count(), 129)
).count(),
            93,
        )

        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml')

        root = Requirement.objects.get(framework=framework, code='ISO27S22')
        self.assertEqual(Framework.objects.filter(name='ISO 27001').count(), 1)
        self.assertEqual(Requirement.objects.filter(framework=framework).count(), 129)
        self.assertEqual(root.get_descendants().count(), 128)
        self.assertTrue(Requirement.objects.filter(name='ISO27S22-A-5-1').exists())
        self.assertTrue(Requirement.objects.filter(code='10.2').exists())

    def test_split_fixtures_preserve_existing_frameworks_and_tree_ids(self):
        framework = Framework.objects.create(
            pk=7000,
            name='ISO 27001',
            version=2022,
            publish_by='International Organization for Standardization',
        )
        root = Requirement.objects.create(
            pk=7001,
            framework=framework,
            code='ISO27S22',
            title='Information security management systems',
        )
        existing_framework = Framework.objects.create(
            pk=7002,
            name='Existing customer framework',
            publish_by='Existing customer',
        )
        existing_requirement = Requirement.objects.create(
            pk=7003,
            framework=existing_framework,
            code='OLD',
            title='Existing requirement',
        )
        original_tree_id = existing_requirement.tree_id

        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml')
        call_command('loaddata', 'conformity/fixtures/fixture-ISO-27001-2022-annex-a.yaml')

        framework.refresh_from_db()
        root.refresh_from_db()
        existing_framework.refresh_from_db()
        existing_requirement.refresh_from_db()
        self.assertEqual(framework.pk, 7000)
        self.assertEqual(root.pk, 7001)
        self.assertEqual(root.get_descendants().count(), 128)
        self.assertEqual(existing_framework.name, 'Existing customer framework')
        self.assertEqual(existing_requirement.name, 'OLD')
        self.assertEqual(existing_requirement.tree_id, original_tree_id)
        self.assertEqual(Requirement.objects.filter(framework=framework).count(), 129)
