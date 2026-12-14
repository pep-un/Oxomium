from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from conformity.models import Framework
from conformity.resources import FrameworkResource


class FrameworkDescriptionFixtureTests(TestCase):
    def test_backfill_is_repeatable_and_preserves_existing_descriptions(self):
        framework = Framework.objects.create(name='ISO 27001:2022 - Information security management systems', version='2022')
        custom = Framework.objects.create(name='Guideline for a healthy IS', description='Local overview')
        unrelated = Framework.objects.create(name='Custom framework')
        for _ in range(2):
            call_command('describeframeworks', database='default', verbosity=0)
        framework.refresh_from_db()
        custom.refresh_from_db()
        unrelated.refresh_from_db()
        self.assertIn('information security management system', framework.description)
        self.assertEqual(custom.description, 'Local overview')
        self.assertEqual(unrelated.description, '')
        dataset = FrameworkResource().export(Framework.objects.filter(pk=framework.pk))
        self.assertIn('description', dataset.headers)
        self.assertEqual(dataset.dict[0]['description'], framework.description)

    def test_versioned_catalog_distinguishes_editions(self):
        older = Framework.objects.create(name='SOC 2 - Trust Services Criteria', version='2017')
        newer = Framework.objects.create(name=older.name, version='2022')
        unknown = Framework.objects.create(name=older.name, version='2099')

        call_command('describeframeworks', verbosity=0)

        older.refresh_from_db()
        newer.refresh_from_db()
        unknown.refresh_from_db()
        self.assertIn('2017 criteria', older.description)
        self.assertIn('2022 guidance', newer.description)
        self.assertEqual(unknown.description, '')

    def test_invalid_catalog_does_not_change_database(self):
        framework = Framework.objects.create(name='ISO 27001:2022 - Information security management systems', version='2022')
        with TemporaryDirectory() as directory:
            fixture = Path(directory) / 'descriptions.yaml'
            with patch('conformity.management.commands.describeframeworks.FIXTURE', fixture):
                with self.assertRaisesMessage(CommandError, 'Cannot load framework descriptions'):
                    call_command('describeframeworks')
                for source in ('[', '[]', '{}', 'ISO 27001: ""', 'ISO 27001: 42', '1: text'):
                    with self.subTest(source=source):
                        fixture.write_text(source, encoding='utf-8')
                        with self.assertRaises(CommandError):
                            call_command('describeframeworks')
        framework.refresh_from_db()
        self.assertEqual(framework.description, '')
