"""Regression tests for the curated framework tag catalog."""
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from taggit.models import Tag

from conformity.admin import FrameworkAdminForm
from conformity.filterset import FrameworkFilter
from conformity.models import Framework


class FrameworkTagCatalogTests(TestCase):
    def test_curated_import_preserves_custom_tags_and_is_idempotent(self):
        framework = Framework.objects.create(name='Guideline for a healthy IS')
        custom = Framework.objects.create(name='Customer framework')
        framework.tags.add('Customer-specific')
        output = StringIO()

        for _ in range(2):
            call_command('tagframeworks', database='default', stdout=output)

        self.assertEqual(
            set(framework.tags.names()), {'Cybersecurity', 'Customer-specific'},
        )
        self.assertFalse(custom.tags.exists())
        self.assertEqual(Tag.objects.count(), 8)
        self.assertEqual(Tag.objects.filter(slug='cybersecurity').count(), 1)
        self.assertEqual(output.getvalue().count('Assigned curated tags to 1 frameworks.'), 2)

    def test_versioned_catalog_targets_exact_edition(self):
        first = Framework.objects.create(name='Cybersecurity Framework', version='1.1')
        second = Framework.objects.create(name=first.name, version='2.0')
        unknown = Framework.objects.create(name=first.name, version='2099')

        call_command('tagframeworks', verbosity=0)

        self.assertEqual(set(first.tags.names()), {'Cybersecurity'})
        self.assertEqual(set(second.tags.names()), {'Cybersecurity'})
        self.assertFalse(unknown.tags.exists())

    def test_retired_publisher_tags_removed_without_affecting_other_tags(self):
        framework = Framework.objects.create(name='Cybersecurity Framework', version='2.0',
                                             publish_by='NIST')
        custom = Framework.objects.create(name='Custom framework')
        framework.tags.add('NIST', 'ISO', 'European Union', 'Customer-specific')
        custom.tags.add('ISO', 'Custom topic')

        for _ in range(2):
            call_command('tagframeworks', verbosity=0)

        self.assertEqual(set(framework.tags.names()), {'Cybersecurity', 'Customer-specific'})
        self.assertEqual(set(custom.tags.names()), {'Custom topic'})
        self.assertFalse(Tag.objects.filter(slug__in=['nist', 'iso', 'european-union']).exists())
        framework.refresh_from_db()
        self.assertEqual(framework.publish_by, 'NIST')

    def test_invalid_fixtures_are_rejected_without_writes(self):
        cases = (
            ('[', 'Cannot load tag fixture'),
            ('[]', 'Expected tags and frameworks mappings'),
            ('tags: []\nframeworks: {}', 'Expected tags and frameworks mappings'),
            ('tags: {}\nframeworks: []', 'Expected tags and frameworks mappings'),
            ('tags: {1: Privacy}\nframeworks: {}', 'Invalid tag catalog'),
            ('tags: {privacy: 1}\nframeworks: {}', 'Invalid tag catalog'),
            ('tags: {privacy: Privacy}\nframeworks: {1: [privacy]}',
             'Framework references an unknown tag'),
            ('tags: {privacy: Privacy}\nframeworks: {Example: privacy}',
             'Framework references an unknown tag'),
            ('tags: {privacy: Privacy}\nframeworks: {Example: [unknown]}',
             'Framework references an unknown tag'),
        )
        with TemporaryDirectory() as directory:
            fixture = Path(directory) / 'tags.yaml'
            with patch('conformity.management.commands.tagframeworks.FIXTURE', fixture):
                with self.assertRaisesMessage(CommandError, 'Cannot load tag fixture'):
                    call_command('tagframeworks')
                for source, message in cases:
                    with self.subTest(source=source):
                        fixture.write_text(source, encoding='utf-8')
                        with self.assertRaisesMessage(CommandError, message):
                            call_command('tagframeworks')
                        self.assertFalse(Tag.objects.exists())


class FrameworkTagFilterTests(TestCase):
    def test_multiple_tags_return_distinct_matching_frameworks(self):
        privacy = Tag.objects.create(name='Privacy')
        security = Tag.objects.create(name='Cybersecurity')
        both = Framework.objects.create(name='Both')
        only_privacy = Framework.objects.create(name='Privacy only')
        neither = Framework.objects.create(name='Neither')
        both.tags.add(privacy, security)
        only_privacy.tags.add(privacy)

        filterset = FrameworkFilter(data={'tags': [privacy.pk, security.pk]})
        self.assertTrue(filterset.is_valid(), filterset.errors)
        self.assertCountEqual(filterset.qs, [both, only_privacy])
        self.assertNotIn(neither, filterset.qs)

    def test_admin_tag_field_uses_existing_catalog(self):
        privacy = Tag.objects.create(name='Privacy')
        form = FrameworkAdminForm()
        self.assertFalse(form.fields['tags'].required)
        self.assertIn(privacy, form.fields['tags'].queryset)
        self.assertFalse(form.fields['tags'].clean([]))
        self.assertEqual(list(form.fields['tags'].clean([privacy.pk])), [privacy])
