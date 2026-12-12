"""Regression tests for the demo-specific initialization and UI contract."""
import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from conformity.demo import DEMO_READY_GROUP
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
        self.assertContains(self.client.get(reverse('login')), 'Do not enter real or sensitive data')
        self.assertContains(self.client.get(reverse('login')), 'Other visitors can see your changes and uploads.')
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse('conformity:home')),
                            'Do not enter real or sensitive data')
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

    @override_settings(OXOMIUM_DEMO_INSTANCE=False)
    def test_normal_installation_is_unaffected(self):
        self.assertEqual(self.client.get(reverse('demo_health')).status_code, 404)
        self.assertNotContains(self.client.get(reverse('login')), 'Do not enter real or sensitive data')
