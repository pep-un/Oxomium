from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from conformity.models import Indicator, IndicatorPoint


class IndicatorIndexTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='indicator-view-user', password='test-password'
        )
        self.client.force_login(self.user)
        self.indicator = Indicator.objects.create(
            name='Indicator without a current point', responsible=self.user
        )

    def test_missing_current_point_does_not_reverse_an_empty_pk(self):
        IndicatorPoint.objects.filter(indicator=self.indicator).delete()

        response = self.client.get(reverse('conformity:indicator_index'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No measurement point for the current period.')
        self.assertContains(
            response,
            reverse('conformity:indicator_form', args=[self.indicator.pk]),
        )

    def test_existing_current_point_keeps_edit_link(self):
        IndicatorPoint.objects.filter(indicator=self.indicator).delete()
        today = timezone.localdate()
        point = IndicatorPoint.objects.create(
            indicator=self.indicator, period_start_date=today, period_end_date=today
        )

        response = self.client.get(reverse('conformity:indicator_index'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, reverse('conformity:indicatorpoint_form', args=[point.pk])
        )

    def test_detail_edit_links_target_each_measurement_point(self):
        IndicatorPoint.objects.filter(indicator=self.indicator).delete()
        today = timezone.now().date()
        previous = IndicatorPoint.objects.create(
            indicator=self.indicator,
            period_start_date=today - timedelta(days=2),
            period_end_date=today - timedelta(days=1),
            status=IndicatorPoint.Status.TOBEEVALUATED,
        )
        current = IndicatorPoint.objects.create(
            indicator=self.indicator, period_start_date=today, period_end_date=today,
            status=IndicatorPoint.Status.TOBEEVALUATED,
        )
        self.assertEqual(self.indicator.get_current_point(), current)

        response = self.client.get(
            reverse('conformity:indicator_detail', args=[self.indicator.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<th class="text-center">Actions</th>', count=1)
        self.assertContains(response, 'detail-metadata')
        for point in (previous, current):
            with self.subTest(point=point.pk):
                url = reverse('conformity:indicatorpoint_form', args=[point.pk])
                self.assertContains(response, f'href="{url}"', count=1)
                self.assertContains(response, f'class="btn btn-sm btn-warning bi bi-pencil-square"\n                       href="{url}" aria-label="Edit measurement"')
                edit_response = self.client.get(url)
                self.assertEqual(edit_response.status_code, 200)
                self.assertEqual(edit_response.context['form'].instance.pk, point.pk)

        index_response = self.client.get(reverse('conformity:indicator_index'))
        self.assertContains(index_response, reverse('conformity:indicatorpoint_form', args=[current.pk]))
        self.assertNotContains(index_response, reverse('conformity:indicatorpoint_form', args=[previous.pk]))

        response = self.client.post(
            reverse('conformity:indicatorpoint_form', args=[previous.pk]),
            {'value': 90, 'comment': 'Previous period measurement'},
        )
        self.assertEqual(response.status_code, 302)
        previous.refresh_from_db()
        current.refresh_from_db()
        self.assertEqual(previous.value, 90)
        self.assertIsNone(current.value)
        self.assertEqual(current.status, IndicatorPoint.Status.TOBEEVALUATED)

    def test_indicator_cards_use_responsive_grid_and_keep_actions(self):
        response = self.client.get(reverse('conformity:indicator_index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="col-12 col-md-6 col-xl-4 col-xxl-3"')
        self.assertContains(response, 'class="card h-100"')
        self.assertContains(response, reverse('conformity:indicator_detail', args=[self.indicator.pk]))
        self.assertContains(response, reverse('conformity:indicator_form', args=[self.indicator.pk]))

    def test_status_pill_is_outside_measurement_heading(self):
        IndicatorPoint.objects.filter(indicator=self.indicator).delete()
        today = timezone.localdate()
        point = IndicatorPoint.objects.create(
            indicator=self.indicator, period_start_date=today, period_end_date=today,
            status=IndicatorPoint.Status.TOBEEVALUATED,
        )
        for value in (None, 90):
            with self.subTest(value=value):
                point.value = value
                point.save()
                response = self.client.get(reverse('conformity:indicator_index'))
                self.assertEqual(response.status_code, 200)
                self.assertRegex(
                    response.content.decode(),
                    r'</h5>\s*<p class="mb-0"><span class="indicator-status-width"><span class="badge rounded-pill text-bg-light text-dark border text-center text-wrap point-status-badge w-100">',
                )
