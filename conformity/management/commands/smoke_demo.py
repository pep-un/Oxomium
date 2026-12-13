"""Check the initialized application using a local authenticated Django client."""
import os
import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test import Client
from django.urls import reverse


class Command(BaseCommand):
    help = 'Validate demo login, CSRF, readiness and main page without logging credentials.'

    def handle(self, *args, **options):
        if not settings.OXOMIUM_DEMO_INSTANCE:
            raise CommandError('Demo smoke test is disabled.')
        host = next((name for name in settings.ALLOWED_HOSTS
                     if name and not name.startswith(('.', '*'))), None)
        password = os.environ.get('DEMO_PASSWORD')
        if not host or not password:
            raise CommandError('Demo smoke test requires an explicit host and credentials.')
        client = Client(enforce_csrf_checks=True, HTTP_HOST=host)
        login_url = reverse('login')
        page = client.get(login_url, secure=True)
        token = re.search(rb'name="csrfmiddlewaretoken" value="([A-Za-z0-9]+)"',
                          page.content)
        if page.status_code != 200 or token is None:
            raise CommandError('Demo login page or CSRF token unavailable.')
        try:
            result = client.post(login_url, {
                'username': settings.DEMO_USERNAME, 'password': password,
                'csrfmiddlewaretoken': token.group(1).decode(),
            }, secure=True, HTTP_REFERER=f'https://{host}{login_url}')
            if result.status_code != 302 or '_auth_user_id' not in client.session:
                raise CommandError('Demo authentication failed.')
            if client.get(reverse('conformity:home'), secure=True).status_code != 200:
                raise CommandError('Demo home page unavailable.')
            health = client.get(reverse('demo_health'), secure=True)
            if health.status_code != 200 or health.content.decode() != settings.DEMO_IMAGE_REF:
                raise CommandError('Demo readiness check failed.')
        finally:
            client.logout()
        self.stdout.write(self.style.SUCCESS('Demo application smoke test passed.'))
