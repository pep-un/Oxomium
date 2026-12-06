from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from conformity.models import Control, ControlPoint, Indicator, IndicatorPoint


class PeriodTransitionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="transition-user")
        self.today = date(2028, 2, 15)

        class FrozenDate(date):
            @classmethod
            def today(cls):
                return date(2028, 2, 15)

        for clock in (patch("conformity.models.date", FrozenDate),
                      patch("conformity.services.indicators.timezone.localdate", return_value=self.today)):
            clock.start()
            self.addCleanup(clock.stop)

    def create_definition(self, model, frequency):
        if model is Control:
            return Control.objects.create(title="Control", frequency=frequency), ControlPoint, "control"
        return Indicator.objects.create(name="Indicator", responsible=self.user, frequency=frequency), IndicatorPoint, "indicator"

    def test_expand_and_shrink_preserve_current_identity_and_results(self):
        for model in (Control, Indicator):
            for old_frequency, new_frequency in ((12, 4), (4, 12)):
                for evaluated in (False, True):
                    with self.subTest(model=model.__name__, old=old_frequency, new=new_frequency, evaluated=evaluated):
                        definition, point_model, parent = self.create_definition(model, old_frequency)
                        points = point_model.objects.filter(**{parent: definition}).order_by("period_start_date")
                        current = points.get(period_start_date__lte=self.today, period_end_date__gte=self.today)
                        if evaluated:
                            if model is Control:
                                current.status = ControlPoint.Status.COMPLIANT
                            else:
                                current.value = 90
                            current.save()
                        current.comment = "Retained"
                        current.save()
                        status = current.status
                        history = list(points.filter(period_end_date__lt=self.today).values_list(
                            "pk", "period_start_date", "period_end_date", "status"))
                        definition.frequency = new_frequency
                        definition.save()
                        current.refresh_from_db()
                        self.assertEqual(current.comment, "Retained")
                        self.assertEqual(current.status, status)
                        self.assertEqual(current.period_start_date, date(2028, 2 if old_frequency == 12 else 1, 1))
                        self.assertEqual(current.period_end_date, date(2028, 3, 31) if new_frequency == 4 else date(2028, 2, 29))
                        self.assertEqual(list(points.filter(pk__in=[p[0] for p in history]).values_list(
                            "pk", "period_start_date", "period_end_date", "status")), history)
                        ordered = list(points)
                        for left, right in zip(ordered, ordered[1:]):
                            self.assertEqual(left.period_end_date + timedelta(days=1), right.period_start_date)
                        self.assertEqual(ordered[0].period_start_date, date(2028, 1, 1))
                        self.assertEqual(ordered[-1].period_end_date, date(2028, 12, 31))
                        ids = [point.pk for point in ordered]
                        definition.save()
                        self.assertEqual(list(points.values_list("pk", flat=True)), ids)

    def test_longer_period_cannot_overwrite_future_comment(self):
        for model in (Control, Indicator):
            with self.subTest(model=model.__name__):
                definition, point_model, parent = self.create_definition(model, 12)
                points = point_model.objects.filter(**{parent: definition})
                current = points.get(period_start_date=date(2028, 2, 1))
                future = points.get(period_start_date=date(2028, 3, 1))
                future.comment = "Keep this"
                future.save()
                definition.frequency = 4
                definition.save()
                current.refresh_from_db()
                future.refresh_from_db()
                self.assertEqual(current.period_end_date, date(2028, 2, 29))
                self.assertEqual(future.comment, "Keep this")
                self.assertEqual(future.period_start_date, date(2028, 3, 1))
