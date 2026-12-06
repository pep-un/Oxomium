from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, RequestFactory
from django.urls import reverse
from django.utils import timezone
from constance.test import override_config

from conformity import views
from conformity.models import (
    Organization, Framework, Requirement, Conformity,
    Audit, Action, Finding, Control, ControlPoint, Attachment, Indicator, IndicatorPoint
)
from conformity.views import ConformityUpdateView

User = get_user_model()


class BaseDataMixin:
    """
    Base mixin for preparing minimal test data.
    Key points:
      - Do NOT set `name` on Requirement (it is globally unique).
      - Instead, set `code` and let model signals build the unique `name`.
      - Each subclass must override FRAMEWORK_NAME to avoid collisions.
    """

    FRAMEWORK_NAME = "FW-BASE"

    def setUp(self):
        super().setUp()
        self.factory = RequestFactory()

        # User
        self.user = User.objects.create_user(username="user1", password="p@ss")

        # Framework and Organization
        self.fw = Framework.objects.create(
            name=self.FRAMEWORK_NAME,  # unique per test class
            publish_by="ISO",
            version=1,
        )
        self.org = Organization.objects.create(name="Org-A")

        # Minimal MPTT tree (root + 2 children).
        # Use `code` only, let model compute `name`.
        self.req_root = Requirement.objects.create(
            code="ROOT", title="Root", framework=self.fw, parent=None, order=1
        )
        self.req_a = Requirement.objects.create(
            code="A", title="A", framework=self.fw, parent=self.req_root, order=1
        )
        self.req_b = Requirement.objects.create(
            code="B", title="B", framework=self.fw, parent=self.req_root, order=2
        )

        # Conformities
        self.c_root = Conformity.objects.create(
            organization=self.org, requirement=self.req_root
        )
        self.c_a = Conformity.objects.create(
            organization=self.org, requirement=self.req_a, responsible=self.user
        )
        self.c_b = Conformity.objects.create(
            organization=self.org, requirement=self.req_b
        )

        # Audit and Findings
        self.audit = Audit.objects.create(
            organization=self.org,
            auditor="Auditor Inc.",
            report_date=timezone.now().date(),
        )
        self.find_obs = Finding.objects.create(
            audit=self.audit,
            short_description="Obs",
            severity=Finding.Severity.OBSERVATION,
        )
        self.find_maj_arch = Finding.objects.create(
            audit=self.audit,
            short_description="MajA",
            severity=Finding.Severity.MAJOR,
            archived=True,
        )

        # Actions
        self.act1 = Action.objects.create(
            title="Act1", owner=self.user, organization=self.org
        )
        self.act2 = Action.objects.create(
            title="Act2", organization=self.org
        )

        # Controls and ControlPoints
        self.ctrl_q = Control.objects.create(
            title="CtrlQ",
            organization=self.org,
            frequency=Control.Frequency.QUARTERLY,
            level=Control.Level.FIRST,
        )
        self.cp = ControlPoint.objects.create(
            control=self.ctrl_q,
            period_start_date=timezone.now().date().replace(month=1, day=1),
            period_end_date=timezone.now().date().replace(month=12, day=31),
            status=ControlPoint.Status.TOBEEVALUATED,
        )


class LoginRequired(BaseDataMixin, TestCase):
    FRAMEWORK_NAME = "FW-LoginRequired"

    def test_home_requires_login(self):
        """HomeView should redirect unauthenticated users."""
        request = self.factory.get("/")
        request.user = mock.Mock(is_authenticated=False)
        response = views.HomeView.as_view()(request)
        self.assertIn(response.status_code, (301, 302))


