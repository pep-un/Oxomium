from auditlog.context import set_actor
from auditlog.models import LogEntry
from django.contrib.auth import get_user_model
from django.test import TestCase

from conformity.models import Organization
from conformity.views import AuditLogDetailView


class AuditLogIndexPerformanceTests(TestCase):
    def test_actor_and_content_type_are_loaded_with_entries(self):
        user = get_user_model().objects.create_user(username='perf-log')
        with set_actor(user):
            for index in range(5):
                Organization.objects.create(name=f'Perf log org {index}')
        entries = AuditLogDetailView().get_queryset().filter(actor=user)
        with self.assertNumQueries(1):
            loaded = list(entries)
            self.assertEqual(len(loaded), 5)
            for entry in loaded:
                self.assertEqual(entry.actor.username, user.username)
                self.assertEqual(entry.content_type.model, 'organization')
        with self.assertNumQueries(1):
            self.assertEqual(len(list(entries.all()[:1])), 1)
