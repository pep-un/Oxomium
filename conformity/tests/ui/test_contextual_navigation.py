from datetime import timedelta
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from conformity.models import Control, ControlPoint, Indicator, IndicatorPoint
from conformity.navigation import contextual_url, validate_return_url


class ReturnURLTests(SimpleTestCase):
    def test_allowed_local_read_routes_preserve_query(self):
        for name in ('home', 'indicator_index', 'controlpoint_index'):
            url = reverse(f'conformity:{name}') + '?page=2&sort=-name'
            self.assertEqual(validate_return_url(url), url)

    def test_rejects_non_local_and_non_read_destinations(self):
        for value in (None, '', 'https://example.com/', '//example.com/', '/\\example.com/',
                      '/%2fexample.com', '/unknown/', '/\n', reverse('conformity:action_create'),
                      reverse('conformity:indicatorpoint_form', args=[1]), '/' + 'x' * 2049):
            with self.subTest(value=value):
                self.assertIsNone(validate_return_url(value))


class PointReturnNavigationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='return-user')
        self.client.force_login(self.user)
        self.home = reverse('conformity:home')
        today = timezone.localdate()
        end = today + timedelta(days=1)
        self.indicator = Indicator.objects.create(name='Navigation indicator', responsible=self.user)
        IndicatorPoint.objects.filter(indicator=self.indicator).delete()
        self.ip = IndicatorPoint.objects.create(
            indicator=self.indicator, period_start_date=today, period_end_date=end,
            status=IndicatorPoint.Status.TOBEEVALUATED,
        )
        self.control = Control.objects.create(title='Navigation control')
        ControlPoint.objects.filter(control=self.control).delete()
        self.cp = ControlPoint.objects.create(
            control=self.control, period_start_date=today, period_end_date=end,
            status=ControlPoint.Status.TOBEEVALUATED,
        )
        self.ip_url = reverse('conformity:indicatorpoint_form', args=[self.ip.pk])
        self.cp_url = reverse('conformity:controlpoint_form', args=[self.cp.pk])

    def from_home(self, url):
        return f"{url}?{urlencode({'return_to': self.home})}"

    def test_home_links_and_back_cancel_preserve_origin(self):
        home = self.client.get(self.home)
        for url in (self.ip_url, self.cp_url):
            self.assertContains(home, self.from_home(url))
            response = self.client.get(self.from_home(url))
            self.assertContains(response, 'aria-label="Back to Home"')
            self.assertContains(response, f'name="return_to" value="{self.home}"')
            self.assertEqual(response.context['return_url'], self.home)

    def test_save_returns_home_and_refreshes_pending_items(self):
        for url, data in ((self.ip_url, {'value': 90}), (self.cp_url, {'status': 'OK'})):
            response = self.client.post(self.from_home(url), {**data, 'action': 'save'}, follow=True)
            self.assertRedirects(response, self.home)
            self.assertNotContains(response, self.from_home(url))

    def test_save_stay_keeps_context_after_evaluation(self):
        for point, route, data in ((self.ip, 'indicatorpoint_form', {'value': 90}),
                                  (self.cp, 'controlpoint_form', {'status': 'OK'})):
            url = reverse(f'conformity:{route}', args=[point.pk])
            response = self.client.post(self.from_home(url), {**data, 'action': 'save_stay'})
            self.assertRedirects(response, contextual_url(f'conformity:{route}', point.pk, return_url=self.home))
            self.assertContains(self.client.get(response.url), 'aria-label="Back to Home"')

    def test_invalid_submission_keeps_origin_and_invalid_return_uses_fallback(self):
        response = self.client.post(self.from_home(self.ip_url), {'value': 101})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['return_url'], self.home)
        response = self.client.post(self.ip_url, {'value': 90, 'return_to': '//evil.example/'})
        self.assertRedirects(response, reverse('conformity:indicator_index'))

    def test_direct_control_access_keeps_original_navigation(self):
        response = self.client.get(self.cp_url)
        self.assertContains(response, 'aria-label="Back to control"')
        self.assertNotContains(response, 'name="return_to"')
        response = self.client.post(self.cp_url, {'status': 'OK'})
        self.assertRedirects(response, reverse('conformity:control_index'))

    def test_return_preserves_filtered_list_and_post_context_precedence(self):
        origin = reverse('conformity:indicator_index') + '?name=Navigation&page=2'
        url = contextual_url('conformity:indicatorpoint_form', self.ip.pk, return_url=origin)
        response = self.client.get(url)
        self.assertEqual(response.context['return_url'], origin)
        self.assertContains(response, 'aria-label="Back to previous page"')
        response = self.client.post(url, {'value': 90, 'return_to': origin})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, origin)

    def test_stale_evaluations_preserve_context_without_mutation(self):
        self.ip.value = 90
        self.ip.save()
        self.cp.status = ControlPoint.Status.COMPLIANT
        self.cp.save()
        for url, data in ((self.ip_url, {'value': 50}), (self.cp_url, {'status': 'NOK'})):
            response = self.client.post(self.from_home(url), data)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.context['return_url'], self.home)
        self.ip.refresh_from_db()
        self.cp.refresh_from_db()
        self.assertEqual(self.ip.value, 90)
        self.assertEqual(self.cp.status, ControlPoint.Status.COMPLIANT)

    def test_indicator_direct_access_keeps_original_navigation(self):
        self.assertContains(self.client.get(self.ip_url), 'aria-label="Back to indicator"')
        self.assertRedirects(self.client.post(self.ip_url, {'value': 90}), reverse('conformity:indicator_index'))
