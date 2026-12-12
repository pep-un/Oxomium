from datetime import date
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase

from conformity.models import Conformity, Control, ControlPoint, Framework, Organization, Requirement
from conformity.services.conformities import propagate_applicable_and_comment
from conformity.services.controls import calendar_periods, generate_controlpoints


class CalendarControlTests(TestCase):
    def test_leap_year_months_are_exact(self):
        periods = list(calendar_periods(2024, Control.Frequency.BIMONTHLY))
        self.assertEqual(len(periods), 6)
        self.assertEqual(periods[0], (date(2024, 1, 1), date(2024, 2, 29)))
        self.assertEqual(periods[-1][1], date(2024, 12, 31))

    def test_repeated_generation_preserves_evaluated_points(self):
        control = Control.objects.create(title='Issue 103 control')
        generate_controlpoints(control, 2024)
        point = ControlPoint.objects.get(control=control, period_start_date=date(2024, 1, 1))
        point.status = ControlPoint.Status.COMPLIANT
        point.save(update_fields=['status'])
        control.frequency = Control.Frequency.QUARTERLY
        control.save()
        generate_controlpoints(control, 2024)
        generate_controlpoints(control, 2024)
        point.refresh_from_db()
        self.assertEqual(point.status, ControlPoint.Status.COMPLIANT)
        # A completed historical annual point must not be split into quarters.
        self.assertEqual(point.period_start_date, date(2024, 1, 1))
        self.assertEqual(point.period_end_date, date(2024, 12, 31))
        self.assertEqual(list(ControlPoint.objects.filter(
            control=control, period_start_date__year=2024
        ).values_list('pk', flat=True)), [point.pk])
