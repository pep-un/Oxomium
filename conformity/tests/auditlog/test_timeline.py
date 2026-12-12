from datetime import timedelta
from html import unescape
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from auditlog.models import LogEntry
from constance.test import override_config
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from conformity.audit_correlation import CID_PREFIX, get_cid
from conformity.models import Control, ControlPoint, Framework, IndicatorPoint, Organization, Requirement
from conformity.services.audit_history import history_queryset, page_events


class AuditTimelineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser(username='timeline-admin', email='admin@example.com')
        cls.other_user = get_user_model().objects.create_user(username='timeline-reader')
        cls.org = Organization.objects.create(name='Timeline organization')
        cls.other_org = Organization.objects.create(name='Other timeline organization')
        cls.framework = Framework.objects.create(name='Timeline framework')
        Requirement.objects.create(framework=cls.framework, code='ROOT')
        cls.control = Control.objects.create(title='Timeline control', organization=cls.org)
        LogEntry.objects.all().delete()

    def setUp(self):
        self.client.force_login(self.admin)
        self.ct = ContentType.objects.get_for_model(Organization)
        self.url = reverse('conformity:audit_timeline', args=[self.ct.pk, self.org.pk])
        self.identity = [self.ct.pk, str(self.org.pk)]

    def record(self, obj=None, action=1, actor=None, changes=None, cid=None, timestamp=None):
        obj = obj or self.org
        return LogEntry.objects.create(
            content_type=ContentType.objects.get_for_model(obj), object_pk=str(obj.pk),
            object_id=obj.pk, object_repr=str(obj), action=action, actor=actor,
            changes=changes or {'name': ['Before', 'After']}, cid=cid,
            timestamp=timestamp or timezone.now(),
        )

    def test_generic_shell_is_deferred_and_excludes_forms(self):
        for route, obj in (('organization_detail', self.org), ('control_detail', self.control)):
            self.record(obj, changes={'description': ['Old', 'Hidden until loaded']})
            response = self.client.get(reverse('conformity:' + route, args=[obj.pk]))
            self.assertContains(response, 'data-audit-timeline')
            self.assertNotContains(response, 'Hidden until loaded')
            url = reverse('conformity:audit_timeline', args=[ContentType.objects.get_for_model(obj).pk, obj.pk])
            self.assertContains(response, url)
            self.assertContains(self.client.get(url), 'Hidden until loaded')
        response = self.client.get(reverse('conformity:organization_form', args=[self.org.pk]))
        self.assertNotContains(response, 'data-audit-timeline')
        point = ControlPoint.objects.filter(control=self.control).first()
        self.assertIsNotNone(point)
        self.assertNotContains(self.client.get(reverse('conformity:controlpoint_form', args=[point.pk])),
                               'data-audit-timeline')

    def test_permissions_and_unsupported_models(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.other_user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertNotContains(self.client.get(reverse('conformity:organization_detail', args=[self.org.pk])),
                               'data-audit-timeline')
        self.client.force_login(self.admin)
        for model in (ControlPoint, IndicatorPoint):
            url = reverse('conformity:audit_timeline', args=[ContentType.objects.get_for_model(model).pk, 1])
            self.assertEqual(self.client.get(url).status_code, 404)
        missing = reverse('conformity:audit_timeline', args=[self.ct.pk, 999999])
        self.assertEqual(self.client.get(missing).status_code, 404)

    def test_isolation_multifield_and_escaping(self):
        self.record(changes={'name': ['Old', '<script>alert(1)</script>'],
                             'description': ['Before', 'After description'],
                             'password': ['old-secret', 'new-secret']}, actor=self.admin)
        self.record(self.other_org, changes={'name': ['Before', 'Other secret']})
        self.record(self.framework, changes={'name': ['Before', 'Framework secret']})
        response = self.client.get(self.url)
        self.assertEqual(len(response.context['events']), 1)
        self.assertContains(response, 'After description')
        self.assertContains(response, '&lt;script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')
        self.assertNotContains(response, 'new-secret')
        self.assertNotContains(response, 'Other secret')
        self.assertNotContains(response, 'Framework secret')

    def test_single_form_correlates_scalar_and_m2m_and_resets_cid(self):
        url = reverse('conformity:organization_form', args=[self.org.pk])
        data = {'name': 'Renamed timeline organization', 'administrative_id': 'A',
                'description': '', 'applicable_frameworks': [self.framework.pk]}
        self.assertEqual(self.client.post(url, data, HTTP_X_CORRELATION_ID='client-id').status_code, 302)
        logs = list(LogEntry.objects.get_for_object(self.org))
        self.assertGreaterEqual(len(logs), 2)
        cids = {entry.cid for entry in logs}
        self.assertEqual(len(cids), 1)
        first = cids.pop()
        self.assertTrue(first.startswith(CID_PREFIX))
        self.assertIsNone(get_cid())
        self.assertEqual(len(self.client.get(self.url).context['events']), 1)
        self.assertEqual(self.client.post(url, {**data, 'administrative_id': 'B'},
                                          HTTP_X_CORRELATION_ID='client-id').status_code, 302)
        self.assertEqual(len(self.client.get(self.url).context['events']), 2)

    def test_legacy_same_cid_and_timestamp_are_not_grouped(self):
        now = timezone.now()
        self.record(cid='legacy-client-id', timestamp=now)
        self.record(cid='legacy-client-id', timestamp=now)
        self.assertEqual(len(self.client.get(self.url).context['events']), 2)

    def test_pagination_snapshot_and_old_records(self):
        old = timezone.now() - timedelta(days=2000)
        for index in range(25):
            self.record(timestamp=old + timedelta(seconds=index),
                        changes={'name': ['Before', f'Event {index}']})
        first = self.client.get(self.url)
        self.assertEqual(len(first.context['events']), 10)
        self.record(changes={'name': ['Before', 'New concurrent event']})
        second = self.client.get(self.url, {'cursor': first.context['next_cursor']})
        third = self.client.get(self.url, {'cursor': second.context['next_cursor']})
        self.assertEqual(len(second.context['events']), 10)
        self.assertEqual(len(third.context['events']), 5)
        self.assertFalse(third.context['next_cursor'])
        self.assertTrue(second.context['append'])
        values = [event['changes'][0]['after'] for page in (first, second, third)
                  for event in page.context['events']]
        self.assertEqual(values, [f'Event {index}' for index in reversed(range(25))])
        self.assertEqual(self.client.get(self.url, {'cursor': 'bad'}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {'cursor': first.context['next_cursor'],
                                                     'types_present': '1', 'action': ['1']}).status_code, 400)

    @override_config(AUDIT_TIMELINE_PAGE_SIZE=15)
    def test_configured_batch_size_and_group_before_pagination(self):
        for index in range(17):
            cid = CID_PREFIX + str(index)
            self.record(cid=cid)
            self.record(cid=cid)
        first = self.client.get(self.url)
        self.assertEqual(len(first.context['events']), 15)
        self.assertTrue(all(len(event['changes']) == 2 for event in first.context['events']))
        second = self.client.get(self.url, {'cursor': first.context['next_cursor']})
        self.assertEqual(len(second.context['events']), 2)

    def test_combined_filters_and_full_history(self):
        cid = CID_PREFIX + 'creation'
        self.record(action=0, actor=self.admin, cid=cid, changes={'name': [None, 'Created name']})
        self.record(action=1, actor=self.admin, cid=cid, changes={'description': ['Old', 'Created relation']})
        self.record(action=1, actor=self.other_user, changes={'name': ['Old', 'Excluded actor']})
        self.record(action=2, actor=self.admin, changes={'name': ['Excluded type', None]})
        self.record(action=1, actor=None, changes={'name': ['Old', 'Unknown actor change']})
        response = self.client.get(self.url, {'types_present': '1', 'action': ['0', '1'],
                                              'authors_present': '1', 'actor': [str(self.admin.pk), 'unknown']})
        self.assertEqual(len(response.context['events']), 2)
        self.assertContains(response, 'Created relation')
        self.assertContains(response, 'Unknown actor change')
        self.assertNotContains(response, 'Excluded actor')
        self.assertNotContains(response, 'Excluded type')
        target = unescape(response.context['full_url'])
        query = parse_qs(urlsplit(target).query)
        self.assertEqual(query['action'], ['0', '1'])
        self.assertCountEqual(query['actor'], [str(self.admin.pk), 'unknown'])
        full = self.client.get(target)
        self.assertEqual(full.status_code, 200)
        self.assertContains(full, 'Created relation')
        self.assertContains(full, 'Unknown actor change')
        self.assertNotContains(full, 'Excluded actor')
        self.assertNotContains(full, 'Excluded type')
        self.client.force_login(self.other_user)
        self.assertNotContains(self.client.get(target), 'Created relation')

    def test_empty_invalid_filters_and_bounded_queries(self):
        self.assertContains(self.client.get(self.url), 'No matching history.')
        self.record()
        for data in ({'types_present': '1'}, {'authors_present': '1'}):
            self.assertContains(self.client.get(self.url, data), 'No matching history.')
        self.assertEqual(self.client.get(self.url, {'types_present': '1', 'action': '3'}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {'authors_present': '1', 'actor': '999999'}).status_code, 400)
        queryset = history_queryset(self.ct, self.org.pk)
        # Exclude configuration lookup; one snapshot, one group, one entry query.
        with patch('conformity.services.audit_history.batch_size', return_value=10):
            with self.assertNumQueries(3):
                events, _ = page_events(queryset, None, None, '', self.identity)
        self.assertEqual(len(events), 1)
