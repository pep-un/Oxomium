"""Regression tests for the demo-specific initialization and UI contract."""
import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, TestCase, override_settings
from django.db import DatabaseError
from django.urls import resolve, reverse

from conformity.demo import DEMO_READY_GROUP, DemoAccountMiddleware
from conformity.models import Framework, Organization, Requirement


DEMO_IMAGE = 'docker.io/pepun/oxomium@sha256:' + 'a' * 64


@override_settings(OXOMIUM_DEMO_INSTANCE=True, DEMO_USERNAME='demo',
                   DEMO_IMAGE_REF=DEMO_IMAGE, ALLOWED_HOSTS=['testserver'])
class DemoInitializationTests(TestCase):
    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    def test_preflight_has_no_side_effects(self):
        call_command('initialize_demo', check_config=True, verbosity=0)
        self.assertFalse(Framework.objects.exists())
        self.assertFalse(get_user_model().objects.exists())

    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    def test_initialization_loads_existing_fixtures_and_standard_account(self):
        call_command('initialize_demo', verbosity=0)
        account = get_user_model().objects.get(username='demo')
        self.assertTrue(account.check_password('demo-test-password'))
        self.assertTrue(Group.objects.filter(name=DEMO_READY_GROUP).exists())
        call_command('smoke_demo', verbosity=0)
        self.assertFalse(account.is_staff)
        self.assertFalse(account.is_superuser)
        self.assertGreater(Framework.objects.count(), 1)
        self.assertTrue(Framework.objects.get(name='ISO 27001:2022 - Information security management systems', version='2022').description)
        self.assertEqual(set(Framework.objects.get(name='ISO 27001:2022 - Information security management systems', version='2022').tags.names()),
                         {'ISO', 'Cybersecurity'})
        self.assertEqual(Organization.objects.count(), 3)
        self.assertTrue(Requirement.objects.filter(name='DEMO').exists())
        self.assertTrue(self.client.login(username='demo', password='demo-test-password'))
        self.assertEqual(self.client.get(reverse('conformity:home')).status_code, 200)
        with self.assertRaisesMessage(CommandError, 'empty application database'):
            call_command('initialize_demo', verbosity=0)
        self.assertEqual(Organization.objects.count(), 3)

    @override_settings(OXOMIUM_DEMO_INSTANCE=False)
    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    def test_disabled_outside_demo(self):
        with self.assertRaisesMessage(CommandError, 'disabled'):
            call_command('initialize_demo', verbosity=0)
        self.assertFalse(Framework.objects.exists())

    @patch.dict(os.environ, {'DEMO_PASSWORD': ''})
    def test_password_required(self):
        with self.assertRaisesMessage(CommandError, 'DEMO_PASSWORD'):
            call_command('initialize_demo', verbosity=0)

    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    def test_existing_data_is_not_changed(self):
        Organization.objects.create(name='Existing data')
        with self.assertRaisesMessage(CommandError, 'empty application database'):
            call_command('initialize_demo', verbosity=0)
        self.assertTrue(Organization.objects.filter(name='Existing data').exists())
        self.assertFalse(get_user_model().objects.exists())

    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    def test_fixture_failure_rolls_back(self):
        def fake_loader(command, *args, **kwargs):
            if command == 'loadframeworks':
                Organization.objects.create(name='Partial fixture')
            else:
                raise CommandError('fixture failure')
        with patch('conformity.management.commands.initialize_demo.call_command',
                   side_effect=fake_loader):
            with self.assertRaisesMessage(CommandError, 'fixture failure'):
                call_command('initialize_demo', verbosity=0)
        self.assertFalse(Organization.objects.exists())
        self.assertFalse(get_user_model().objects.exists())
        self.assertFalse(Group.objects.filter(name=DEMO_READY_GROUP).exists())

    def test_health_and_user_notice(self):
        response = self.client.get(reverse('demo_health'))
        self.assertEqual(response.status_code, 503)
        user = get_user_model().objects.create_user(username='demo', password='demo-test-password')
        self.assertEqual(self.client.get(reverse('demo_health')).status_code, 503)
        Group.objects.create(name=DEMO_READY_GROUP)
        response = self.client.get(reverse('demo_health'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode(), DEMO_IMAGE)
        self.assertEqual(response['Cache-Control'], 'no-store')
        login_page = self.client.get(reverse('login'))
        self.assertContains(login_page, '<div id="demo-notice" class="alert alert-warning">')
        self.assertContains(login_page, 'Do not enter real or sensitive data')
        self.assertContains(login_page, 'Other visitors can see your changes and uploads.')
        self.client.force_login(user)
        home_page = self.client.get(reverse('conformity:home'))
        self.assertContains(home_page, '<div id="demo-notice" class="alert alert-warning">')
        self.assertContains(home_page, 'Do not enter real or sensitive data')
        self.assertEqual(self.client.get(reverse('password_change')).status_code, 403)
        self.assertEqual(self.client.post(reverse('password_change'), {
            'old_password': 'demo-test-password', 'new_password1': 'new-demo-password',
            'new_password2': 'new-demo-password',
        }).status_code, 403)
        self.assertEqual(self.client.get(reverse('password_reset')).status_code, 403)
        user.refresh_from_db()
        self.assertTrue(user.check_password('demo-test-password'))

    @patch.dict(os.environ, {'DEMO_PASSWORD': 'incorrect-password'})
    def test_smoke_test_rejects_bad_credentials(self):
        get_user_model().objects.create_user(username='demo', password='demo-test-password')
        Group.objects.create(name=DEMO_READY_GROUP)
        with self.assertRaisesMessage(CommandError, 'Demo authentication failed'):
            call_command('smoke_demo', verbosity=0)

    def test_readiness_rejects_privileged_demo_user(self):
        get_user_model().objects.create_user(username='demo', password='demo-test-password',
                                            is_staff=True)
        Group.objects.create(name=DEMO_READY_GROUP)
        self.assertEqual(self.client.get(reverse('demo_health')).status_code, 503)

    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    def test_preflight_rejects_non_sqlite_engine(self):
        with patch.dict('django.conf.settings.DATABASES', {
            'default': {'ENGINE': 'django.db.backends.postgresql'}
        }):
            with self.assertRaisesMessage(CommandError, 'requires SQLite'):
                call_command('initialize_demo', check_config=True, verbosity=0)

    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    @override_settings(DEMO_USERNAME='')
    def test_empty_username_is_rejected(self):
        with self.assertRaisesMessage(CommandError, 'DEMO_USERNAME'):
            call_command('initialize_demo', check_config=True, verbosity=0)

    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    def test_missing_released_fixtures_are_rejected(self):
        for files, message in (
            ([False], 'demo fixture is missing'),
            ([True, False], 'reference manifest is missing'),
            ([True, True, False], 'framework tag catalog is missing'),
            ([True, True, True, False], 'framework description catalog is missing'),
        ):
            with self.subTest(message=message):
                with patch('pathlib.Path.is_file', side_effect=files):
                    with self.assertRaisesMessage(CommandError, message):
                        call_command('initialize_demo', check_config=True, verbosity=0)

    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    def test_existing_readiness_marker_is_not_overwritten(self):
        Group.objects.create(name=DEMO_READY_GROUP)
        with self.assertRaisesMessage(CommandError, 'empty application database'):
            call_command('initialize_demo', verbosity=0)
        self.assertFalse(get_user_model().objects.exists())

    def test_health_database_error_fails_closed(self):
        with patch('conformity.demo.Group.objects.filter', side_effect=DatabaseError):
            response = self.client.get(reverse('demo_health'))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response['Cache-Control'], 'no-store')

    @override_settings(DEMO_IMAGE_REF='')
    def test_health_requires_image_identity(self):
        Group.objects.create(name=DEMO_READY_GROUP)
        get_user_model().objects.create_user(username='demo', password='demo-test-password')
        self.assertEqual(self.client.get(reverse('demo_health')).status_code, 503)

    def test_health_is_get_only(self):
        self.assertEqual(self.client.post(reverse('demo_health')).status_code, 405)

    @override_settings(OXOMIUM_DEMO_INSTANCE=False)
    def test_smoke_is_disabled_outside_demo(self):
        with self.assertRaisesMessage(CommandError, 'disabled'):
            call_command('smoke_demo', verbosity=0)

    @patch.dict(os.environ, {'DEMO_PASSWORD': ''})
    def test_smoke_requires_credentials(self):
        with self.assertRaisesMessage(CommandError, 'explicit host and credentials'):
            call_command('smoke_demo', verbosity=0)

    @override_settings(ALLOWED_HOSTS=['*'])
    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    def test_smoke_requires_explicit_host(self):
        with self.assertRaisesMessage(CommandError, 'explicit host and credentials'):
            call_command('smoke_demo', verbosity=0)

    @patch.dict(os.environ, {'DEMO_PASSWORD': 'demo-test-password'})
    def test_smoke_rejects_incomplete_initialization(self):
        get_user_model().objects.create_user(username='demo', password='demo-test-password')
        with self.assertRaisesMessage(CommandError, 'readiness check failed'):
            call_command('smoke_demo', verbosity=0)

    def test_all_password_management_routes_are_blocked(self):
        user = get_user_model().objects.create_user(username='demo', password='demo-test-password')
        self.client.force_login(user)
        for name in ('password_change', 'password_change_done', 'password_reset',
                     'password_reset_done', 'password_reset_confirm', 'password_reset_complete'):
            with self.subTest(route=name):
                kwargs = {'uidb64': 'MQ', 'token': 'invalid'} if name == 'password_reset_confirm' else {}
                self.assertEqual(self.client.get(reverse(name, kwargs=kwargs)).status_code, 403)

    @override_settings(OXOMIUM_DEMO_INSTANCE=False)
    def test_middleware_allows_password_management_outside_demo(self):
        request = RequestFactory().get(reverse('password_change'))
        match = resolve(request.path)
        request.resolver_match = match
        middleware = DemoAccountMiddleware(lambda _request: None)
        self.assertIsNone(middleware.process_view(request, match.func, match.args, match.kwargs))

    @override_settings(OXOMIUM_DEMO_INSTANCE=False)
    def test_normal_installation_is_unaffected(self):
        self.assertEqual(self.client.get(reverse('demo_health')).status_code, 404)
        login_page = self.client.get(reverse('login'))
        self.assertNotContains(login_page, 'id="demo-notice"')
        self.assertNotContains(login_page, 'Do not enter real or sensitive data')
