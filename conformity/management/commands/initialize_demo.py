"""Initialize a freshly migrated demo database without deleting any data."""
import os
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from conformity.demo import DEMO_READY_GROUP
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


FIXTURE_DIR = Path(__file__).resolve().parents[2] / 'fixtures'


class Command(BaseCommand):
    help = 'Initialize a clean, explicitly enabled demo instance.'
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('--check-config', action='store_true')

    def handle(self, *args, **options):
        if not settings.OXOMIUM_DEMO_INSTANCE:
            raise CommandError('Demo initialization is disabled.')
        if settings.DATABASES['default']['ENGINE'] != 'django.db.backends.sqlite3':
            raise CommandError('Demo initialization requires SQLite.')
        username = settings.DEMO_USERNAME
        password = os.environ.get('DEMO_PASSWORD', '')
        if not username or not password:
            raise CommandError('DEMO_USERNAME and DEMO_PASSWORD are required.')
        if not (FIXTURE_DIR / 'demo-data.yaml').is_file():
            raise CommandError('The released demo fixture is missing.')
        if not (FIXTURE_DIR / 'frameworks.yaml').is_file():
            raise CommandError('The released reference manifest is missing.')
        if not (FIXTURE_DIR / 'framework-tags.yaml').is_file():
            raise CommandError('The released framework tag catalog is missing.')
        if not (FIXTURE_DIR / 'framework-descriptions.yaml').is_file():
            raise CommandError('The released framework description catalog is missing.')
        if options['check_config']:
            return

        with transaction.atomic():
            users = get_user_model().objects
            if users.exists() or Group.objects.filter(name=DEMO_READY_GROUP).exists() or any(
                model._default_manager.exists()
                for model in apps.get_app_config('conformity').get_models()
            ):
                raise CommandError('Demo initialization requires an empty application database.')
            call_command('loadframeworks', verbosity=options['verbosity'])
            call_command('loaddata', str(FIXTURE_DIR / 'demo-data.yaml'),
                         verbosity=options['verbosity'])
            users.create_user(username=username, password=password,
                              is_staff=False, is_superuser=False)
            Group.objects.create(name=DEMO_READY_GROUP)
        self.stdout.write(self.style.SUCCESS('Demo initialization completed.'))
