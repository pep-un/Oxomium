from pathlib import Path

import yaml
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


FIXTURE_DIR = Path(__file__).resolve().parents[2] / 'fixtures'


class Command(BaseCommand):
    help = 'Load all bundled reference frameworks, descriptions and curated tags.'

    def add_arguments(self, parser):
        parser.add_argument('--database', default='default')

    def handle(self, *args, **options):
        manifest_path = FIXTURE_DIR / 'frameworks.yaml'
        try:
            manifest = yaml.safe_load(manifest_path.read_text(encoding='utf-8'))
        except OSError as exc:
            raise CommandError(f'Unable to read framework fixture manifest: {exc}') from exc
        except yaml.YAMLError as exc:
            raise CommandError(f'Invalid framework fixture manifest: {exc}') from exc

        fixture_names = manifest.get('frameworks') if isinstance(manifest, dict) else None
        if not isinstance(fixture_names, list) or not fixture_names:
            raise CommandError('The framework fixture manifest must contain a non-empty frameworks list.')
        if any(
            not isinstance(name, str)
            or Path(name).name != name
            or '\\' in name
            or not name.startswith('fixture-')
            or not name.endswith('.yaml')
            for name in fixture_names
        ):
            raise CommandError('Framework fixture entries must be fixture-*.yaml filenames.')
        if len(fixture_names) != len(set(fixture_names)):
            raise CommandError('The framework fixture manifest contains duplicate filenames.')

        fixture_paths = [FIXTURE_DIR / name for name in fixture_names]
        missing = [path.name for path in fixture_paths if not path.is_file()]
        if missing:
            raise CommandError(f'Missing framework fixture files: {", ".join(missing)}')

        with transaction.atomic(using=options['database']):
            call_command(
                'loaddata',
                *(str(path) for path in fixture_paths),
                database=options['database'],
                verbosity=options['verbosity'],
            )
            call_command('describeframeworks', database=options['database'],
                         verbosity=options['verbosity'])
            call_command('tagframeworks', database=options['database'],
                         verbosity=options['verbosity'])
