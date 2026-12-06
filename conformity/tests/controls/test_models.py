from calendar import monthrange
from datetime import timedelta
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.urls import NoReverseMatch

from conformity.models import *

import random
from statistics import mean

# pylint: disable=no-member

class ControlModelTest(TestCase):
    def setUp(self):
        self.yearly_control = Control.objects.create(title='Yearly control', frequency=Control.Frequency.YEARLY)
        self.halfyearly_control = Control.objects.create(title='Half-yearly control', frequency=Control.Frequency.HALFYEARLY)
        self.quarterly_control = Control.objects.create(title='Quarterly control', frequency=Control.Frequency.QUARTERLY)
        self.bimonthly_control = Control.objects.create(title='Bimonthly control', frequency=Control.Frequency.BIMONTHLY)
        self.monthly_control = Control.objects.create(title='Monthly control', frequency=Control.Frequency.MONTHLY)

    def test_get_absolute_url(self):
        self.assertEqual(Control.objects.first().get_absolute_url(), '/control/')

    def test_control_point_count_matches_frequency(self):
        yearly_cp_count = ControlPoint.objects.filter(control=self.yearly_control).count()
        halfyearly_cp_count = ControlPoint.objects.filter(control=self.halfyearly_control).count()
        quarterly_cp_count = ControlPoint.objects.filter(control=self.quarterly_control).count()
        bimonthly_cp_count = ControlPoint.objects.filter(control=self.bimonthly_control).count()
        monthly_cp_count = ControlPoint.objects.filter(control=self.monthly_control).count()

        self.assertEqual(yearly_cp_count, 1)
        self.assertEqual(halfyearly_cp_count, 2)
        self.assertEqual(quarterly_cp_count, 4)
        self.assertEqual(bimonthly_cp_count, 6)
        self.assertEqual(monthly_cp_count, 12)

    def test_control_periods_match_calendar_boundaries(self):
        yearly_cp = ControlPoint.objects.filter(control=self.yearly_control)
        halfyearly_cp_list = ControlPoint.objects.filter(control=self.halfyearly_control)
        quarterly_cp_list = ControlPoint.objects.filter(control=self.quarterly_control)
        bimonthly_cp_list = ControlPoint.objects.filter(control=self.bimonthly_control)
        monthly_cp_list = ControlPoint.objects.filter(control=self.monthly_control)
        year = date.today().year

        # Year test
        self.assertEqual(yearly_cp[0].period_start_date, date(year, 1, 1))
        self.assertEqual(yearly_cp[0].period_end_date, date(year, 12, 31))

        # Biannual test
        self.assertEqual(halfyearly_cp_list[0].period_start_date, date(year, 1, 1))
        self.assertEqual(halfyearly_cp_list[0].period_end_date, date(year, 6, 30))
        self.assertEqual(halfyearly_cp_list[1].period_start_date, date(year, 7, 1))
        self.assertEqual(halfyearly_cp_list[1].period_end_date, date(year, 12, 31))

        # Quaterly test
        self.assertEqual(quarterly_cp_list[0].period_start_date, date(year, 1, 1))
        self.assertEqual(quarterly_cp_list[0].period_end_date, date(year, 3, 31))
        self.assertEqual(quarterly_cp_list[1].period_start_date, date(year, 4, 1))
        self.assertEqual(quarterly_cp_list[1].period_end_date, date(year, 6, 30))
        self.assertEqual(quarterly_cp_list[2].period_start_date, date(year, 7, 1))
        self.assertEqual(quarterly_cp_list[2].period_end_date, date(year, 9, 30))
        self.assertEqual(quarterly_cp_list[3].period_start_date, date(year, 10, 1))
        self.assertEqual(quarterly_cp_list[3].period_end_date, date(year, 12, 31))

        # Bimonthly test
        self.assertEqual(bimonthly_cp_list[0].period_start_date, date(year, 1, 1))
        self.assertEqual(bimonthly_cp_list[0].period_end_date, date(year, 2, monthrange(year, 2)[1]))
        self.assertEqual(bimonthly_cp_list[1].period_start_date, date(year, 3, 1))
        self.assertEqual(bimonthly_cp_list[1].period_end_date, date(year, 4, 30))
        self.assertEqual(bimonthly_cp_list[2].period_start_date, date(year, 5, 1))
        self.assertEqual(bimonthly_cp_list[2].period_end_date, date(year, 6, 30))
        self.assertEqual(bimonthly_cp_list[3].period_start_date, date(year, 7, 1))
        self.assertEqual(bimonthly_cp_list[3].period_end_date, date(year, 8, 31))
        self.assertEqual(bimonthly_cp_list[4].period_start_date, date(year, 9, 1))
        self.assertEqual(bimonthly_cp_list[4].period_end_date, date(year, 10, 31))
        self.assertEqual(bimonthly_cp_list[5].period_start_date, date(year, 11, 1))
        self.assertEqual(bimonthly_cp_list[5].period_end_date, date(year, 12, 31))

        # Month test
        for i in range(1,13,1):
            end_day = monthrange(year, i)[1]
            self.assertEqual(monthly_cp_list[i-1].period_start_date, date(year, i, 1))
            self.assertEqual(monthly_cp_list[i-1].period_end_date, date(year, i, end_day))