class HomeViewContext(BaseDataMixin, TestCase):
    FRAMEWORK_NAME = "FW-HomeView"

    def test_context_lists_and_filters(self):
        """HomeView context must contain expected lists and proper filters."""
        request = self.factory.get("/home")
        request.user = self.user
        resp = views.HomeView.as_view()(request)
        self.assertEqual(resp.status_code, 200)

        ctx = resp.context_data
        self.assertIn("conformity_list", ctx)
        # Only root conformity should be in level=0 list
        self.assertIn(self.c_root, list(ctx["conformity_list"]))
        self.assertNotIn(self.c_a, list(ctx["conformity_list"]))
        self.assertIn(self.act1, list(ctx["my_action"]))
        self.assertIn(self.c_a, list(ctx["my_conformity"]))
        self.assertIn(self.cp, list(ctx["cp_list"]))


class FindingIndexView(BaseDataMixin, TestCase):
    FRAMEWORK_NAME = "FW-FindingIndex"

    def test_queryset_filters_severity_and_archived(self):
        """FindingIndexView should exclude archived findings."""
        request = self.factory.get("/findings")
        request.user = self.user
        resp = views.FindingIndexView.as_view()(request)
        self.assertEqual(resp.status_code, 200)

        qs = list(resp.context_data["object_list"])
        self.assertIn(self.find_obs, qs)
        self.assertNotIn(self.find_maj_arch, qs)


class ConformityIndexViews(BaseDataMixin, TestCase):
    FRAMEWORK_NAME = "FW-ConformityIndex"

    def test_conformity_index_queryset_level0(self):
        """ConformityIndexView must only return level=0 conformities."""
        request = self.factory.get("/conformities")
        request.user = self.user
        resp = views.ConformityIndexView.as_view()(request)
        self.assertEqual(resp.status_code, 200)
        objs = list(resp.context_data["object_list"])
        self.assertEqual(objs, [self.c_root])

    def test_progress_bar_shows_zero_when_not_yet_evaluated(self):
        self.client.force_login(self.user)
        url = reverse('conformity:conformity_index')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'style="width: 0%"')
        self.assertContains(response, 'aria-valuenow="0"')
        self.assertNotContains(response, 'None%')

        self.c_root.status = 80
        self.c_root.save(update_fields=['status'])
        response = self.client.get(url)
        self.assertContains(response, 'style="width: 80%"')
        self.assertContains(response, 'aria-valuenow="80"')

    def test_conformity_detail_index_queryset_scoped(self):
        """ConformityDetailIndexView must filter by org and framework (pol)."""
        request = self.factory.get("/conformities/detail")
        request.user = self.user
        resp = views.ConformityDetailIndexView.as_view()(request, org=self.org.id, pol=self.fw.id)
        self.assertEqual(resp.status_code, 200)
        objs = list(resp.context_data["object_list"])
        self.assertEqual(objs, [self.c_root])

    def test_conformity_detail_returns_404_without_review(self):
        """An organization/framework without conformities must return a 404."""
        other_framework = Framework.objects.create(name="FW-No-Conformity")
        self.client.force_login(self.user)
        url = reverse(
            "conformity:conformity_detail_index",
            kwargs={"org": self.org.id, "pol": other_framework.id},
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)

class ConformitySaveNextTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username="u1", password="p")
        self.org = Organization.objects.create(name="Org-SaveNext")
        self.fw = Framework.objects.create(name="FW-SaveNext")
        self.root = Requirement.objects.create(framework=self.fw, code="R")
        self.a = Requirement.objects.create(framework=self.fw, code="A", parent=self.root, order=1)
        self.b = Requirement.objects.create(framework=self.fw, code="B", parent=self.root, order=2)
        # Conformities for A and B (root is auto via signals in ton setup, sinon crée-les)
        self.ca = Conformity.objects.create(organization=self.org, requirement=self.a)
        self.cb = Conformity.objects.create(organization=self.org, requirement=self.b)

    def test_save_next_redirects_to_sibling(self):
        # Simulate POST with "save_next"
        url = reverse("conformity:conformity_form", args=[self.ca.pk])
        data = {"status": 100, "applicable": True, "action": "save_next"}
        request = self.factory.post(url, data=data)
        request.user = self.user

        resp = ConformityUpdateView.as_view()(request, pk=self.ca.pk)
        self.assertIn(resp.status_code, (301, 302))
        self.assertIn(str(self.cb.pk), resp.url, "Should redirect to the next sibling conformity")

    def test_save_next_no_sibling_falls_back(self):
        # Remove B so A has no next sibling -> should behave like normal valid POST (redirect to success_url)
        self.cb.delete()
        url = reverse("conformity:conformity_form", args=[self.ca.pk])
        data = {"status": 0, "applicable": True, "action": "save_next"}
        request = self.factory.post(url, data=data)
        request.user = self.user

        resp = ConformityUpdateView.as_view()(request, pk=self.ca.pk)
        self.assertIn(resp.status_code, (301, 302), "Should still redirect (normal success flow)")

