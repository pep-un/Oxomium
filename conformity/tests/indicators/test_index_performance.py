from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from conformity.models import Indicator, IndicatorPoint
from conformity.views import IndicatorIndexView


class IndicatorIndexPerformanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='perf-indicator')
        today = timezone.localdate()
        for index in range(5):
            indicator = Indicator.objects.create(name=f'Perf indicator {index}', responsible=cls.user)
            IndicatorPoint.objects.filter(indicator=indicator).delete()
            IndicatorPoint.objects.create(
                indicator=indicator, period_start_date=today, period_end_date=today,
                status=IndicatorPoint.Status.TOBEEVALUATED, control_user=cls.user,
            )
            IndicatorPoint.objects.create(
                indicator=indicator, period_start_date=today-timedelta(days=2),
                period_end_date=today-timedelta(days=1), status=IndicatorPoint.Status.MISSED,
                control_user=cls.user,
            )
        cls.empty = Indicator.objects.create(name='Perf empty indicator', responsible=cls.user)
        IndicatorPoint.objects.filter(indicator=cls.empty).delete()

    def test_prefetch_current_and_filtered_measurements(self):
        for status, budget in (('', 2), (IndicatorPoint.Status.MISSED, 3)):
            with self.subTest(status=status):
                view = IndicatorIndexView()
                view.request = RequestFactory().get('/', {'measurement_status': status})
                with self.assertNumQueries(budget):
                    indicators = list(view.get_queryset())
                    for indicator in indicators:
                        for point in indicator.current_measurements:
                            self.assertEqual(point.control_user.username, self.user.username)
                        if status:
                            for point in indicator.filtered_measurements:
                                self.assertEqual(point.status, status)
                                self.assertEqual(point.control_user.username, self.user.username)
                for indicator in indicators:
                    expected = indicator.get_current_point()
                    actual = next(iter(indicator.current_measurements), None)
                    self.assertEqual(actual, expected)

    def test_cards_render_without_per_indicator_lookup(self):
        self.client.force_login(self.user)
        url = reverse('conformity:indicator_index')
        with patch.object(Indicator, 'get_current_point', side_effect=AssertionError('Per-card query')):
            response = self.client.get(url)
            self.assertContains(response, 'No measurement point for the current period.')
            self.assertContains(response, self.user.username)
            filtered = self.client.get(url, {'measurement_status': IndicatorPoint.Status.MISSED})
            self.assertContains(filtered, 'Perf indicator 0')
            self.assertNotContains(filtered, self.empty.name)