class ControlPointModelTest(TestCase):
    def setUp(self):
        today = date.today()
        self.ctrl = Control.objects.create(title='Yearly', frequency=Control.Frequency.YEARLY)
        ControlPoint.objects.create(control=self.ctrl, period_start_date=today - timedelta(days=3),
                                    period_end_date=today - timedelta(days=1) )
        ControlPoint.objects.create(control=self.ctrl, period_start_date=today, period_end_date= today)
        ControlPoint.objects.create(control=self.ctrl, period_start_date=today + timedelta(days=1),
                                    period_end_date=today + timedelta(days=3))

    def test_control_point_status(self):
        miss = ControlPoint.objects.filter(control=self.ctrl, status=ControlPoint.Status.MISSED).count()
        tobe = ControlPoint.objects.filter(control=self.ctrl, status=ControlPoint.Status.TOBEEVALUATED).count()
        sche = ControlPoint.objects.filter(control=self.ctrl, status=ControlPoint.Status.SCHEDULED).count()

        self.assertEqual(miss, 1)
        self.assertEqual(tobe, 2)
        self.assertEqual(sche, 1)

    def test_get_absolute_url(self):
        self.assertEqual(ControlPoint.objects.first().get_absolute_url(), '/control/')


class ControlPointLifecycleTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Org Z")
        self.ctl = Control.objects.create(title="Ctl", organization=self.org)

    def test_control_str_and_get_controlpoint_and_signal_idempotent(self):
        # initial creation generates CPs via callback
        Control.controlpoint_bootstrap(self.ctl)
        cps = list(self.ctl.get_controlpoint())
        self.assertTrue(len(cps) >= 1)
        # running again shouldn't duplicate the same periods
        Control.controlpoint_bootstrap(self.ctl)
        cps2 = list(self.ctl.get_controlpoint())
        # By comparing (start,end) pairs
        pairs = {(c.period_start_date, c.period_end_date) for c in cps2}
        self.assertEqual(len(pairs), len(cps2))

        s = str(self.ctl)
        self.assertIn("Ctl", s)

    def test_controlpoint_helpers_and_boundaries(self):
        Control.controlpoint_bootstrap(self.ctl)
        cp = self.ctl.get_controlpoint().first()
        # Force dates around today and compute status via update_status
        from datetime import date, timedelta
        cp.period_start_date = date.today()
        cp.period_end_date = date.today()
        ControlPoint.update_status(cp)
        self.assertEqual(cp.status, ControlPoint.Status.TOBEEVALUATED)
        # helper methods
        self.assertTrue(cp.is_current_period(date.today()))
        self.assertTrue(cp.is_final_status() in (False, True))  # just ensure it returns a bool

        # get_action linkage
        act = Action.objects.create(title="AC", organization=self.org, status=Action.Status.ANALYSING)
        act.associated_controlPoints.add(cp)
        acts = list(cp.get_action())
        self.assertEqual(acts, [act])

