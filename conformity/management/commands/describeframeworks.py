"""Apply editorial framework descriptions without reloading requirements."""
from pathlib import Path

import yaml
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from conformity.models import Framework
from conformity.services.framework_catalog import catalog_entries, matching_frameworks


FIXTURE = Path(__file__).resolve().parents[2] / 'fixtures' / 'framework-descriptions.yaml'


class Command(BaseCommand):
    help = 'Fill missing descriptions for bundled reference frameworks.'

    def add_arguments(self, parser):
        parser.add_argument('--database', default='default')

    def handle(self, *args, **options):
        try:
            descriptions = yaml.safe_load(FIXTURE.read_text(encoding='utf-8'))
        except (OSError, yaml.YAMLError) as exc:
            raise CommandError(f'Cannot load framework descriptions: {exc}') from exc
        try:
            entries = catalog_entries(descriptions)
        except ValueError as exc:
            raise CommandError('Expected non-empty framework descriptions by name.') from exc
        if not entries or any(not isinstance(description, str) or not description.strip() for _, _, description in entries):
            raise CommandError('Expected non-empty framework descriptions by name.')

        database = options['database']
        with transaction.atomic(using=database):
            count = sum(
                matching_frameworks(Framework.objects.using(database), name, version).filter(description='').update(
                    description=description,
                )
                for name, version, description in entries
            )
        self.stdout.write(self.style.SUCCESS(f'Filled descriptions for {count} frameworks.'))
