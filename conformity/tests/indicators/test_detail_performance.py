from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.utils import timezone

from conformity.models import Indicator, IndicatorPoint
from conformity.views import IndicatorDetailView


class IndicatorDetailPerformanceTests(TestCase):
    def test_current_point_reuses_loaded_history(self):
        user = get_user_model().objects.create_user(username='perf-ind-detail')
        indicator = Indicator.objects.create(name='Perf detail indicator', responsible=user)
        IndicatorPoint.objects.filter(indicator=indicator).delete()
        today = timezone.localdate()
        first = IndicatorPoint.objects.create(indicator=indicator, period_start_date=today,
                                              period_end_date=today, control_user=user)
        view = IndicatorDetailView()
        view.request = RequestFactory().get('/')
        view.object = indicator
        with self.assertNumQueries(2):
            context = view.get_context_data()
            self.assertEqual(context['current_point'], first)
            self.assertEqual(context['current_point'].control_user.username, user.username)
            self.assertEqual(list(context['indicator_point_list'][0].attachment.all()), [])
        IndicatorPoint.objects.filter(indicator=indicator).delete()
        with self.assertNumQueries(1):
            self.assertIsNone(view.get_context_data()['current_point'])
