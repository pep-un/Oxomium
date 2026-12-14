"""Load the curated framework-tag fixture without creating duplicate tags."""
from pathlib import Path

import yaml
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from taggit.models import Tag, TaggedItem
from conformity.models import Framework
from conformity.services.framework_catalog import catalog_entries, matching_frameworks

FIXTURE = Path(__file__).resolve().parents[2] / 'fixtures' / 'framework-tags.yaml'
# Publisher labels are redundant with Framework.publish_by, not thematic tags.
RETIRED_TAGS = {
    'european-union': 'European Union',
    'nist': 'NIST',
    'iso': 'ISO',
}


def remove_retired_framework_tags(database):
    """Remove obsolete framework associations, preserving tags used elsewhere."""
    content_type = ContentType.objects.db_manager(database).get_for_model(Framework)
    for slug, name in RETIRED_TAGS.items():
        tag = Tag.objects.using(database).filter(slug=slug, name=name).first()
        if tag is None:
            continue
        items = TaggedItem.objects.using(database).filter(tag_id=tag.pk)
        items.filter(content_type_id=content_type.pk).delete()
        if not items.exists():
            Tag.objects.using(database).filter(pk=tag.pk).delete()


class Command(BaseCommand):
    help = 'Assign curated tags and remove retired publisher tags from frameworks.'

    def add_arguments(self, parser):
        parser.add_argument('--database', default='default')

    def handle(self, *args, **options):
        try:
            data = yaml.safe_load(FIXTURE.read_text(encoding='utf-8'))
        except (OSError, yaml.YAMLError) as exc:
            raise CommandError(f'Cannot load tag fixture: {exc}') from exc
        if not isinstance(data, dict) or not isinstance(data.get('tags'), dict) or not isinstance(data.get('frameworks'), dict):
            raise CommandError('Expected tags and frameworks mappings.')
        labels, assignments = data['tags'], data['frameworks']
        if any(not isinstance(slug, str) or not isinstance(name, str) for slug, name in labels.items()):
            raise CommandError('Invalid tag catalog.')
        try:
            entries = catalog_entries(assignments)
        except ValueError as exc:
            raise CommandError('Framework references an unknown tag.') from exc
        if any(not isinstance(slugs, list) or any(not isinstance(slug, str) or slug not in labels for slug in slugs) for _, _, slugs in entries):
            raise CommandError('Framework references an unknown tag.')
        database = options['database']
        with transaction.atomic(using=database):
            remove_retired_framework_tags(database)
            tags = {}
            for slug, name in labels.items():
                tag, _ = Tag.objects.using(database).get_or_create(slug=slug, defaults={'name': name})
                tags[slug] = tag
            count = 0
            for name, version, slugs in entries:
                framework = matching_frameworks(Framework.objects.using(database), name, version).first()
                if framework is None:
                    continue  # Optional reference framework not loaded yet.
                framework.tags.add(*(tags[slug] for slug in slugs))
                count += 1
        self.stdout.write(self.style.SUCCESS(f'Assigned curated tags to {count} frameworks.'))
