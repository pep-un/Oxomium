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
        incomplete = Conformity.objects.create(organization=self.org, requirement=None)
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

    def test_related_objects_are_scoped_and_findings_are_direct(self):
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
        indirect_finding = Finding.objects.create(audit=audit, short_description="Indirect finding only")
        finding.conformity.add(self.conformity)
        action.associated_findings.add(indirect_finding, foreign_finding)
        other_action.associated_findings.add(wrong_path_finding)
        response = self.client.get(self.url)
        self.assertContains(response, "Associated findings")
        self.assertNotContains(response, "Findings linked through actions")
        for value in ("Linked action", "(Inactive)", "Linked control", "Linked indicator", "Linked finding"):
            self.assertContains(response, value)
        for value in ("Foreign action", "Foreign control", "Foreign indicator", "Foreign finding",
                      "Finding via foreign action", "Unrelated action", "Indirect finding only"):
            self.assertNotContains(response, value)
        self.assertEqual(list(response.context["associated_findings"]), [finding])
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

    def test_sidebar_layout_and_equal_width_creation_links(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'class="col-12 col-lg-8"')
        self.assertContains(response, '<aside class="col-12 col-lg-4" aria-label="Associated objects">')
        for route, label in (
            ("action_create", "Register a corrective action"),
            ("control_create", "Register a control"),
            ("indicator_create", "Register an indicator"),
            ("finding_create", "Register a finding"),
        ):
            with self.subTest(route=route):
                url = reverse(f"conformity:{route}")
                self.assertContains(
                    response,
                    f'class="btn btn-success btn-sm w-100" href="{url}?conformity={self.conformity.pk}"',
                )
                self.assertContains(response, label)

    def test_indicator_creation_preserves_conformity_and_organization(self):
        url = f"{reverse('conformity:indicator_create')}?conformity={self.conformity.pk}"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertEqual(form.initial["conformity"], [self.conformity])
        self.assertEqual(form.initial["organization"], self.org.pk)
        self.assertTrue(form.fields["conformity"].disabled)
        self.assertTrue(form.fields["organization"].disabled)

        response = self.client.post(url, {
            "name": "Indicator registered from conformity",
            "worst": 0, "critical": 20, "warning": 80, "best": 100,
            "frequency": Indicator.Frequency.QUARTERLY,
            "responsible": self.user.pk,
            "organization": self.other_org.pk,
            "conformity": [self.root.pk],
            "action": "save",
        })
        indicator = Indicator.objects.get(name="Indicator registered from conformity")
        self.assertRedirects(response, reverse("conformity:indicator_index"))
        self.assertEqual(indicator.organization, self.org)
        self.assertEqual(list(indicator.conformity.all()), [self.conformity])
        self.assertContains(self.client.get(self.url), indicator.name)

    def test_indicator_creation_rejects_invalid_conformity_context(self):
        url = reverse("conformity:indicator_create")
        for value in ("invalid", "1.5", "999999999"):
            for method in ("get", "post"):
                with self.subTest(value=value, method=method):
                    self.assertEqual(getattr(self.client, method)(f"{url}?conformity={value}").status_code, 404)
        form = self.client.get(url).context["form"]
        self.assertFalse(form.fields["organization"].disabled)
        self.assertFalse(form.fields["conformity"].disabled)

    def test_long_detail_title_keeps_edit_in_non_wrapping_header(self):
        title = "A long requirement title " * 5
        Requirement.objects.filter(pk=self.conformity.requirement_id).update(title=title)
        response = self.client.get(self.url)
        self.assertContains(response, title.strip())
        self.assertContains(
            response, 'class="detail-header d-flex flex-nowrap align-items-center justify-content-between gap-2 w-100"',
        )
        self.assertContains(
            response, 'class="detail-header-title d-flex flex-wrap flex-grow-1 align-items-center gap-2"',
        )
        edit_url = reverse("conformity:conformity_form", args=[self.conformity.pk])
        self.assertContains(
            response, f'href="{edit_url}" class="btn btn-primary flex-shrink-0 detail-edit-link"', count=1,
        )

    def test_contextual_finding_creation_and_audit_scope(self):
        audit = Audit.objects.create(name="Local audit", organization=self.org, auditor="Auditor")
        foreign = Audit.objects.create(name="Foreign audit", organization=self.other_org, auditor="Auditor")
        url = f"{reverse('conformity:finding_create')}?conformity={self.conformity.pk}"
        form = self.client.get(url).context["form"]
        self.assertTrue(form.fields["conformity"].disabled)
        self.assertEqual(form.initial["conformity"], [self.conformity])
        self.assertIn(audit, form.fields["audit"].queryset)
        self.assertNotIn(foreign, form.fields["audit"].queryset)
        data = {
            "short_description": "Direct finding", "severity": Finding.Severity.MAJOR,
            "audit": foreign.pk, "conformity": [self.root.pk], "action": "save",
        }
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertIn("audit", response.context["form"].errors)
        self.assertFalse(Finding.objects.filter(short_description="Direct finding").exists())
        data["audit"] = audit.pk
        response = self.client.post(url, data)
        finding = Finding.objects.get(short_description="Direct finding")
        self.assertRedirects(response, reverse("conformity:finding_detail", args=[finding.pk]))
        self.assertEqual(list(finding.conformity.all()), [self.conformity])
        self.assertContains(self.client.get(self.url), finding.short_description)
        self.assertContains(self.client.get(finding.get_absolute_url()), self.url)

    def test_finding_creation_rejects_parent_and_foreign_conformity(self):
        url = reverse("conformity:finding_create")
        self.assertEqual(self.client.get(url, {"conformity": self.root.pk}).status_code, 404)
        self.assertEqual(self.client.get(url, {"conformity": "invalid"}).status_code, 404)
        audit = Audit.objects.create(organization=self.other_org, auditor="Auditor")
        response = self.client.post(url, {
            "short_description": "Wrong organization", "severity": Finding.Severity.MAJOR,
            "audit": audit.pk, "conformity": [self.conformity.pk], "action": "save",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("conformity", response.context["form"].errors)
        self.assertFalse(Finding.objects.filter(short_description="Wrong organization").exists())
