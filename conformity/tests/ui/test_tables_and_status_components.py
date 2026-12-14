from django.contrib.auth import get_user_model
from django.test import TestCase
from django.template.loader import render_to_string
from constance.test import override_config
from django.urls import reverse

from conformity.models import Action, Audit, Control, ControlPoint, Finding, Framework, Organization, Requirement
from taggit.models import Tag
from conformity.tables import (
    ActionTable, AttachmentTable, AuditLogTable, AuditTable, ConformityTable,
    ControlTable, ControlPointTable, FindingTable, FrameworkTable, OrganizationTable,
)
from conformity.filterset import AttachmentFilter, ConformityFilter, ControlPointFilter, FindingFilter
from conformity.views import (
    ActionIndexView, AttachmentIndexView, AuditLogDetailView, AuditIndexView,
    ConformityIndexView, ControlIndexView, ControlPointIndexView, FindingIndexView,
    FrameworkIndexView, OrganizationIndexView,
)


class RichTableConfigurationTests(TestCase):
    def test_all_tabular_index_views_have_explicit_table_classes(self):
        expected = {
            ActionIndexView: ActionTable,
            AttachmentIndexView: AttachmentTable,
            AuditLogDetailView: AuditLogTable,
            AuditIndexView: AuditTable,
            ConformityIndexView: ConformityTable,
            ControlIndexView: ControlTable,
            ControlPointIndexView: ControlPointTable,
            FindingIndexView: FindingTable,
            FrameworkIndexView: FrameworkTable,
            OrganizationIndexView: OrganizationTable,
        }
        for view, table in expected.items():
            with self.subTest(view=view.__name__):
                self.assertIs(view.table_class, table)

    def test_secondary_navigation_filters_are_available(self):
        self.assertIn("audit", getattr(FindingFilter, "base_filters"))
        self.assertIn("action", getattr(FindingFilter, "base_filters"))
        self.assertIn("action", getattr(ConformityFilter, "base_filters"))
        self.assertIn("action", getattr(ControlPointFilter, "base_filters"))

    def test_attachment_filters_cover_metadata_relations_and_dates(self):
        expected = {
            "file", "mime_type", "sha256", "organization", "framework", "audit",
            "control_point", "indicator_point", "create_date_after", "create_date_before",
        }
        self.assertTrue(expected.issubset(getattr(AttachmentFilter, "base_filters")))

    def test_primary_columns_share_name_and_width(self):
        table_classes = (
            ActionTable,
            AuditTable,
            ConformityTable,
            ControlTable,
            ControlPointTable,
            FindingTable,
            FrameworkTable,
            OrganizationTable,
        )
        for table_class in table_classes:
            with self.subTest(table=table_class.__name__):
                table = table_class([])
                first_column = next(iter(table.columns))
                self.assertEqual(first_column.verbose_name, "Name")
                self.assertIn("col-2", first_column.attrs["th"]["class"])
                self.assertIn("text-start", first_column.attrs["th"]["class"])
                self.assertIn("col-2", first_column.attrs["td"]["class"])
                self.assertIn("text-start", first_column.attrs["td"]["class"])

    def test_control_table_exposes_organization_and_last_result(self):
        table = ControlTable([])
        self.assertIn("organization", table.columns)
        self.assertIn("last_result", table.columns)
        self.assertEqual(table.columns["organization"].verbose_name, "Organization")
        self.assertEqual(table.columns["last_result"].verbose_name, "Last result")

    def test_framework_table_renders_tags_and_empty_state(self):
        tagged = Framework.objects.create(name="Tagged framework")
        untagged = Framework.objects.create(name="Untagged framework")
        tagged.tags.add(Tag.objects.create(name="Privacy"))
        table = FrameworkTable([tagged, untagged])
        column = table.columns["tags"]
        self.assertFalse(column.orderable)
        self.assertEqual(column.verbose_name, "Tags")
        rendered = [str(row.get_cell("tags")) for row in table.rows]
        self.assertIn("Privacy", rendered[0])
        self.assertIn("badge text-bg-light border", rendered[0])
        self.assertIn("text-muted", rendered[1])

    def test_control_point_name_uses_control_title(self):
        self.assertEqual(
            str(getattr(ControlPointTable, "base_columns")["name"].accessor),
            "control__title",
        )


class FrameworkCardListTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="card-list")
        cls.framework = Framework.objects.create(
            name="Framework card test", publish_by="Example publisher",
            language="fr", version=2025, type=Framework.Type.INTERNATIONAL,
            description="A dedicated framework overview for assessing privacy risks.",
            source_url="https://example.org/publication",
        )
        cls.framework.tags.add(Tag.objects.create(name="Privacy"))

    def setUp(self):
        self.client.force_login(self.user)

    def test_cards_show_existing_metadata_and_respect_tag_filter(self):
        response = self.client.get(
            reverse("conformity:framework_index"),
            {"tags": str(self.framework.tags.first().pk)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-label="Framework cards"')
        self.assertContains(response, "Framework card test")
        self.assertContains(response, "Example publisher")
        self.assertContains(response, "French")
        self.assertContains(response, "Version 2025")
        self.assertContains(response, "International Standard")
        self.assertContains(response, "0 requirements")
        self.assertContains(response, "framework-card-header")
        self.assertContains(response, "framework-card-identifier badge rounded-1 text-bg-primary")
        self.assertContains(response, "framework-card-header bg-body-tertiary text-body")
        self.assertContains(response, "badge rounded-pill bg-body-tertiary text-body-secondary border")
        self.assertContains(response, "small text-body-secondary framework-card-requirement-count")
        self.assertContains(response, "Framework identifier: FCT")
        self.assertContains(response, "btn btn-primary px-4 py-2 framework-card-read-more")
        self.assertContains(response, "framework-card-description")
        self.assertContains(response, '<footer class="card-footer framework-card-footer bg-body')
        self.assertNotContains(response, "framework-card-avatar")
        self.assertContains(response, 'aria-label="Framework metadata"')
        self.assertContains(response, 'aria-label="Framework actions"')
        self.assertContains(response, 'aria-label="Read more about Framework card test"')
        self.assertContains(response, 'framework-card-read-more')
        self.assertContains(response, 'Read more')
        self.assertContains(response, 'framework-card-requirement-count')
        self.assertNotContains(response, 'https://example.org/publication')
        self.assertNotContains(response, 'Official source')
        html = response.content.decode()
        heading = html.split('class="framework-card-heading ', 1)[1].split('</div>', 1)[0]
        self.assertIn('Framework card test</h2>', heading)
        self.assertIn('Framework identifier: FCT', heading)
        self.assertLess(heading.index('</h2>'), heading.index('framework-card-identifier'))
        metadata = html.split('aria-label="Framework metadata">', 1)[1].split('</div>', 1)[0]
        self.assertNotIn('0 requirements', metadata)
        icons = ("bi-calendar", "bi-translate", "bi-journal-bookmark", "bi-building")
        positions = [metadata.index(icon) for icon in icons]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("bi-tag", metadata)
        self.assertNotIn("bi-bookmark", metadata)
        actions = html.split('aria-label="Framework actions">', 1)[1].split('</footer>', 1)[0]
        self.assertIn('0 requirements', actions)
        self.assertLess(actions.index('framework-card-requirement-count'), actions.index('framework-card-read-more'))
        self.assertIn('bi-arrow-right', actions)
        self.assertNotIn('bi-book me-2', actions)
        self.assertContains(response, 'href="{}"'.format(
            reverse("conformity:framework_detail", args=[self.framework.pk])), count=1)
        self.assertNotContains(response, "stretched-link")
        self.assertContains(response, "Privacy")
        self.assertContains(response, self.framework.description)

    def test_description_on_detail_and_empty_card(self):
        response = self.client.get(reverse("conformity:framework_detail", args=[self.framework.pk]))
        self.assertContains(response, self.framework.description)
        self.assertContains(response, 'aria-label="Framework metadata and tags"')
        self.assertContains(response, 'href="https://example.org/publication"')
        self.assertContains(response, 'Official source')
        self.assertContains(response, 'btn btn-outline-secondary flex-shrink-0 ms-auto framework-source-link')
        html = response.content.decode()
        header = html.split('class="detail-header ', 1)[1].split('aria-label="Framework overview"', 1)[0]
        self.assertIn('framework-detail-identifier', header)
        self.assertIn('Framework identifier: FCT', header)
        self.assertNotIn('framework-source-link', header)
        metadata = html.split('aria-label="Framework metadata and tags">', 1)[1].split('</div>', 1)[0]
        self.assertNotIn('framework-source-link', metadata)
        self.assertEqual(metadata.count('badge rounded-pill bg-body-tertiary text-body-secondary border'), 5)
        footer = html.split('aria-label="Framework overview actions">', 1)[1].split('</footer>', 1)[0]
        self.assertIn('framework-source-link', footer)
        self.assertLess(footer.index('data-terminal-count'), footer.index('data-section-count'))
        self.assertLess(footer.index('data-section-count'), footer.index('framework-source-link'))
        self.assertContains(response, 'aria-label="Official source for Framework card test (opens in a new tab)"')
        self.assertContains(response, 'rel="noopener noreferrer"')

        icons = ("bi-calendar", "bi-translate", "bi-journal-bookmark", "bi-building")
        positions = [metadata.index(icon) for icon in icons]
        self.assertEqual(positions, sorted(positions))
        self.assertContains(response, "Privacy")
        Framework.objects.create(name="Framework without overview")
        response = self.client.get(reverse("conformity:framework_index"))
        self.assertContains(response, "No overview available for this framework.")

    def test_framework_detail_without_source_url(self):
        framework = Framework.objects.create(name="Framework without publication")
        response = self.client.get(reverse("conformity:framework_detail", args=[framework.pk]))
        self.assertNotContains(response, "framework-source-link")
        self.assertContains(response, 'aria-label="Framework overview actions"')
        self.assertContains(response, 'data-terminal-count')

    def test_card_without_source_keeps_read_more(self):
        framework = Framework.objects.create(name="Framework without publication")
        tag = Tag.objects.create(name="No source")
        framework.tags.add(tag)
        response = self.client.get(reverse("conformity:framework_index"), {"tags": str(tag.pk)})
        self.assertNotContains(response, "Official source")
        self.assertContains(response, 'aria-label="Read more about Framework without publication"')
        self.assertNotContains(response, 'target="_blank" rel="noopener noreferrer"')
        self.assertContains(response, 'href="{}"'.format(
            reverse("conformity:framework_detail", args=[framework.pk])), count=1)

    def test_cards_use_consistent_colors_for_different_framework_types(self):
        Framework.objects.create(name="Legal framework", type=Framework.Type.LAW)
        response = self.client.get(reverse("conformity:framework_index"))
        self.assertContains(response, "framework-card-header bg-body-tertiary text-body", count=2)
        self.assertContains(response, "framework-card-identifier badge rounded-1 text-bg-primary", count=2)
        self.assertContains(response, "btn btn-primary px-4 py-2 framework-card-read-more", count=2)
        self.assertNotContains(response, "framework-card border-top")
        self.assertNotContains(response, "framework-card-header bg-warning-subtle")

    def test_card_counts_terminal_requirements(self):
        root = Requirement.objects.create(framework=self.framework, code="FCT")
        Requirement.objects.create(framework=self.framework, parent=root, code="A")
        url = reverse("conformity:framework_detail", args=[self.framework.pk])
        response = self.client.get(reverse("conformity:framework_index"))
        self.assertContains(response, 'href="{}" aria-label="Read more about Framework card test"'.format(url))
        actions = response.content.decode().split('aria-label="Framework actions">', 1)[1].split('</footer>', 1)[0]
        self.assertIn('1 requirement</span>', actions)
        Requirement.objects.create(framework=self.framework, parent=root, code="B")
        response = self.client.get(reverse("conformity:framework_index"))
        self.assertContains(response, 'href="{}" aria-label="Read more about Framework card test"'.format(url))
        actions = response.content.decode().split('aria-label="Framework actions">', 1)[1].split('</footer>', 1)[0]
        self.assertIn('2 requirements</span>', actions)

    def test_empty_tag_filter_shows_empty_state(self):
        other_tag = Tag.objects.create(name="Not applicable")
        response = self.client.get(
            reverse("conformity:framework_index"),
            {"tags": str(other_tag.pk)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'aria-label="Framework cards"')
        self.assertContains(response, "No results match the active filters.")


class ActionStatusComponentTests(TestCase):
    def test_action_status_width_matches_table_context(self):
        for status in Action.Status.values:
            for table_badge in (True, False):
                with self.subTest(status=status, table_badge=table_badge):
                    html = render_to_string(
                        "conformity/includes/action_status.html",
                        {"action": Action(status=status), "table_badge": table_badge},
                    )
                    self.assertIn("action-status-badge", html)
                    self.assertEqual("w-100" in html, table_badge)


    def test_planning_uses_primary_filled_hexagon(self):
        action = Action(status=Action.Status.PLANNING)

        html = render_to_string(
            "conformity/includes/action_status.html",
            {"action": action},
        )

        self.assertIn("bi-hexagon-fill text-primary", html)
        self.assertIn("Planning", html)
        self.assertIn("action-status-badge", html)

    def test_frozen_uses_info_outline_hexagon(self):
        action = Action(status=Action.Status.FROZEN)

        html = render_to_string(
            "conformity/includes/action_status.html",
            {"action": action},
        )

        self.assertIn("bi-hexagon text-info", html)
        self.assertIn("Frozen", html)


class ControlPointStatusComponentTests(TestCase):
    def test_non_compliant_uses_danger_filled_hexagon(self):
        control_point = ControlPoint(status=ControlPoint.Status.NONCOMPLIANT)

        html = render_to_string(
            "conformity/includes/controlpoint_status.html",
            {"controlpoint": control_point},
        )

        self.assertIn("bi-hexagon-fill text-danger", html)
        self.assertIn("Non-Compliant", html)



class FindingActionStatusTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="finding-status")
        organization = Organization.objects.create(name="Finding status org")
        cls.audit = Audit.objects.create(
            name="Finding status audit",
            organization=organization,
            auditor="Auditor",
        )
        cls.finding = Finding.objects.create(
            name="Finding status",
            short_description="Finding status",
            audit=cls.audit,
            severity=Finding.Severity.MAJOR,
            cvss=7.0,
        )
        cls.action = Action.objects.create(
            title="Planning action",
            status=Action.Status.PLANNING,
        )
        cls.action.associated_findings.add(cls.finding)

    def setUp(self):
        self.client.force_login(self.user)

    def test_finding_detail_uses_shared_action_status_pill(self):
        response = self.client.get(
            reverse("conformity:finding_detail", args=[self.finding.pk]),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'badge rounded-pill text-bg-light text-dark border text-center text-wrap action-status-badge',
        )
        self.assertContains(response, "bi-hexagon-fill text-primary")
        self.assertContains(response, "Planning")


class FindingCvssBadgeTests(TestCase):
    def test_critical_badge_includes_severity_and_score(self):
        finding = Finding(severity=Finding.Severity.CRITICAL, cvss=9.9)

        html = render_to_string(
            "conformity/includes/finding_cvss_badge.html",
            {"finding": finding},
        )

        self.assertIn("text-bg-dark", html)
        self.assertIn("cvss-badge", html)
        self.assertIn("Critical (9.9)", html)

    def test_other_badge_uses_light_style(self):
        finding = Finding(severity=Finding.Severity.OTHER, cvss=4.2)

        html = render_to_string(
            "conformity/includes/finding_cvss_badge.html",
            {"finding": finding},
        )

        self.assertIn("text-bg-light text-dark border", html)
        self.assertIn("Other</span>", html)
        self.assertNotIn("(4.2)", html)

    def test_missing_cvss_score_has_no_parentheses(self):
        finding = Finding(severity=Finding.Severity.MINOR, cvss=None)

        html = render_to_string(
            "conformity/includes/finding_cvss_badge.html",
            {"finding": finding},
        )

        self.assertIn("Minor</span>", html)
        self.assertNotIn("(-)", html)


class RichTableInteractionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="issue44")
        Organization.objects.bulk_create(
            Organization(name=f"Alpha {index:02d}", description="matching")
            for index in range(25)
        )
        Organization.objects.create(name="Beta", description="not matching")
        organization = Organization.objects.order_by("pk").first()
        cls.audit = Audit.objects.create(
            name="Navigation audit",
            organization=organization,
            auditor="Auditor",
        )
        cls.relation_only_finding = Finding.objects.create(
            name="Positive relation finding",
            short_description="Only visible through explicit relation navigation",
            audit=cls.audit,
            severity=Finding.Severity.POSITIVE,
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_filter_sort_and_pagination_work_together(self):
        response = self.client.get(
            reverse("conformity:organization_index"),
            {"name": "Alpha", "sort": "-name", "page": "2"},
        )

        self.assertEqual(response.status_code, 200)
        table = response.context["table"]
        self.assertEqual(table.paginator.per_page, 20)
        self.assertEqual(table.paginator.count, 25)
        self.assertEqual([row.record.name for row in table.page.object_list],
                         ["Alpha 04", "Alpha 03", "Alpha 02", "Alpha 01", "Alpha 00"])
        self.assertContains(response, "sort=-name")
        self.assertContains(response, "name=Alpha")

    @override_config(TABLE_PAGE_SIZE=7)
    def test_page_size_is_configurable(self):
        response = self.client.get(reverse("conformity:organization_index"))

        self.assertEqual(response.status_code, 200)
        table = response.context["table"]
        self.assertEqual(table.paginator.per_page, 7)
        self.assertEqual(len(table.page.object_list), 7)

    def test_sorted_header_exposes_direction_classes_for_styling(self):
        url = reverse("conformity:organization_index")

        ascending = self.client.get(url, {"sort": "name"})
        self.assertEqual(ascending.status_code, 200)
        self.assertRegex(
            ascending.content.decode(),
            r'<th class="[^"]*\basc\b[^"]*\borderable\b[^"]*"',
        )

        descending = self.client.get(url, {"sort": "-name"})
        self.assertEqual(descending.status_code, 200)
        self.assertRegex(
            descending.content.decode(),
            r'<th class="[^"]*\bdesc\b[^"]*\borderable\b[^"]*"',
        )

    def test_all_rich_table_indexes_render(self):
        view_names = (
            "conformity:action_index",
            "conformity:attachment_index",
            "conformity:auditlog_index",
            "conformity:audit_index",
            "conformity:conformity_index",
            "conformity:control_index",
            "conformity:controlpoint_index",
            "conformity:finding_index",
            "conformity:framework_index",
            "conformity:organization_index",
        )
        for view_name in view_names:
            with self.subTest(view_name=view_name):
                response = self.client.get(reverse(view_name))
                self.assertEqual(response.status_code, 200)

    def test_missing_list_actions_are_now_exposed(self):
        export_routes = {
            "conformity:attachment_index": "conformity:attachment_export",
            "conformity:auditlog_index": "conformity:auditlog_export",
            "conformity:framework_index": "conformity:framework_export",
            "conformity:organization_index": "conformity:organization_export",
            "conformity:conformity_index": "conformity:conformity_index_export",
            "conformity:controlpoint_index": "conformity:controlpoint_export",
        }
        for view_name, export_name in export_routes.items():
            with self.subTest(view_name=view_name):
                response = self.client.get(reverse(view_name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, reverse(export_name))

        finding_response = self.client.get(reverse("conformity:finding_index"))
        self.assertEqual(finding_response.status_code, 200)
        self.assertContains(finding_response, reverse("conformity:finding_create"))

    def test_relation_filtered_findings_include_items_hidden_from_general_list(self):
        general = self.client.get(reverse("conformity:finding_index"))
        general_ids = [
            row.record.pk for row in general.context["table"].page.object_list
        ]
        self.assertNotIn(self.relation_only_finding.pk, general_ids)

        filtered = self.client.get(
            reverse("conformity:finding_index"),
            {"audit": self.audit.pk},
        )
        filtered_ids = [
            row.record.pk for row in filtered.context["table"].page.object_list
        ]
        self.assertIn(self.relation_only_finding.pk, filtered_ids)


    def test_control_index_shows_current_point_evaluate_call_to_action(self):
        organization = Organization.objects.create(name="Control result org")
        control = Control.objects.create(
            title="Control awaiting evaluation",
            organization=organization,
            frequency=Control.Frequency.YEARLY,
        )
        current_point = next(
            point for point in control.get_controlpoint()
            if point.is_current_period()
        )

        response = self.client.get(reverse("conformity:control_index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("conformity:organization_detail", args=[organization.pk]),
        )
        self.assertContains(
            response,
            reverse("conformity:controlpoint_form", args=[current_point.pk]),
        )
        self.assertContains(response, "Evaluate")

    def test_control_index_shows_current_control_point_result_when_completed(self):
        organization = Organization.objects.create(name="Completed control org")
        control = Control.objects.create(
            title="Completed current control",
            organization=organization,
            frequency=Control.Frequency.YEARLY,
        )
        current_point = next(
            point for point in control.get_controlpoint()
            if point.is_current_period()
        )
        current_point.status = ControlPoint.Status.COMPLIANT
        current_point.save(update_fields=["status"])

        response = self.client.get(reverse("conformity:control_index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "bi-hexagon-fill text-success")
        self.assertContains(response, "Compliant")

    def test_control_detail_renders_generated_control_points(self):
        control = Control.objects.create(
            title="Rendered control",
            frequency=Control.Frequency.YEARLY,
        )
        control_points = control.get_controlpoint()
        self.assertTrue(control_points.exists())

        control_point = control_points.first()
        response = self.client.get(
            reverse("conformity:control_detail", args=[control.pk]),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            control_point.period_start_date.strftime("%d-%b-%Y"),
        )
        self.assertContains(
            response,
            control_point.period_end_date.strftime("%d-%b-%Y"),
        )


    def test_primary_label_links_to_organization_detail(self):
        organization = Organization.objects.order_by("pk").first()
        response = self.client.get(reverse("conformity:organization_index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("conformity:organization_detail", args=[organization.pk]),
        )

