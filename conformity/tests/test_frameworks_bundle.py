from pathlib import Path

import yaml
from django.core.management import call_command
from django.test import TestCase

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

        self.assertEqual(Framework.objects.count(), 37)
        self.assertEqual(Requirement.objects.count(), 6756)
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
                    if fixture_path.name.startswith('fixture-'):
                        fields = fixture_object['fields']
                        parent = fields.get('parent')
                        expected_name = f'{parent[0]}-{fields["code"]}' if parent else fields['code']
                        self.assertEqual(fields['name'], expected_name, msg=fixture_path.name)
                        self.assertNotRegex(
                            fields.get('title', ''),
                            r'(?i)^(recitals?\b|preamble\b|preambule\b|foreword\b)',
                            msg=fixture_path.name,
                        )
                    self.assertLessEqual(
                        len(fixture_object['fields']['code']),
                        32,
                        msg=f'{fixture_path.name} has an overlong requirement code',
                    )

        iso_framework = Framework.objects.get_by_natural_key('ISO 27001:2022 - Information security management systems', '2022')
        iso_root = Requirement.objects.get_by_natural_key('ISO27001:2022')
        self.assertEqual(iso_root.framework, iso_framework)
        self.assertEqual(iso_framework.version, '2022')
        self.assertEqual(iso_framework.type, Framework.Type.INTERNATIONAL)
        self.assertEqual(iso_root.get_descendants().count(), 30)
        self.assertTrue(Requirement.objects.get_by_natural_key('ISO27001:2022-4-1'))
        self.assertTrue(Requirement.objects.get_by_natural_key('ISO27001A:2022-A-5-1'))

        self.assertEqual(
            set(Framework.objects.filter(name='Cybersecurity Framework').values_list('version', flat=True)),
            {'1.1', '2.0'},
        )
        self.assertEqual(
            set(Framework.objects.filter(name='SOC 2 - Trust Services Criteria').values_list('version', flat=True)),
            {'2017', '2022'},
        )
        self.assertTrue(Framework.objects.filter(name='Payment Card Industry Data Security Standard (PCI DSS)', version='4.0.1').exists())

        itil_framework = Framework.objects.get(name='ITIL - Management Practices', version='4')
        self.assertEqual(itil_framework.version, '4')
        nis2_framework = Framework.objects.get(name='NIS2 - Directive', version='2022')
        self.assertEqual(nis2_framework.version, '2022')
        self.assertEqual(nis2_framework.type, Framework.Type.LAW)
        self.assertEqual(
            Framework.objects.get(name='Artificial Intelligence Act', version='2024').type,
            Framework.Type.LAW,
        )

    def test_bundle_preserves_existing_database_rows_and_separate_iso_trees(self):
        call_command(
            'loaddata',
            'conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml',
            verbosity=0,
        )
        existing_clause = Requirement.objects.get_by_natural_key('ISO27001:2022-4-1')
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
        original_existing_tree_id = existing_requirement.tree_id

        call_command('loadframeworks', verbosity=0)

        existing_framework.refresh_from_db()
        existing_requirement.refresh_from_db()
        existing_organization.refresh_from_db()
        existing_clause.refresh_from_db()
        iso_framework = Framework.objects.get_by_natural_key('ISO 27001:2022 - Information security management systems', '2022')
        iso_root = Requirement.objects.get_by_natural_key('ISO27001:2022')

        self.assertEqual(existing_framework.name, 'Existing customer framework')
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
        self.assertEqual(iso_root.get_descendants().count(), 30)
        self.assertEqual(Framework.objects.filter(name='ISO 27001:2022 - Information security management systems', version='2022').count(), 1)
        self.assertEqual(Requirement.objects.filter(framework=iso_framework).count(), 31)
        self.assertEqual(Framework.objects.count(), 38)
        self.assertEqual(Requirement.objects.count(), 6757)
        self.assertEqual(Organization.objects.count(), 1)
