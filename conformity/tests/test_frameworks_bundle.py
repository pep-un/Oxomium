from pathlib import Path
from unittest.mock import patch

import yaml
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from taggit.models import Tag

from conformity.models import Conformity, Framework, Organization, Requirement


class FrameworksBundleFixtureTests(TestCase):
    def test_bundle_loads_reference_frameworks_on_an_empty_database(self):
        fixture_dir = Path(__file__).resolve().parents[1] / 'fixtures'
        manifest = yaml.safe_load((fixture_dir / 'frameworks.yaml').read_text(encoding='utf-8'))
        self.assertCountEqual(
            manifest['frameworks'],
            [path.name for path in fixture_dir.glob('fixture-*.yaml')],
        )

        call_command('loadframeworks', verbosity=0)

        self.assertEqual(Framework.objects.count(), 38)
        catalog = yaml.safe_load((fixture_dir / 'framework-tags.yaml').read_text(encoding='utf-8'))
        self.assertEqual(Tag.objects.count(), len(catalog['tags']))
        self.assertEqual(set(Framework.objects.values_list('name', flat=True)), set(catalog['frameworks']))
        descriptions = yaml.safe_load((fixture_dir / 'framework-descriptions.yaml').read_text(encoding='utf-8'))
        self.assertEqual(set(descriptions), set(catalog['frameworks']))
        for framework in Framework.objects.prefetch_related('tags'):
            self.assertEqual(framework.description, descriptions[framework.name])
            self.assertTrue(framework.description.strip())
            self.assertEqual({tag.slug for tag in framework.tags.all()},
                             set(catalog['frameworks'][framework.name]), framework.name)
        self.assertEqual(Requirement.objects.count(), 8280)
        self.assertFalse(Requirement.objects.filter(code__iregex=r'^node[0-9]+
        self.assertFalse(Requirement.objects.filter(framework__name='EU Artificial Intelligence Act (AI Act)', title__startswith='Recital ').exists())
        self.assertFalse(Requirement.objects.filter(framework__name='EU Artificial Intelligence Act (AI Act)', title='Preambule').exists())
        article = Requirement.objects.get(name='CERD-art12')
        self.assertEqual(article.title, 'Risk assessment by critical entities')
        self.assertEqual(article.description, '')
        self.assertTrue(Requirement.objects.filter(name='CERD-art12-2-sp2').exists())
        self.assertTrue(Requirement.objects.filter(name='NIS2-art21-2-a').exists())
        self.assertEqual(Organization.objects.count(), 0)
        self.assertEqual(Conformity.objects.count(), 0)
        self.assertFalse(Framework.objects.filter(name='Oxomium Demonstration Security Framework').exists())

        for root in Requirement.objects.filter(parent__isnull=True):
            self.assertEqual(root.lft, 1)
            self.assertEqual(root.get_descendant_count(), root.get_descendants().count())

        for fixture_path in fixture_dir.glob('*.yaml'):
            fixture_data = yaml.safe_load(fixture_path.read_text(encoding='utf-8'))
            if not isinstance(fixture_data, list):
                continue
            for fixture_object in fixture_data:
                if fixture_object.get('model') == 'conformity.requirement':
                    self.assertLessEqual(
                        len(fixture_object['fields']['code']),
                        10,
                        msg=f'{fixture_path.name} has an overlong requirement code',
                    )

        iso_framework = Framework.objects.get_by_natural_key('ISO 27001')
        iso_root = Requirement.objects.get_by_natural_key('ISO27001')
        self.assertEqual(iso_root.framework, iso_framework)
        self.assertEqual(iso_framework.version, 2022)
        self.assertEqual(iso_framework.type, Framework.Type.INTERNATIONAL)
        self.assertEqual(iso_root.get_descendants().count(), 128)
        self.assertTrue(Requirement.objects.get_by_natural_key('ISO27001-4-1'))
        self.assertTrue(Requirement.objects.get_by_natural_key('ISO27001-ANXA-A.5-1'))

        itil_framework = Framework.objects.get(name='ITIL 4 Management Practices')
        self.assertEqual(itil_framework.version, 4)
        nis2_framework = Framework.objects.get(name='NIS 2 directive requirements')
        self.assertEqual(nis2_framework.version, 2)
        self.assertEqual(nis2_framework.type, Framework.Type.LAW)
        self.assertEqual(
            Framework.objects.get(name='EU Artificial Intelligence Act (AI Act)').type,
            Framework.Type.LAW,
        )

    def test_bundle_preserves_existing_database_rows_and_merges_iso_trees(self):
        call_command(
            'loaddata',
            'conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml',
            verbosity=0,
        )
        existing_clause = Requirement.objects.get_by_natural_key('ISO27001-4-1')
        original_clause_tree = (
            existing_clause.pk,
            existing_clause.level,
            existing_clause.lft,
            existing_clause.rght,
            existing_clause.tree_id,
        )
        existing_framework = Framework.objects.create(
            pk=7000,
            name='Existing customer framework',
            publish_by='Existing customer',
        )
        existing_requirement = Requirement.objects.create(
            pk=7001,
            framework=existing_framework,
            code='OLD',
            title='Existing requirement',
        )
        existing_organization = Organization.objects.create(
            pk=7002,
            name='Existing customer organization',
        )
        existing_framework.tags.add('Customer-specific')
        Framework.objects.get(name='ISO 27001').tags.add('Local ISO tag')
        original_existing_tree_id = existing_requirement.tree_id

        call_command('loadframeworks', verbosity=0)

        existing_framework.refresh_from_db()
        existing_requirement.refresh_from_db()
        existing_organization.refresh_from_db()
        existing_clause.refresh_from_db()
        iso_framework = Framework.objects.get_by_natural_key('ISO 27001')
        iso_root = Requirement.objects.get_by_natural_key('ISO27001')

        self.assertEqual(existing_framework.name, 'Existing customer framework')
        self.assertEqual(set(existing_framework.tags.names()), {'Customer-specific'})
        self.assertEqual(set(iso_framework.tags.names()), {'ISO', 'Cybersecurity', 'Local ISO tag'})
        self.assertEqual(existing_requirement.name, 'OLD')
        self.assertEqual(existing_requirement.tree_id, original_existing_tree_id)
        self.assertEqual(existing_organization.name, 'Existing customer organization')
        self.assertEqual(
            (
                existing_clause.pk,
                existing_clause.level,
                existing_clause.lft,
                existing_clause.rght,
                existing_clause.tree_id,
            ),
            original_clause_tree,
        )
        self.assertEqual(iso_root.get_descendants().count(), 128)
        self.assertEqual(Framework.objects.filter(name='ISO 27001').count(), 1)
        self.assertEqual(Requirement.objects.filter(framework=iso_framework).count(), 129)
        self.assertEqual(Framework.objects.count(), 39)
        self.assertEqual(Requirement.objects.count(), 8281)
        self.assertEqual(Organization.objects.count(), 1)

    def test_tag_failure_rolls_back_framework_import(self):
        def loader(command, *args, **kwargs):
            if command == 'loaddata':
                Framework.objects.create(name='Partial framework')
            elif command == 'tagframeworks':
                raise CommandError('tag import failed')

        with patch('conformity.management.commands.loadframeworks.call_command', side_effect=loader):
            with self.assertRaisesMessage(CommandError, 'tag import failed'):
                call_command('loadframeworks', verbosity=0)
        self.assertFalse(Framework.objects.exists())
).exists())
        self.assertTrue(Requirement.objects.filter(name='CRAA-1-1-1').exists())
        self.assertTrue(Requirement.objects.filter(name='ISO42001-4-1').exists())
        self.assertTrue(Requirement.objects.filter(name='ISO42001', parent__isnull=True).exists())
        self.assertFalse(Requirement.objects.filter(framework__name='EU Artificial Intelligence Act (AI Act)', title__startswith='Recital ').exists())
        self.assertFalse(Requirement.objects.filter(framework__name='EU Artificial Intelligence Act (AI Act)', title='Preambule').exists())
        article = Requirement.objects.get(name='CERD-art12')
        self.assertEqual(article.title, 'Risk assessment by critical entities')
        self.assertEqual(article.description, '')
        self.assertTrue(Requirement.objects.filter(name='CERD-art12-2-sp2').exists())
        self.assertTrue(Requirement.objects.filter(name='NIS2-art21-2-a').exists())
        self.assertEqual(Organization.objects.count(), 0)
        self.assertEqual(Conformity.objects.count(), 0)
        self.assertFalse(Framework.objects.filter(name='Oxomium Demonstration Security Framework').exists())

        for root in Requirement.objects.filter(parent__isnull=True):
            self.assertEqual(root.lft, 1)
            self.assertEqual(root.get_descendant_count(), root.get_descendants().count())

        for fixture_path in fixture_dir.glob('*.yaml'):
            fixture_data = yaml.safe_load(fixture_path.read_text(encoding='utf-8'))
            if not isinstance(fixture_data, list):
                continue
            for fixture_object in fixture_data:
                if fixture_object.get('model') == 'conformity.requirement':
                    self.assertLessEqual(
                        len(fixture_object['fields']['code']),
                        10,
                        msg=f'{fixture_path.name} has an overlong requirement code',
                    )

        iso_framework = Framework.objects.get_by_natural_key('ISO 27001')
        iso_root = Requirement.objects.get_by_natural_key('ISO27001')
        self.assertEqual(iso_root.framework, iso_framework)
        self.assertEqual(iso_framework.version, 2022)
        self.assertEqual(iso_framework.type, Framework.Type.INTERNATIONAL)
        self.assertEqual(iso_root.get_descendants().count(), 128)
        self.assertTrue(Requirement.objects.get_by_natural_key('ISO27001-4-1'))
        self.assertTrue(Requirement.objects.get_by_natural_key('ISO27001-ANXA-A.5-1'))

        itil_framework = Framework.objects.get(name='ITIL 4 Management Practices')
        self.assertEqual(itil_framework.version, 4)
        nis2_framework = Framework.objects.get(name='NIS 2 directive requirements')
        self.assertEqual(nis2_framework.version, 2)
        self.assertEqual(nis2_framework.type, Framework.Type.LAW)
        self.assertEqual(
            Framework.objects.get(name='EU Artificial Intelligence Act (AI Act)').type,
            Framework.Type.LAW,
        )

    def test_bundle_preserves_existing_database_rows_and_merges_iso_trees(self):
        call_command(
            'loaddata',
            'conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml',
            verbosity=0,
        )
        existing_clause = Requirement.objects.get_by_natural_key('ISO27001-4-1')
        original_clause_tree = (
            existing_clause.pk,
            existing_clause.level,
            existing_clause.lft,
            existing_clause.rght,
            existing_clause.tree_id,
        )
        existing_framework = Framework.objects.create(
            pk=7000,
            name='Existing customer framework',
            publish_by='Existing customer',
        )
        existing_requirement = Requirement.objects.create(
            pk=7001,
            framework=existing_framework,
            code='OLD',
            title='Existing requirement',
        )
        existing_organization = Organization.objects.create(
            pk=7002,
            name='Existing customer organization',
        )
        existing_framework.tags.add('Customer-specific')
        Framework.objects.get(name='ISO 27001').tags.add('Local ISO tag')
        original_existing_tree_id = existing_requirement.tree_id

        call_command('loadframeworks', verbosity=0)

        existing_framework.refresh_from_db()
        existing_requirement.refresh_from_db()
        existing_organization.refresh_from_db()
        existing_clause.refresh_from_db()
        iso_framework = Framework.objects.get_by_natural_key('ISO 27001')
        iso_root = Requirement.objects.get_by_natural_key('ISO27001')

        self.assertEqual(existing_framework.name, 'Existing customer framework')
        self.assertEqual(set(existing_framework.tags.names()), {'Customer-specific'})
        self.assertEqual(set(iso_framework.tags.names()), {'ISO', 'Cybersecurity', 'Local ISO tag'})
        self.assertEqual(existing_requirement.name, 'OLD')
        self.assertEqual(existing_requirement.tree_id, original_existing_tree_id)
        self.assertEqual(existing_organization.name, 'Existing customer organization')
        self.assertEqual(
            (
                existing_clause.pk,
                existing_clause.level,
                existing_clause.lft,
                existing_clause.rght,
                existing_clause.tree_id,
            ),
            original_clause_tree,
        )
        self.assertEqual(iso_root.get_descendants().count(), 128)
        self.assertEqual(Framework.objects.filter(name='ISO 27001').count(), 1)
        self.assertEqual(Requirement.objects.filter(framework=iso_framework).count(), 129)
        self.assertEqual(Framework.objects.count(), 39)
        self.assertEqual(Requirement.objects.count(), 8281)
        self.assertEqual(Organization.objects.count(), 1)

    def test_tag_failure_rolls_back_framework_import(self):
        def loader(command, *args, **kwargs):
            if command == 'loaddata':
                Framework.objects.create(name='Partial framework')
            elif command == 'tagframeworks':
                raise CommandError('tag import failed')

        with patch('conformity.management.commands.loadframeworks.call_command', side_effect=loader):
            with self.assertRaisesMessage(CommandError, 'tag import failed'):
                call_command('loadframeworks', verbosity=0)
        self.assertFalse(Framework.objects.exists())
