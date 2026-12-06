from django.contrib.auth import get_user_model
from datetime import date

from django.test import RequestFactory, TestCase
from django.urls import reverse

from conformity.forms import ActionForm, ControlForm, FindingForm
from conformity.models import (
    Action, Audit, Conformity, Control, ControlPoint, Finding, Framework, Organization,
    Requirement,
)
from conformity.views import ActionCreateView, ControlCreateView, FindingCreateView


class FindingCreateViewTest(TestCase):
    def test_invalid_audit_query_parameter_returns_404(self):
        user = get_user_model().objects.create_user(username="invalid_audit")
        self.client.force_login(user)
        url = reverse('conformity:finding_create')

        for audit_id in ('abc', '1.5', ' ', '999999999999999999999999999999'):
            for method in ('get', 'post'):
                with self.subTest(audit_id=audit_id, method=method):
                    response = getattr(self.client, method)(f"{url}?audit={audit_id}")
                    self.assertEqual(response.status_code, 404)
        self.assertFalse(Finding.objects.exists())

    def test_audit_query_parameter_prefills_and_locks_audit(self):
        organization = Organization.objects.create(name="Test organization")
        audit = Audit.objects.create(organization=organization, auditor="Test auditor")
        request = RequestFactory().get("/finding/create", {"audit": audit.pk})

        view = FindingCreateView()
        view.setup(request)
        initial = view.get_initial()
        form = FindingForm(initial=initial)

        self.assertEqual(initial["audit"], audit)
        self.assertEqual(initial["organization"], organization)
        self.assertTrue(form.fields["audit"].disabled)
        self.assertTrue(form.fields["organization"].disabled)

        different_organization = Organization.objects.create(name="Unselected organization")
        different_audit = Audit.objects.create(
            organization=different_organization, auditor="Unselected auditor"
        )
        submitted = FindingForm(
            data={
                "audit": different_audit.pk,
                "organization": different_organization.pk,
                "short_description": "New finding",
                "severity": Finding.Severity.OBSERVATION,
            },
            initial=initial,
        )
        self.assertTrue(submitted.is_valid(), submitted.errors)
        self.assertEqual(submitted.cleaned_data["audit"], audit)
        self.assertEqual(submitted.cleaned_data["organization"], organization)

    def test_existing_finding_can_change_audit(self):
        organization = Organization.objects.create(name="Editable finding organization")
        original = Audit.objects.create(organization=organization, auditor="Original auditor")
        replacement = Audit.objects.create(organization=organization, auditor="New auditor")
        finding = Finding.objects.create(audit=original, short_description="Finding to move")

        form = FindingForm(instance=finding)
        self.assertFalse(form.fields["audit"].disabled)
        self.assertNotIn("organization", form.fields)

        form = FindingForm(
            data={
                "audit": replacement.pk,
                "short_description": finding.short_description,
                "severity": finding.severity,
            },
            instance=finding,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().audit, replacement)


