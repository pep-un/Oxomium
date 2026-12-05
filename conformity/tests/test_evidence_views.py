from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from conformity.models import Conformity, Evidence, Framework, Organization, Requirement


class EvidenceManagementViewTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username='evidence-manager')
        self.client.force_login(user)
        self.organization = Organization.objects.create(name='Evidence view org')
        framework = Framework.objects.create(name='Evidence view framework')
        requirement = Requirement.objects.create(framework=framework, code='REQ')
        self.conformity = Conformity.objects.create(
            organization=self.organization,
            requirement=requirement,
        )
        self.evidence = Evidence.objects.create(
            title='Existing evidence',
            type=Evidence.Type.DOCUMENT,
            status=Evidence.Status.PENDING,
            organization=self.organization,
        )
        self.evidence.conformity.add(self.conformity)

    def test_index_uses_shared_toolbar_and_navigation_contains_evidence(self):
        response = self.client.get(reverse('conformity:evidence_index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="d-flex flex-wrap gap-2 align-items-center mb-3 list-toolbar"')
        self.assertContains(response, 'href="' + reverse('conformity:evidence_create') + '"')
        self.assertContains(response, '<a class="nav-link" href="/evidence/">')
        self.assertContains(response, 'Existing evidence')
        self.assertContains(response, 'Documentary proof')

    def test_index_filters_evidence_by_title(self):
        response = self.client.get(
            reverse('conformity:evidence_index'),
            {'title': 'missing'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No results match the active filters.')
        self.assertNotContains(response, 'Existing evidence')

    def test_create_and_update_evidence(self):
        create_response = self.client.post(
            reverse('conformity:evidence_create'),
            {
                'title': 'New evidence',
                'description': 'Collected during the review',
                'type': Evidence.Type.EXPERT,
                'status': Evidence.Status.COMPLIANT,
                'organization': self.organization.pk,
                'conformity': [self.conformity.pk],
                'evidence_date': '2026-12-05',
            },
        )
        self.assertRedirects(create_response, reverse('conformity:evidence_index'))
        created = Evidence.objects.get(title='New evidence')
        self.assertEqual(list(created.conformity.all()), [self.conformity])

        update_response = self.client.post(
            reverse('conformity:evidence_form', args=[created.pk]),
            {
                'title': 'Updated evidence',
                'description': 'Updated review details',
                'type': Evidence.Type.EXPERT,
                'status': Evidence.Status.NONCOMPLIANT,
                'organization': self.organization.pk,
                'conformity': [self.conformity.pk],
                'evidence_date': '2026-12-05',
            },
        )
        self.assertRedirects(update_response, reverse('conformity:evidence_index'))
        created.refresh_from_db()
        self.assertEqual(created.title, 'Updated evidence')
        self.assertEqual(created.status, Evidence.Status.NONCOMPLIANT)