class SharedUxComponentsTests(BaseDataMixin, TestCase):
    FRAMEWORK_NAME = "FW-SharedUx"

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_crud_forms_use_shared_footer_toolbar(self):
        indicator = Indicator.objects.create(
            name="Toolbar indicator",
            responsible=self.user,
            organization=self.org,
        )
        indicator_point = IndicatorPoint.objects.create(
            indicator=indicator,
            period_start_date=timezone.localdate(),
            period_end_date=timezone.localdate(),
        )
        form_urls = (
            reverse("conformity:audit_form", args=[self.audit.pk]),
            reverse("conformity:finding_form", args=[self.find_obs.pk]),
            reverse("conformity:organization_form", args=[self.org.pk]),
            reverse("conformity:action_form", args=[self.act1.pk]),
            reverse("conformity:control_form", args=[self.ctrl_q.pk]),
            reverse("conformity:controlpoint_form", args=[self.cp.pk]),
            reverse("conformity:conformity_form", args=[self.c_a.pk]),
            reverse("conformity:indicator_form", args=[indicator.pk]),
            reverse("conformity:indicatorpoint_form", args=[indicator_point.pk]),
        )

        for url in form_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                if url == reverse("conformity:conformity_form", args=[self.c_a.pk]):
                    self.assertContains(response, 'class="col-12 col-lg-6"', count=2)
                    self.assertContains(response, "Associated action")
                    self.assertContains(response, "Associated control")
                else:
                    self.assertContains(response, 'class="col-12 col-lg-8 col-xl-6"')
                self.assertContains(response, "form-toolbar")
                self.assertContains(response, 'name="action" value="save"')
                self.assertContains(response, 'name="action" value="save_stay"')
                self.assertContains(response, "btn btn-outline-danger w-100")

    def test_editable_detail_pages_have_one_edit_link(self):
        indicator = Indicator.objects.create(name="Detail indicator", responsible=self.user)
        for kind, obj in (
            ("audit", self.audit), ("finding", self.find_obs),
            ("organization", self.org), ("control", self.ctrl_q), ("indicator", indicator),
        ):
            with self.subTest(kind=kind):
                response = self.client.get(reverse(f"conformity:{kind}_detail", args=[obj.pk]))
                self.assertEqual(response.status_code, 200)
                edit_url = reverse(f"conformity:{kind}_form", args=[obj.pk])
                self.assertContains(response, f'href="{edit_url}" class="btn btn-primary flex-shrink-0 detail-edit-link"', count=1)
                self.assertContains(response, 'class="header-back-link"')

    def test_read_only_detail_pages_have_no_global_edit_link(self):
        for url in (
            reverse("conformity:framework_detail", args=[self.fw.pk]),
            reverse("conformity:conformity_detail_index", args=[self.org.pk, self.fw.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "detail-edit-link")

    def test_archived_finding_has_no_edit_link(self):
        Finding.objects.filter(pk=self.find_obs.pk).update(archived=True)
        response = self.client.get(reverse("conformity:finding_detail", args=[self.find_obs.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "detail-edit-link")

    def test_detail_navigation_uses_links_and_export_uses_button(self):
        response = self.client.get(reverse("conformity:audit_detail", args=[self.audit.pk]))
        self.assertContains(response, f'href="{reverse("conformity:finding_create")}?audit={self.audit.pk}" class="btn btn-success bi bi-plus-circle"')
        response = self.client.get(reverse("conformity:conformity_detail_index", args=[self.org.pk, self.fw.pk]))
        self.assertContains(response, '<button type="button" class="btn btn-secondary dropdown-toggle dropdown-toggle-split"')
        self.assertContains(response, "Export formats")
        self.assertNotContains(response, '<a type="button"')

    def test_audit_detail_displays_framework_scope(self):
        self.audit.audited_frameworks.add(self.fw)
        response = self.client.get(reverse("conformity:audit_detail", args=[self.audit.pk]))
        self.assertContains(response, "The following frameworks were within the audit scope")
        self.assertContains(response, f"<li>{self.fw}</li>", html=True)

    def test_control_detail_does_not_repeat_title(self):
        response = self.client.get(reverse("conformity:control_detail", args=[self.ctrl_q.pk]))
        self.assertNotContains(response, "<strong>Titre : </strong>", html=True)
        self.assertContains(response, '<h2 class="h4">Control history</h2>', html=True)

    def test_control_history_has_one_final_actions_column(self):
        other = self.ctrl_q.get_controlpoint().exclude(pk=self.cp.pk).first()
        self.assertIsNotNone(other)
        ControlPoint.objects.filter(pk=other.pk).update(status=ControlPoint.Status.COMPLIANT)
        ControlPoint.objects.filter(pk=self.cp.pk).update(status=ControlPoint.Status.TOBEEVALUATED)
        response = self.client.get(reverse("conformity:control_detail", args=[self.ctrl_q.pk]))
        self.assertContains(response, '<th class="text-center">Actions</th>', count=1)
        for point, color, icon, label in (
            (self.cp, "warning", "pencil-square", "Edit"),
            (other, "primary", "eye", "View"),
        ):
            with self.subTest(point=point.pk):
                url = reverse("conformity:controlpoint_form", args=[point.pk])
                self.assertContains(response, f'<a href="{url}" class="btn btn-sm btn-{color} bi bi-{icon}" aria-label="{label} control point"></a>', html=True)

    def test_contextual_creation_actions_are_unique_and_beside_section_titles(self):
        for kind, obj, route, parameter, heading in (
            ("audit", self.audit, "finding_create", "audit", "Findings"),
            ("finding", self.find_obs, "action_create", "finding", "Associated actions"),
        ):
            with self.subTest(kind=kind):
                response = self.client.get(reverse(f"conformity:{kind}_detail", args=[obj.pk]))
                url = f"{reverse('conformity:' + route)}?{parameter}={obj.pk}"
                self.assertContains(response, f'href="{url}"', count=1)
                self.assertContains(response, f'>{heading}</h2>')
                self.assertContains(response, f'href="{url}" class="btn btn-success bi bi-plus-circle"')
        response = self.client.get(reverse("conformity:finding_detail", args=[self.find_maj_arch.pk]))
        self.assertNotContains(response, "Register a corrective action")

    def test_detail_metadata_is_in_body_and_classification_is_beside_title(self):
        for kind, obj in (("control", self.ctrl_q), ("framework", self.fw), ("organization", self.org)):
            with self.subTest(kind=kind):
                response = self.client.get(reverse(f"conformity:{kind}_detail", args=[obj.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "detail-metadata")
                html = response.content.decode()
                self.assertGreater(html.index("detail-metadata"), html.index("border-bottom", html.index("<main")))
        response = self.client.get(reverse("conformity:finding_detail", args=[self.find_obs.pk]))
        self.assertRegex(response.content.decode(), r'(?s)</h1>\s*<span class="title-classification flex-shrink-0">\s*<span class="badge rounded-pill cvss-badge')
        response = self.client.get(reverse("conformity:action_form", args=[self.act1.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.content.decode(), r'(?s)</h1>\s*<span class="title-classification flex-shrink-0">\s*<span class="badge rounded-pill text-nowrap')
        response = self.client.get(reverse("conformity:action_create"))
        self.assertNotContains(response, "title-classification flex-shrink-0")

    def test_conformity_summary_label_is_inside_status_badge(self):
        response = self.client.get(
            reverse("conformity:conformity_detail_index", args=[self.org.pk, self.fw.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertRegex(
            response.content.decode(),
            r'<span class="badge text-bg-[^"]+">Conformity: [^<]+</span>',
        )
        self.assertContains(response, "Conformity:", count=1)
        self.assertContains(response, 'class="d-inline-grid gap-2 mw-100"')
        self.assertContains(response, 'grid-template-columns: repeat(3, minmax(0, 1fr));')
        self.assertContains(response, 'w-100 text-wrap"', count=3)

    def test_detail_tables_and_associated_actions_are_responsive(self):
        indicator = Indicator.objects.create(name="Responsive indicator", responsible=self.user)
        for url in (
            reverse("conformity:conformity_detail_index", args=[self.org.pk, self.fw.pk]),
            reverse("conformity:indicator_detail", args=[indicator.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'class="table-responsive"')
        response = self.client.get(reverse("conformity:finding_detail", args=[self.find_obs.pk]))
        self.assertContains(response, '<section class="col-12 col-lg-8 col-xl-6 mb-3" aria-labelledby="associated-actions-title">')
        section = response.content.decode().split('aria-labelledby="associated-actions-title">', 1)[1].split("</section>", 1)[0]
        self.assertIn("Register a corrective action", section)
        self.assertIn('class="list-group"', section)
        self.assertIn('id="associated-actions-title"', section)

    def test_pagination_current_page_is_not_a_link(self):
        from django.core.paginator import Paginator
        from django.template.loader import render_to_string

        for count in (3, 10):
            with self.subTest(count=count):
                page = Paginator(range(count), 1).page(2)
                html = render_to_string("includes/pagination.html", {"page_obj": page})
                self.assertIn('aria-current="page"', html)
                self.assertIn('<span class="page-link">2</span>', html)
                self.assertNotIn('href="#"', html)

    def test_create_form_headers(self):
        for kind in ("action", "audit", "control", "finding", "indicator", "organization"):
            with self.subTest(kind=kind):
                response = self.client.get(reverse(f"conformity:{kind}_create"))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'<span class="text-break">Create {kind}</span>', html=True)
                self.assertContains(response, reverse(f"conformity:{kind}_index"))

    def test_edit_form_headers_use_object_names(self):
        indicator = Indicator.objects.create(name="Header indicator", responsible=self.user)
        point = IndicatorPoint.objects.create(
            indicator=indicator, period_start_date=timezone.localdate(),
            period_end_date=timezone.localdate(),
        )
        for kind, obj, name in (
            ("action", self.act1, self.act1.title),
            ("audit", self.audit, self.audit.name or "Audit"),
            ("control", self.ctrl_q, self.ctrl_q.title),
            ("finding", self.find_obs, self.find_obs.short_description),
            ("organization", self.org, self.org.name),
            ("indicator", indicator, indicator.name),
            ("controlpoint", self.cp, self.cp.control.title),
            ("indicatorpoint", point, indicator.name),
            ("conformity", self.c_a, f"{self.c_a.requirement.full_path} — {self.org.name}"),
        ):
            with self.subTest(kind=kind):
                response = self.client.get(reverse(f"conformity:{kind}_form", args=[obj.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "header-back-link")
                self.assertContains(response, f"Edit {name}")

    def test_save_next_only_appears_on_conformity_form(self):
        conformity_response = self.client.get(
            reverse("conformity:conformity_form", args=[self.c_a.pk])
        )
        self.assertContains(conformity_response, "Save &amp; Next")

        for url in (
            reverse("conformity:audit_form", args=[self.audit.pk]),
            reverse("conformity:finding_form", args=[self.find_obs.pk]),
            reverse("conformity:organization_form", args=[self.org.pk]),
            reverse("conformity:action_form", args=[self.act1.pk]),
            reverse("conformity:control_form", args=[self.ctrl_q.pk]),
            reverse("conformity:controlpoint_form", args=[self.cp.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertNotContains(response, "Save &amp; Next")

    def test_organization_create_save_stay_redirects_to_edit_form(self):
        response = self.client.post(
            reverse("conformity:organization_create"),
            {
                "name": "Save Stay Organization",
                "administrative_id": "",
                "description": "",
                "action": "save_stay",
            },
        )
        organization = Organization.objects.get(name="Save Stay Organization")
        self.assertRedirects(
            response,
            reverse("conformity:organization_form", args=[organization.pk]),
            fetch_redirect_response=False,
        )

    def test_action_list_uses_shared_toolbar_and_active_filter_state(self):
        response = self.client.get(reverse("conformity:action_index"), {"title": "Act"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="d-flex flex-wrap gap-2 align-items-center mb-3 list-toolbar"')
        self.assertContains(response, "Reset filters")
        self.assertContains(response, 'btn btn-primary dropdown-toggle w-100 d-flex align-items-center text-start')
        self.assertContains(response, 'badge text-bg-light">1</span>')
        self.assertContains(
            response,
            'href="' + reverse("conformity:action_create") + '"',
        )
        self.assertContains(response, 'class="btn btn-secondary dropdown-toggle w-100 d-flex align-items-center text-start"')
        self.assertContains(response, "2 résultats affichés")
        self.assertContains(response, "Export CSV (All)")
        self.assertContains(response, "Export XLSX (All)")
        self.assertContains(response, "Export CSV (Selection)")
        self.assertContains(response, "Export XLSX (Selection)")
        self.assertNotContains(response, '<h2 class="h6 mb-0">Filters</h2>')
        self.assertContains(response, "btn-outline-danger")

    def test_pagination_does_not_mark_filters_active(self):
        response = self.client.get(reverse("conformity:action_index"), {"page": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'btn btn-secondary dropdown-toggle')
        self.assertNotContains(response, 'badge text-bg-light ms-1">')
        self.assertContains(response, 'btn btn-outline-danger disabled')
        self.assertContains(response, 'aria-disabled="true" tabindex="-1"')
        self.assertContains(response, "Export CSV (All)")
        self.assertContains(response, "Export XLSX (All)")
        self.assertNotContains(response, "Export CSV (Selection)")
        self.assertNotContains(response, "Export XLSX (Selection)")

    def test_rich_table_sorting_uses_pk_tie_breaker(self):
        table = views.ActionTable(
            Action.objects.all(),
            order_by=("title",),
        )

        self.assertEqual(
            tuple(str(item) for item in table.columns["title"].order_by),
            ("title", "pk"),
        )

        table.order_by = ("-title",)
        self.assertEqual(
            tuple(str(item) for item in table.columns["title"].order_by),
            ("-title", "-pk"),
        )

    def test_paginated_list_querysets_end_with_pk_tie_breaker(self):
        request = self.factory.get("/list")
        request.user = self.user

        view_classes = (
            views.AuditIndexView,
            views.FindingIndexView,
            views.OrganizationIndexView,
            views.FrameworkIndexView,
            views.ConformityIndexView,
            views.ActionIndexView,
            views.ControlIndexView,
            views.ControlPointIndexView,
            views.AttachmentIndexView,
            views.AuditLogDetailView,
        )

        for view_class in view_classes:
            with self.subTest(view=view_class.__name__):
                view = view_class()
                view.request = request
                queryset = view.get_queryset()
                self.assertTrue(queryset.query.order_by)
                self.assertEqual(str(queryset.query.order_by[-1]).lstrip("-"), "pk")

    def test_paginated_toolbar_shows_total_and_visible_results(self):
        with override_config(TABLE_PAGE_SIZE=1):
            response = self.client.get(reverse("conformity:action_index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "2 résultats, dont 1 affiché")

    def test_empty_dataset_offers_create_action(self):
        Action.objects.all().delete()
        response = self.client.get(reverse("conformity:action_index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No actions have been created yet.")
        self.assertContains(response, 'href="' + reverse("conformity:action_create") + '"', count=2)
        self.assertNotContains(response, "No results match the active filters.")

    def test_filtered_empty_result_offers_reset_instead_of_create(self):
        response = self.client.get(reverse("conformity:action_index"), {"title": "missing-action"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No results match the active filters.")
        self.assertContains(response, "Reset filters", count=2)
        self.assertContains(response, 'href="?" class="btn btn-outline-danger"')
        self.assertContains(response, 'href="' + reverse("conformity:action_create") + '"', count=1)

    def test_empty_state_without_create_url_does_not_offer_create(self):
        Finding.objects.all().delete()
        response = self.client.get(reverse("conformity:finding_index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No active findings are available.")
        self.assertNotContains(response, "> Create</a>")

    def test_indicator_cards_use_shared_empty_state(self):
        response = self.client.get(reverse("conformity:indicator_index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No indicators have been created yet.")
        self.assertContains(response, reverse("conformity:indicator_create"))

    def test_audit_detail_uses_object_title_and_back_link(self):
        response = self.client.get(reverse("conformity:audit_detail", args=[self.audit.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="header-back-link"')
        self.assertContains(response, reverse("conformity:audit_index"))
        self.assertNotContains(response, 'aria-label="Breadcrumb"')

    def test_control_summary_uses_responsive_grid(self):
        response = self.client.get(reverse("conformity:control_index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="col-12 col-xl-3"')
        self.assertContains(response, 'class="row row-cols-2 row-cols-md-3 row-cols-xxl-6 g-3"')
        self.assertContains(response, "Inventory")
        self.assertContains(response, "Controls to evaluate")
        for frequency in (1, 2, 4, 6, 12):
            self.assertContains(response, f"status=TOBE&control__frequency={frequency}")

    def test_control_detail_uses_title_and_back_link(self):
        response = self.client.get(reverse("conformity:control_detail", args=[self.ctrl_q.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.ctrl_q.title)
        self.assertContains(response, 'class="header-back-link"')
        self.assertContains(response, reverse("conformity:control_index"))
        self.assertContains(response, 'class="table-responsive"')
        self.assertContains(response, reverse("conformity:controlpoint_form", args=[self.cp.pk]))


class ReadOnlySubmissionTests(BaseDataMixin, TestCase):
    FRAMEWORK_NAME = "FW-ReadOnlySubmission"

    def test_archived_finding_rejects_stale_submission(self):
        self.client.force_login(self.user)
        url = reverse("conformity:finding_form", args=[self.find_maj_arch.pk])
        response = self.client.post(url, {"short_description": "Changed", "archived": False})
        self.assertContains(response, "This finding is archived and cannot be updated.", status_code=403)
        self.find_maj_arch.refresh_from_db()
        self.assertEqual(self.find_maj_arch.short_description, "MajA")
        self.assertTrue(self.find_maj_arch.archived)
        self.assertNotContains(response, 'name="action" value="save"', status_code=403)

    def test_evaluated_control_rejects_stale_submission(self):
        self.client.force_login(self.user)
        self.cp.status = ControlPoint.Status.COMPLIANT
        self.cp.comment = "Original"
        self.cp.save()
        url = reverse("conformity:controlpoint_form", args=[self.cp.pk])
        response = self.client.post(url, {"status": "NOK", "comment": "Changed"})
        self.assertContains(response, "This control result is read-only and cannot be updated.", status_code=403)
        self.cp.refresh_from_db()
        self.assertEqual(self.cp.status, ControlPoint.Status.COMPLIANT)
        self.assertEqual(self.cp.comment, "Original")
