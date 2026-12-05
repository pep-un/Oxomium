from pathlib import Path
from tempfile import TemporaryDirectory

import yaml
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from conformity.models import Framework, Requirement


class CisoLibraryFixtureCommandTests(TestCase):
    def test_selected_library_becomes_a_repeatable_natural_key_fixture(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_dir = root / 'libraries'
            output_dir = root / 'generated'
            source_dir.mkdir()
            (source_dir / 'gdpr.yaml').write_text(
                """\
urn: urn:library:gdpr-test
ref_id: GDPR-TEST
name: GDPR Test Framework
description: Framework description
copyright: Example source notice
version: 3
locale: en
provider: Example Authority
objects:
  - urn: urn:library:gdpr-test
    ref_id: GDPR-TEST
    name: GDPR Test Framework
    description: Root requirement description
    requirement_nodes:
      - urn: urn:requirement:article-001
        ref_id: ARTICLE-001
        name: First Article
        description: Article description
        requirement_nodes:
          - urn: urn:requirement:article-001-section-01
            ref_id: ARTICLE-001-SECTION-01
            name: First Section
            description: Section description
      - urn: urn:requirement:orphan
        ref_id: ORPHAN-001
        name: Source node with missing parent
        parent_urn: urn:missing:parent
""",
                encoding='utf-8',
            )
            (source_dir / 'mapping-gdpr.yaml').write_text('not a framework', encoding='utf-8')
            (source_dir / 'preset-gdpr.yaml').write_text('not a framework', encoding='utf-8')

            existing_framework = Framework.objects.create(
                pk=7000,
                name='Existing customer framework',
                publish_by='Existing customer',
            )
            existing_requirement = Requirement.objects.create(
                pk=7001,
                framework=existing_framework,
                code='EXISTING',
                title='Existing requirement',
            )
            original_tree_id = existing_requirement.tree_id

            call_command(
                'ciso_library_fixtures',
                source_dir=str(source_dir),
                output_dir=str(output_dir),
                families=['gdpr'],
            )

            fixture_path = output_dir / 'gdpr.yaml'
            self.assertEqual(sorted(path.name for path in output_dir.iterdir()), ['gdpr.yaml'])
            fixture = yaml.safe_load(fixture_path.read_text(encoding='utf-8'))
            self.assertTrue(all('pk' not in item for item in fixture))
            self.assertIn('# Source copyright: Example source notice', fixture_path.read_text())
            self.assertIn(
                '# Unresolved source parent attached to framework root: urn:missing:parent',
                fixture_path.read_text(),
            )

            call_command('loaddata', str(fixture_path))
            call_command('loaddata', str(fixture_path))

            framework = Framework.objects.get(name='GDPR Test Framework')
            root_requirement = Requirement.objects.get(
                framework=framework,
                parent__isnull=True,
            )
            article = Requirement.objects.get(framework=framework, code='ARTICLE-001')
            section = Requirement.objects.get(
                framework=framework,
                code='ARTICLE-001-SECTION-01',
            )
            orphan = Requirement.objects.get(framework=framework, code='ORPHAN-001')
            existing_framework.refresh_from_db()
            existing_requirement.refresh_from_db()

            self.assertEqual(framework.version, 3)
            self.assertEqual(framework.publish_by, 'Example Authority')
            self.assertEqual(Requirement.objects.filter(framework=framework).count(), 4)
            self.assertEqual(root_requirement.get_descendants().count(), 3)
            self.assertEqual(root_requirement.code[:5], 'CISO-')
            self.assertEqual(article.parent_id, root_requirement.pk)
            self.assertEqual(section.parent_id, article.pk)
            self.assertEqual(orphan.parent_id, root_requirement.pk)
            self.assertEqual(existing_framework.name, 'Existing customer framework')
            self.assertEqual(existing_requirement.name, 'EXISTING')
            self.assertEqual(existing_requirement.tree_id, original_tree_id)

    def test_outputs_are_not_overwritten_without_force(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_dir = root / 'libraries'
            output_dir = root / 'generated'
            source_dir.mkdir()
            output_dir.mkdir()
            (source_dir / 'gdpr.yaml').write_text(
                """\
ref_id: GDPR
name: GDPR Fixture
version: 1
locale: en
provider: Example
objects: []
""",
                encoding='utf-8',
            )
            output_path = output_dir / 'gdpr.yaml'
            output_path.write_text('keep existing output', encoding='utf-8')

            with self.assertRaisesMessage(CommandError, 'use --force to replace them'):
                call_command(
                    'ciso_library_fixtures',
                    source_dir=str(source_dir),
                    output_dir=str(output_dir),
                    families=['gdpr'],
                )

            self.assertEqual(output_path.read_text(encoding='utf-8'), 'keep existing output')

    def test_preset_files_are_excluded_even_when_their_name_starts_with_a_family(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_dir = root / 'libraries'
            output_dir = root / 'generated'
            source_dir.mkdir()
            source = """\
ref_id: NIST-TEST
name: NIST Test Framework
version: 1
locale: en
provider: Example
objects: []
"""
            (source_dir / 'nist-csf.yaml').write_text(source, encoding='utf-8')
            (source_dir / 'nist-csf-20-preset.yaml').write_text(
                'not a framework',
                encoding='utf-8',
            )

            call_command(
                'ciso_library_fixtures',
                source_dir=str(source_dir),
                output_dir=str(output_dir),
                families=['nist'],
            )

            self.assertEqual(sorted(path.name for path in output_dir.iterdir()), ['nist-csf.yaml'])
