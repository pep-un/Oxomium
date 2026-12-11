from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from conformity.models import Action, Audit, Conformity, Control, Finding, Framework, Indicator, Organization, Requirement


class ConformityDetailTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="detail-user")
        cls.org = Organization.objects.create(name="Detail organization")
        cls.other_org = Organization.objects.create(name="Other organization")
        cls.framework = Framework.objects.create(name="Detail framework")
        root = Requirement.objects.create(framework=cls.framework, code="ROOT", title="Root")
        leaf = Requirement.objects.create(
            framework=cls.framework, code="A", title="Assessment title",
            description="Requirement description", parent=root,
        )
        cls.root = Conformity.objects.create(organization=cls.org, requirement=root)
        cls.conformity = Conformity.objects.create(
            organization=cls.org, requirement=leaf, responsible=cls.user, comment="Assessment comment",
        )
        cls.url = reverse("conformity:conformity_detail", args=[cls.conformity.pk])
        cls.review_url = reverse("conformity:conformity_detail_index", args=[cls.org.pk, cls.framework.pk])

    def setUp(self):
        self.client.force_login(self.user)

    def test_authentication_and_missing_object(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"{reverse('login')}?next={self.url}")
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("conformity:conformity_detail", args=[999999])).status_code, 404)
        # Organization remains nullable; requirement is now mandatory.
        incomplete = Conformity.objects.create(organization=None, requirement=self.conformity.requirement)
        self.assertEqual(self.client.get(reverse("conformity:conformity_detail", args=[incomplete.pk])).status_code, 404)

    def test_read_only_detail_and_legacy_edit_link(self):
        Conformity.objects.filter(pk=self.conformity.pk).update(
            status=0, status_last_update=timezone.now(), status_justification=Conformity.StatusJustification.CONTROL,
        )
        response = self.client.get(self.url)
        for value in ("Assessment title", "Requirement description", "Assessment comment",
                      "Detail organization", "Detail framework", "detail-user",
                      "Conformity: 0 %", "From successful control"):
            self.assertContains(response, value)
        self.assertContains(response, reverse("conformity:conformity_form", args=[self.conformity.pk]))
        self.assertContains(response, self.review_url)
        self.assertEqual(self.client.post(self.url, {"status": 100}).status_code, 405)
        self.conformity.refresh_from_db()
        self.assertEqual(self.conformity.status, 0)

    def test_unassessed_and_non_applicable_states(self):
        self.assertContains(self.client.get(self.url), "Conformity: Not evaluated")
        Conformity.objects.filter(pk=self.conformity.pk).update(applicable=False, status=100)
        response = self.client.get(self.url)
        self.assertContains(response, "Conformity: Not applicable")
        self.assertNotContains(response, "Conformity: 100 %")

    def test_related_objects_are_scoped_and_findings_are_indirect(self):
        action = Action.objects.create(title="Linked action", organization=self.org)
        action.associated_conformity.add(self.conformity)
        Action.objects.filter(pk=action.pk).update(active=False)
        duplicate_action = Action.objects.create(title="Second action", organization=self.org)
        duplicate_action.associated_conformity.add(self.conformity)
        other_action = Action.objects.create(title="Foreign action", organization=self.other_org)
        other_action.associated_conformity.add(self.conformity)
        Action.objects.create(title="Unrelated action", organization=self.org)
        control = Control.objects.create(title="Linked control", organization=self.org)
        control.conformity.add(self.conformity)
        other_control = Control.objects.create(title="Foreign control", organization=self.other_org)
        other_control.conformity.add(self.conformity)
        indicator = Indicator.objects.create(name="Linked indicator", organization=self.org, responsible=self.user)
        indicator.conformity.add(self.conformity)
        other_indicator = Indicator.objects.create(name="Foreign indicator", organization=self.other_org, responsible=self.user)
        other_indicator.conformity.add(self.conformity)
        audit = Audit.objects.create(organization=self.org, auditor="Auditor")
        other_audit = Audit.objects.create(organization=self.other_org, auditor="Other auditor")
        finding = Finding.objects.create(audit=audit, short_description="Linked finding")
        foreign_finding = Finding.objects.create(audit=other_audit, short_description="Foreign finding")
        wrong_path_finding = Finding.objects.create(audit=audit, short_description="Finding via foreign action")
        action.associated_findings.add(finding, foreign_finding)
        duplicate_action.associated_findings.add(finding)
        other_action.associated_findings.add(wrong_path_finding)
        response = self.client.get(self.url)
        self.assertContains(response, "Findings linked through actions")
        self.assertContains(response, "not direct conformity evidence")
        for value in ("Linked action", "(Inactive)", "Linked control", "Linked indicator", "Linked finding"):
            self.assertContains(response, value)
        for value in ("Foreign action", "Foreign control", "Foreign indicator", "Foreign finding",
                      "Finding via foreign action", "Unrelated action"):
            self.assertNotContains(response, value)
        self.assertEqual(list(response.context["related_findings"]), [finding])
        for route, obj in (("action_form", action), ("control_detail", control),
                           ("indicator_detail", indicator), ("finding_detail", finding)):
            self.assertContains(response, reverse(f"conformity:{route}", args=[obj.pk]))

    def test_review_entry_points_and_audit_link(self):
        review = self.client.get(self.review_url)
        self.assertContains(review, self.url)
        self.assertContains(review, reverse("conformity:conformity_detail", args=[self.root.pk]))
        self.assertContains(review, reverse("conformity:conformity_form", args=[self.conformity.pk]))
        response = self.client.get(self.url)
        content_type_id = ContentType.objects.get_for_model(Conformity).pk
        self.assertContains(
            response, f"{reverse('conformity:auditlog_index')}?content_type={content_type_id}&amp;object_pk={self.conformity.pk}",
        )
