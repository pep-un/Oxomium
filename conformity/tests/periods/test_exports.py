from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from tablib import Dataset

from conformity.models import Control, ControlPoint, Indicator, Organization


class PeriodExportTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="export-user")
        self.client.force_login(self.user)
        self.organization = Organization.objects.create(name="Export organization")
        self.indicator = Indicator.objects.create(
            name="Export indicator", goal="Measure coverage", responsible=self.user,
            organization=self.organization, frequency=4,
        )
        self.control = Control.objects.create(title="Export control", organization=self.organization, frequency=4)

    def export_rows(self, route, file_format, **filters):
        response = self.client.get(reverse("conformity:" + route), {"format": file_format, **filters})
        self.assertEqual(response.status_code, 200)
        data = response.content.decode() if file_format == "csv" else response.content
        return Dataset().load(data, format=file_format).dict

    def test_indicator_exports_include_goal_organization_and_frequency(self):
        Indicator.objects.create(name="Other", responsible=self.user)
        for file_format in ("csv", "xlsx"):
            with self.subTest(file_format=file_format):
                rows = self.export_rows("indicator_export", file_format)
                self.assertEqual(len(rows), 2)
                rows = self.export_rows("indicator_export", file_format, scope="selection", name=self.indicator.name)
                self.assertEqual(len(rows), 1)
                row = rows[0]
                self.assertEqual(row["name"], self.indicator.name)
                self.assertEqual(row["goal"], self.indicator.goal)
                self.assertEqual(row["organization__name"], self.organization.name)
                self.assertEqual(row["responsible"], self.user.username)
                self.assertEqual(row["frequency"], self.indicator.get_frequency_display())

    def test_control_and_controlpoint_exports(self):
        today = timezone.localdate()
        point = self.control.get_controlpoint().get(period_start_date__lte=today, period_end_date__gte=today)
        point.status = ControlPoint.Status.COMPLIANT
        point.control_date = timezone.now()
        point.control_user = self.user
        point.comment = "Evaluated"
        point.save()
        for file_format in ("csv", "xlsx"):
            with self.subTest(file_format=file_format):
                controls = self.export_rows("control_export", file_format, scope="selection", title=self.control.title)
                self.assertEqual(len(controls), 1)
                self.assertEqual(controls[0]["organization__name"], self.organization.name)
                self.assertEqual(controls[0]["frequency"], self.control.get_frequency_display())
                points = self.export_rows("controlpoint_export", file_format, scope="selection",
                                          control=self.control.pk, status=ControlPoint.Status.COMPLIANT)
                self.assertEqual(len(points), 1)
                row = points[0]
                self.assertEqual(row["control__title"], self.control.title)
                self.assertEqual(row["control__organization__name"], self.organization.name)
                self.assertEqual(str(row["period_start_date"])[:10], point.period_start_date.isoformat())
                self.assertEqual(str(row["period_end_date"])[:10], point.period_end_date.isoformat())
                self.assertEqual(row["status"], point.get_status_display())
                self.assertEqual(row["control_user__username"], self.user.username)
                self.assertTrue(row["control_date"])
                self.assertEqual(row["comment"], point.comment)
