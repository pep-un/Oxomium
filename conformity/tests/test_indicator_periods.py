from datetime import date
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from conformity.models import Attachment, Indicator, IndicatorPoint
from conformity.services.indicators import generate_indicatorpoints
from conformity.services.periods import calendar_periods


class IndicatorPeriodsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="calendar-user")
        self.today = date(2028, 4, 1)
        clock = patch("conformity.services.indicators.timezone.localdate", return_value=self.today)
        clock.start()
        self.addCleanup(clock.stop)

    def create_indicator(self, frequency=4):
        return Indicator.objects.create(
            name="Calendar indicator", responsible=self.user, frequency=frequency,
        )

    def points(self, indicator):
        return IndicatorPoint.objects.filter(indicator=indicator).order_by("period_start_date", "pk")

    def test_create_all_frequencies_and_initial_statuses(self):
        for frequency in (1, 2, 4, 6, 12):
            with self.subTest(frequency=frequency):
                indicator = self.create_indicator(frequency)
                points = list(self.points(indicator))
                expected = list(calendar_periods(self.today.year, frequency))
                self.assertEqual([(p.period_start_date, p.period_end_date) for p in points], expected)
                for point in points:
                    if point.period_end_date < self.today:
                        status = IndicatorPoint.Status.MISSED
                    elif point.period_start_date <= self.today:
                        status = IndicatorPoint.Status.TOBEEVALUATED
                    else:
                        status = IndicatorPoint.Status.SCHEDULED
                    self.assertEqual(point.status, status)

    def test_unchanged_save_preserves_ids_and_data(self):
        indicator = self.create_indicator()
        point = self.points(indicator)[1]
        point.comment = "Work in progress"
        point.save()
        ids = list(self.points(indicator).values_list("pk", flat=True))
        indicator.name = "Renamed"
        indicator.save()
        generate_indicatorpoints(indicator, today=self.today)
        self.assertEqual(list(self.points(indicator).values_list("pk", flat=True)), ids)
        point.refresh_from_db()
        self.assertEqual(point.comment, "Work in progress")

    def test_frequency_change_preserves_history_without_overlap(self):
        indicator = self.create_indicator()
        old = list(self.points(indicator))
        old[0].value = 0
        old[0].save()
        indicator.frequency = Indicator.Frequency.MONTHLY
        indicator.save()
        old[0].refresh_from_db()
        self.assertEqual(old[0].value, 0)
        self.assertEqual(old[0].status, IndicatorPoint.Status.CRITICAL)
        points = list(self.points(indicator))
        self.assertEqual(len(points), 10)
        self.assertEqual(points[0].pk, old[0].pk)
        self.assertEqual(points[1].period_start_date, date(2028, 4, 1))
        self.assertEqual(points[-1].period_end_date, date(2028, 12, 31))
        for previous, following in zip(points, points[1:]):
            self.assertLess(previous.period_end_date, following.period_start_date)
        self.assertEqual(points[1].pk, old[1].pk)
        self.assertEqual(points[1].period_end_date, date(2028, 4, 30))
        self.assertFalse(IndicatorPoint.objects.filter(pk__in=[p.pk for p in old[2:]]).exists())

    def test_frequency_change_preserves_nonempty_open_points(self):
        indicator = self.create_indicator()
        old = list(self.points(indicator))
        old[1].comment = "Pending review"
        old[1].save()
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            attachment = Attachment.objects.create(
                file=SimpleUploadedFile("calendar-evidence.txt", b"Calendar evidence text.\n", content_type="text/plain"),
            )
        old[2].attachment.add(attachment)
        old[3].control_user = self.user
        old[3].save()
        indicator.frequency = Indicator.Frequency.MONTHLY
        indicator.save()
        points = list(self.points(indicator))
        self.assertEqual(len(points), 6)
        self.assertTrue({p.pk for p in old}.issubset({p.pk for p in points}))
        old[1].refresh_from_db()
        self.assertEqual(old[1].period_end_date, date(2028, 4, 30))
        self.assertEqual(old[1].comment, "Pending review")
        old[2].refresh_from_db()
        self.assertEqual(list(old[2].attachment.all()), [attachment])

    def test_other_years_are_not_modified(self):
        indicator = self.create_indicator()
        previous = IndicatorPoint.objects.create(
            indicator=indicator, period_start_date=date(2027, 12, 1),
            period_end_date=date(2027, 12, 31),
        )
        future = IndicatorPoint.objects.create(
            indicator=indicator, period_start_date=date(2029, 1, 1),
            period_end_date=date(2029, 1, 31),
        )
        indicator.frequency = Indicator.Frequency.MONTHLY
        indicator.save()
        for point in (previous, future):
            point.refresh_from_db()
            self.assertEqual(point.status, IndicatorPoint.Status.SCHEDULED)

    def test_new_year_generation_preserves_previous_year(self):
        indicator = self.create_indicator()
        old_ids = set(self.points(indicator).values_list("pk", flat=True))
        generate_indicatorpoints(indicator, today=date(2029, 1, 1))
        self.assertEqual(self.points(indicator).count(), 8)
        self.assertTrue(old_ids.issubset(set(self.points(indicator).values_list("pk", flat=True))))
        self.assertEqual(self.points(indicator).filter(period_start_date=date(2029, 1, 1)).get().status,
                         IndicatorPoint.Status.TOBEEVALUATED)

    def test_raw_save_does_not_generate_points(self):
        indicator = Indicator(name="Fixture indicator", responsible=self.user)
        indicator.save_base(raw=True)
        self.assertFalse(self.points(indicator).exists())
