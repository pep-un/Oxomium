from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from conformity.models import Audit, Finding, Organization


class AuditDetailPerformanceTests(TestCase):
    def test_findings_grouped_once_and_archived_still_visible(self):
        user = get_user_model().objects.create_user(username='perf-audit')
        self.client.force_login(user)
        org = Organization.objects.create(name='Perf audit detail org')
        audit = Audit.objects.create(name='Perf audit detail', organization=org)
        other = Audit.objects.create(name='Another audit', organization=org)
        names = ('critical', 'major', 'minor', 'observation', 'positive', 'other')
        severities = (Finding.Severity.CRITICAL, Finding.Severity.MAJOR, Finding.Severity.MINOR,
                      Finding.Severity.OBSERVATION, Finding.Severity.POSITIVE, Finding.Severity.OTHER)
        for name, severity in zip(names, severities):
            finding = Finding.objects.create(audit=audit, short_description=f'Finding {name}')
            Finding.objects.filter(pk=finding.pk).update(severity=severity, archived=True)
        Finding.objects.create(audit=other, short_description='Unrelated finding')
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('conformity:audit_detail', args=[audit.pk]))
        self.assertEqual(response.status_code, 200)
        for name in names:
            self.assertEqual(len(response.context[f'{name}_findings']), 1)
            self.assertContains(response, f'Finding {name}')
        self.assertNotContains(response, 'Unrelated finding')
        self.assertEqual(sum('FROM "conformity_finding"' in query['sql'] for query in queries), 1)
