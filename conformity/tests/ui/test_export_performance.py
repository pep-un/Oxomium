from django.contrib.auth import get_user_model
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from tablib import Dataset

from conformity.models import Action, Audit, Conformity, Finding, Framework, Organization, Requirement
from conformity.resources import ConformityResource, FindingResource, AuditResource
from conformity.views import ConformityIndexExportView, FindingExportView, AuditExportView


class ExportPerformanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='perf-export')
        org = Organization.objects.create(name='Perf export organization')
        framework = Framework.objects.create(name='Perf export framework')
        requirement = Requirement.objects.create(framework=framework, code='PERF-EXP')
        cls.root = Conformity.objects.create(organization=org, requirement=requirement,
                                            responsible=cls.user, status=0)
        for index in range(6):
            leaf = Requirement.objects.create(framework=framework, parent=requirement, code=str(index))
            conformity = Conformity.objects.create(
                organization=org, requirement=leaf, responsible=cls.user,
                applicable=index != 0, status=100,
            )
            audit = Audit.objects.create(name=f'Perf audit {index}', organization=org,
                                         auditor='Perf auditor', report_date=timezone.localdate())
            finding = Finding.objects.create(audit=audit, name=f'Perf finding {index}',
                                             short_description=f'Finding {index}')
            action = Action.objects.create(title=f'Perf action {index}', organization=org, owner=cls.user)
            action.associated_conformity.add(conformity)
            action.associated_findings.add(finding)

    def test_prefetch_preserves_export_data_and_reduces_queries(self):
        request = RequestFactory().get('/')
        for model, resource, view in (
            (Conformity, ConformityResource, ConformityIndexExportView),
            (Finding, FindingResource, FindingExportView),
            (Audit, AuditResource, AuditExportView),
        ):
            with self.subTest(model=model.__name__):
                with CaptureQueriesContext(connection) as baseline:
                    expected = resource().export(model.objects.all()).dict
                with CaptureQueriesContext(connection) as optimized:
                    actual = resource().export(view().get_export_queryset(request)).dict
                self.assertEqual(actual, expected)
                self.assertLess(len(optimized), len(baseline))

    def test_conformity_csv_and_xlsx_keep_root_selection_and_full_export(self):
        self.client.force_login(self.user)
        url = reverse('conformity:conformity_index_export')
        for file_format in ('csv', 'xlsx'):
            for scope, expected in (('selection', 1), ('all', 7)):
                with self.subTest(file_format=file_format, scope=scope):
                    response = self.client.get(url, {'format': file_format, 'scope': scope})
                    self.assertEqual(response.status_code, 200)
                    data = response.content.decode() if file_format == 'csv' else response.content
                    rows = Dataset().load(data, format=file_format).dict
                    self.assertEqual(len(rows), expected)
                    self.assertTrue(all(row['responsible'] == self.user.username for row in rows))
