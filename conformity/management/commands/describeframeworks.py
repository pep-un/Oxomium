"""Apply editorial framework descriptions without reloading requirements."""
from pathlib import Path

import yaml
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from conformity.models import Framework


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
        if not isinstance(descriptions, dict) or not descriptions or any(
            not isinstance(name, str) or not isinstance(description, str) or not description.strip()
            for name, description in descriptions.items()
        ):
            raise CommandError('Expected non-empty framework descriptions by name.')

        database = options['database']
        with transaction.atomic(using=database):
            count = sum(
                Framework.objects.using(database).filter(name=name, description='').update(
                    description=description,
                )
                for name, description in descriptions.items()
            )
        self.stdout.write(self.style.SUCCESS(f'Filled descriptions for {count} frameworks.'))
