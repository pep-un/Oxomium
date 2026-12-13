"""Load the curated framework-tag fixture without creating duplicate tags."""
from pathlib import Path

import yaml
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from taggit.models import Tag
from conformity.models import Framework

FIXTURE = Path(__file__).resolve().parents[2] / 'fixtures' / 'framework-tags.yaml'


class Command(BaseCommand):
    help = 'Create curated tags and assign them to known reference frameworks.'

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
        if any(not isinstance(name, str) or not isinstance(slugs, list) or any(slug not in labels for slug in slugs) for name, slugs in assignments.items()):
            raise CommandError('Framework references an unknown tag.')
        database = options['database']
        with transaction.atomic(using=database):
            tags = {}
            for slug, name in labels.items():
                tag, _ = Tag.objects.using(database).get_or_create(slug=slug, defaults={'name': name})
                tags[slug] = tag
            count = 0
            for name, slugs in assignments.items():
                framework = Framework.objects.using(database).filter(name=name).first()
                if framework is None:
                    continue  # Optional reference framework not loaded yet.
                framework.tags.add(*(tags[slug] for slug in slugs))
                count += 1
        self.stdout.write(self.style.SUCCESS(f'Assigned curated tags to {count} frameworks.'))
