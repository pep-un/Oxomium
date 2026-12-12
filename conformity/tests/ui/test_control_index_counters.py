from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from conformity.models import Control, ControlPoint, Organization


class ControlIndexCounterTests(TestCase):
    def test_inventory_and_pending_counts_match_previous_queries(self):
        user = get_user_model().objects.create_user(username='perf-control-count')
        self.client.force_login(user)
        org = Organization.objects.create(name='Perf count org')
        for index, frequency in enumerate(Control.Frequency):
            control = Control.objects.create(title=f'Perf count {index}', organization=org,
                                             frequency=frequency, level=Control.Level.FIRST if index == 0
                                             else Control.Level.SECOND)
            control.get_controlpoint().update(status=ControlPoint.Status.TOBEEVALUATED)
        # Warm middleware before deriving expectations, since it can update expired points.
        self.client.get(reverse('conformity:control_index'))
        response = self.client.get(reverse('conformity:control_index'), {'title': 'Perf count 0'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['result_total_count'], 1)
        self.assertEqual(response.context['c1st'], Control.objects.filter(level=Control.Level.FIRST).count())
        self.assertEqual(response.context['c2nd'], Control.objects.filter(level=Control.Level.SECOND).count())
        self.assertEqual(response.context['controlpoint_total'], ControlPoint.objects.count())
        pending = ControlPoint.objects.filter(status=ControlPoint.Status.TOBEEVALUATED)
        self.assertEqual(response.context['cp0x'], pending.count())
        for frequency in Control.Frequency:
            self.assertEqual(response.context[f'cp{frequency.value}x'],
                             pending.filter(control__frequency=frequency).count())
