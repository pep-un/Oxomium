from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.db import connection
from django.test.utils import CaptureQueriesContext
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
        self.assertContains(response, reverse("conformity:conformity_index"))
        self.assertNotContains(response, self.review_url)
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
        self.assertContains(response, "Findings (1)")
        self.assertContains(response, "Linked through existing actions.")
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

    def test_sidebar_layout_and_creation_links(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'class="col-12 col-lg-8"')
        self.assertContains(response, '<aside class="col-12 col-lg-4" aria-label="Associated objects">')
        self.assertContains(response, 'class="list-group association-group"', count=1)
        self.assertContains(response, 'class="list-group-item p-0 association-group-item"', count=4)
        self.assertContains(response, 'class="list-group list-group-flush"', count=4)
        for route, label in (
            ("action_create", "Register a corrective action"),
            ("control_create", "Register a control"),
            ("indicator_create", "Register an indicator"),
        ):
            with self.subTest(route=route):
                url = reverse(f"conformity:{route}")
                self.assertContains(
                    response,
                    f'class="btn btn-success btn-sm" href="{url}?conformity={self.conformity.pk}"',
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

    def test_hierarchy_and_tree_navigation(self):
        root_requirement = self.root.requirement
        chapter = Requirement.objects.create(
            framework=self.framework, parent=root_requirement, code="CH", title="Security chapter", order=2,
        )
        other_chapter = Requirement.objects.create(
            framework=self.framework, parent=root_requirement, code="OTHER", title="Operations chapter", order=3,
        )
        chapter_conf = Conformity.objects.create(organization=self.org, requirement=chapter)
        other_chapter_conf = Conformity.objects.create(organization=self.org, requirement=other_chapter)
        first = Requirement.objects.create(
            framework=self.framework, parent=chapter, code="DOC", title="Documentation", order=1,
        )
        missing = Requirement.objects.create(
            framework=self.framework, parent=chapter, code="GAP", title="Missing assessment", order=2,
        )
        last = Requirement.objects.create(
            framework=self.framework, parent=chapter, code="END", title="Last requirement", order=3,
        )
        duplicate = Requirement.objects.create(
            framework=self.framework, parent=other_chapter, code="DOC", title="Documentation",
        )
        first_conf = Conformity.objects.create(organization=self.org, requirement=first)
        last_conf = Conformity.objects.create(organization=self.org, requirement=last)
        duplicate_conf = Conformity.objects.create(organization=self.org, requirement=duplicate)
        Conformity.objects.create(organization=self.other_org, requirement=missing)

        def detail(obj):
            return self.client.get(reverse("conformity:conformity_detail", args=[obj.pk]))

        response = detail(first_conf)
        self.assertContains(response, "Security chapter")
        self.assertNotContains(response, "Operations chapter")
        self.assertEqual(
            [entry["conformity"] for entry in response.context["hierarchy"]],
            [self.root, chapter_conf],
        )
        self.assertEqual(
            {item["label"]: item["target"] for item in response.context["tree_navigation"]},
            {"Previous": None, "Next": last_conf, "Parent": chapter_conf, "Child": None},
        )
        self.assertNotContains(response, "Child conformities")
        self.assertContains(detail(duplicate_conf), "Operations chapter")
        self.assertNotContains(detail(duplicate_conf), "Security chapter")

        response = detail(chapter_conf)
        self.assertContains(response, "Child conformities")
        self.assertNotContains(response, "Missing assessment")
        self.assertEqual(
            [entry["conformity"] for entry in response.context["child_nodes"]],
            [first_conf, None, last_conf],
        )
        self.assertEqual(
            {item["label"]: item["target"] for item in response.context["tree_navigation"]},
            {"Previous": self.conformity, "Next": other_chapter_conf,
             "Parent": self.root, "Child": first_conf},
        )
        response = detail(self.root)
        self.assertEqual(
            {item["label"]: item["target"] for item in response.context["tree_navigation"]},
            {"Previous": None, "Next": None, "Parent": None, "Child": self.conformity},
        )
        self.assertContains(response, "Child conformities")
        self.assertContains(response, "data-tree-depth=\"2\" hidden")

    def test_subtree_associations_preview_and_list_links(self):
        root_url = reverse("conformity:conformity_detail", args=[self.root.pk])
        shared = Action.objects.create(title="Shared action", organization=self.org)
        shared.associated_conformity.add(self.root, self.conformity)
        for i in range(7):
            action = Action.objects.create(title=f"Child action {i}", organization=self.org)
            action.associated_conformity.add(self.conformity)
        foreign = Action.objects.create(title="Foreign subtree action", organization=self.other_org)
        foreign.associated_conformity.add(self.conformity)
        direct = self.client.get(root_url)
        self.assertEqual(direct.context["associated_actions_count"], 1)
        self.assertContains(direct, "0 on 1 completed")
        subtree = self.client.get(root_url, {"association_scope": "subtree"})
        self.assertEqual(subtree.context["associated_actions_count"], 8)
        self.assertEqual(len(subtree.context["associated_actions"]), 5)
        self.assertNotContains(subtree, "Foreign subtree action")
        listing = self.client.get(subtree.context["associated_actions_url"])
        self.assertEqual(listing.context["result_total_count"], 8)
        self.assertContains(subtree, f"?conformity={self.root.pk}")
        leaf = self.client.get(self.url, {"association_scope": "subtree"})
        self.assertEqual(leaf.context["association_scope"], "node")
        self.assertEqual(leaf.context["requirement_count"], 1)

    def test_detail_completeness_not_applicable(self):
        Conformity.objects.filter(pk=self.root.pk).update(applicable=False)
        response = self.client.get(reverse("conformity:conformity_detail", args=[self.root.pk]))
        self.assertContains(response, 'Completeness: </span>N/A')
        Conformity.objects.filter(pk=self.conformity.pk).update(applicable=False)
        self.assertContains(self.client.get(self.url), 'Completeness: </span>N/A')

    def test_subtree_all_categories_and_filtered_lists(self):
        action = Action.objects.create(title="Subtree action", organization=self.org)
        action.associated_conformity.add(self.root, self.conformity)
        Action.objects.filter(pk=action.pk).update(status=Action.Status.ENDED, active=False)
        audit = Audit.objects.create(organization=self.org, auditor="Auditor")
        finding = Finding.objects.create(audit=audit, short_description="Subtree archived finding")
        action.associated_findings.add(finding)
        Finding.objects.filter(pk=finding.pk).update(archived=True)
        control = Control.objects.create(title="Subtree control", organization=self.org)
        control.conformity.add(self.root, self.conformity)
        indicator = Indicator.objects.create(name="Subtree indicator", organization=self.org, responsible=self.user)
        indicator.conformity.add(self.conformity)
        foreign = Control.objects.create(title="Foreign subtree control", organization=self.other_org)
        foreign.conformity.add(self.conformity)
        root_url = reverse("conformity:conformity_detail", args=[self.root.pk])
        response = self.client.get(root_url, {"association_scope": "subtree"})
        for key, obj in (("associated_actions", action), ("associated_controls", control),
                         ("associated_indicators", indicator), ("related_findings", finding)):
            with self.subTest(key=key):
                self.assertEqual(response.context[key + "_count"], 1)
                self.assertEqual(response.context[key], [obj])
                listing = self.client.get(response.context[key + "_url"])
                self.assertEqual(listing.status_code, 200)
                self.assertEqual(list(listing.context["object_list"]), [obj])
        self.assertEqual(self.client.get(root_url).context["associated_indicators_count"], 0)

    def test_sidebar_query_count_does_not_scale_with_associated_actions(self):
        url = reverse("conformity:conformity_detail", args=[self.root.pk])
        for i in range(5):
            action = Action.objects.create(title=f"Initial action {i}", organization=self.org)
            action.associated_conformity.add(self.conformity)
        # Warm framework/content-type caches before measuring both requests.
        self.client.get(url, {"association_scope": "subtree"})
        with CaptureQueriesContext(connection) as small:
            response = self.client.get(url, {"association_scope": "subtree"})
        self.assertEqual(response.context["associated_actions_count"], 5)
        for i in range(25):
            action = Action.objects.create(title=f"Extra action {i}", organization=self.org)
            action.associated_conformity.add(self.conformity)
        with CaptureQueriesContext(connection) as large:
            response = self.client.get(url, {"association_scope": "subtree"})
        self.assertEqual(response.context["associated_actions_count"], 30)
        self.assertEqual(len(response.context["associated_actions"]), 5)
        self.assertLessEqual(len(large), len(small) + 2)

    def test_tree_coverage_matches_model_and_query_count(self):
        from conformity.services.conformity_tree import build_conformity_tree
        branch = Requirement.objects.create(framework=self.framework, parent=self.root.requirement,
                                            code="BR", title="Branch", order=2)
        branch_conf = Conformity.objects.create(organization=self.org, requirement=branch)
        for i in range(12):
            req = Requirement.objects.create(framework=self.framework, parent=branch,
                                             code=f"L{i}", title=f"Leaf {i}")
            conf = Conformity.objects.create(organization=self.org, requirement=req)
            Conformity.objects.filter(pk=conf.pk).update(applicable=i < 10, status=0 if i < 5 else None)
        Conformity.objects.create(organization=self.other_org, requirement=branch)
        root = Conformity.objects.select_related("requirement").get(pk=self.root.pk)
        with self.assertNumQueries(1):
            rows, levels = build_conformity_tree(root)
        self.assertEqual(list(levels), [1, 2])
        self.assertEqual(len(rows), 14)
        self.assertEqual(next(row["completeness"] for row in rows if row["conformity"] == branch_conf), 50)
        for row in rows:
            self.assertEqual(row["completeness"], row["conformity"].get_completeness())
        response = self.client.get(reverse("conformity:conformity_detail", args=[root.pk]))
        self.assertContains(response, 'data-tree-level="2"')
        self.assertContains(response, 'data-tree-depth="2" hidden', count=12)
        self.assertContains(response, 'aria-label="Parent"')
        self.assertContains(self.client.get(self.url), 'disabled aria-pressed="true">Current node')

    def test_assessment_and_tree_header_controls(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Evaluate")
        self.assertContains(response, 'aria-expanded="false"')
        self.assertContains(response, "View all actions")
        self.assertContains(response, 'class="card-header bg-body-tertiary"')
        self.assertContains(response, "Last update not recorded")
        root = self.client.get(reverse("conformity:conformity_detail", args=[self.root.pk]))
        self.assertContains(root, "Visibility")
        self.assertNotContains(root, "bi-file-earmark-text")
        self.assertContains(root, 'aria-label="0 actions"')

    def test_tree_direct_association_counts(self):
        from conformity.services.conformity_tree import build_conformity_tree
        action = Action.objects.create(title="Direct action", organization=self.org)
        action.associated_conformity.add(self.conformity)
        other = Action.objects.create(title="Foreign action", organization=self.other_org)
        other.associated_conformity.add(self.conformity)
        audit = Audit.objects.create(organization=self.org, auditor="Auditor")
        finding = Finding.objects.create(audit=audit, short_description="Direct finding")
        action.associated_findings.add(finding)
        other.associated_findings.add(finding)
        root = Conformity.objects.select_related("requirement").get(pk=self.root.pk)
        with self.assertNumQueries(5):
            rows, _ = build_conformity_tree(root, include_associations=True)
        self.assertEqual(rows[0]["actions"], 1)
        self.assertEqual(rows[0]["findings"], 1)

    def test_detail_toolbar_and_empty_association_buttons(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'bi-card-checklist')
        self.assertContains(response, 'class="card mb-3 requirement-card"')
        for category in ("actions", "controls", "indicators", "findings"):
            self.assertContains(
                response, f'class="btn btn-primary" disabled aria-label="View all {category}"',
            )
        self.assertContains(response, 'aria-label="Register a finding (unavailable)"')
        self.assertContains(response, 'Direct attachments unavailable', count=0)

    def test_tree_counter_links_and_comment_icon(self):
        action = Action.objects.create(title="Direct action", organization=self.org)
        action.associated_conformity.add(self.conformity)
        response = self.client.get(reverse("conformity:conformity_detail", args=[self.root.pk]))
        url = reverse("conformity:action_index")
        self.assertContains(
            response, f'href="{url}?conformity_context={self.conformity.pk}&amp;association_scope=node"',
        )
        self.assertContains(response, 'aria-label="0 controls"')
        self.assertContains(response, 'title="Assessment comment"')
        tree = response.content.decode().split('data-conformity-tree>', 1)[1].split('</section>', 1)[0]
        self.assertNotIn('bi-paperclip', tree)
        self.assertNotIn('Direct attachments unavailable', tree)

    def test_assessment_progress_zero_and_unassigned(self):
        Conformity.objects.filter(pk=self.conformity.pk).update(status=0, responsible=None)
        response = self.client.get(self.url)
        self.assertContains(response, 'Not assignated')
        self.assertContains(response, 'bi-person-circle')
        self.assertContains(response, 'bi-check-circle')
        self.assertContains(response, 'aria-label="Conformity: 0 %"')
        self.assertContains(response, 'Completeness: </span>Completed')
        self.assertNotContains(response, 'aria-label="Completeness:')
        self.assertContains(response, 'class="assessment-progress-label" aria-hidden="true">0 %')
        root = self.client.get(reverse("conformity:conformity_detail", args=[self.root.pk]))
        self.assertContains(root, '1 on 1 completed')

    def test_non_applicable_branch_hides_tree_completeness(self):
        branch = Requirement.objects.create(framework=self.framework, parent=self.root.requirement,
                                            code="NA", title="Non-applicable branch")
        node = Conformity.objects.create(organization=self.org, requirement=branch, applicable=False)
        leaf = Requirement.objects.create(framework=self.framework, parent=branch,
                                          code="L", title="Leaf under branch")
        Conformity.objects.create(organization=self.org, requirement=leaf)
        response = self.client.get(reverse("conformity:conformity_detail", args=[self.root.pk]))
        self.assertContains(response, 'data-tree-id="%s"' % node.pk)
        row = response.content.decode().split('data-tree-id="%s"' % node.pk, 1)[1].split('</tr>', 1)[0]
        self.assertIn('<td class="text-center"><span class="text-body-secondary">–</span></td>', row)
        self.assertIn('Not applicable', row)
        self.assertEqual(row.count('rounded-pill'), 1)

    def test_requirement_card_shared_between_detail_and_update(self):
        for obj in (self.conformity, self.root):
            with self.subTest(conformity=obj.pk):
                detail = self.client.get(reverse("conformity:conformity_detail", args=[obj.pk]))
                update = self.client.get(reverse("conformity:conformity_form", args=[obj.pk]))
                for response in (detail, update):
                    self.assertEqual(response.status_code, 200)
                    self.assertTemplateUsed(response, "conformity/includes/requirement_card.html")
                    self.assertContains(response, 'class="card mb-3 requirement-card"')
                    self.assertContains(response, 'class="card-header bg-body-tertiary"')
                    self.assertContains(response, obj.requirement.full_path)
                    self.assertContains(response, obj.requirement.title)
        parent_url = reverse("conformity:conformity_detail", args=[self.root.pk])
        detail = self.client.get(self.url)
        update = self.client.get(reverse("conformity:conformity_form", args=[self.conformity.pk]))
        for response in (detail, update):
            self.assertContains(response, "Requirement description")
            self.assertContains(response, 'aria-label="Requirement hierarchy"')
        update_card = update.content.decode().split('class="card mb-3 requirement-card"', 1)[1].split('</section>', 1)[0]
        self.assertNotIn(f'href="{parent_url}"', update_card)
        detail_card = detail.content.decode().split('class="card mb-3 requirement-card"', 1)[1].split('</section>', 1)[0]
        self.assertIn(f'href="{parent_url}"', detail_card)

    def test_requirement_count_only_in_child_conformities_header(self):
        extra = Requirement.objects.create(framework=self.framework, parent=self.root.requirement,
                                           code="EXTRA", title="Extra requirement")
        Conformity.objects.create(organization=self.org, requirement=extra)
        root = self.client.get(reverse("conformity:conformity_detail", args=[self.root.pk]))
        self.assertEqual(root.context["requirement_count"], 2)
        header = root.content.decode().split('id="children-title"', 1)[1].split('aria-label="Tree visibility"', 1)[0]
        self.assertIn('2 Requirements', header)
        self.assertContains(root, '2 Requirements', count=1)
        self.assertNotContains(self.client.get(self.url), '>1 Requirement</span>')
        update = self.client.get(reverse("conformity:conformity_form", args=[self.root.pk]))
        self.assertNotContains(update, '>2 Requirements</span>')

    def test_completion_tile_counts_applicable_terminal_assessments(self):
        self.assertContains(self.client.get(self.url), 'Completeness: </span>Not completed')
        Conformity.objects.filter(pk=self.conformity.pk).update(status=0)
        branch = Requirement.objects.create(framework=self.framework, parent=self.root.requirement,
                                            code="COMP", title="Completion branch")
        Conformity.objects.create(organization=self.org, requirement=branch)
        for code, applicable in (("PENDING", True), ("NA", False)):
            requirement = Requirement.objects.create(framework=self.framework, parent=branch,
                                                     code=code, title=code)
            Conformity.objects.create(organization=self.org, requirement=requirement, applicable=applicable)
        response = self.client.get(reverse("conformity:conformity_detail", args=[self.root.pk]))
        self.assertEqual(response.context["completion_evaluated"], 1)
        self.assertEqual(response.context["completion_total"], 2)
        self.assertContains(response, "1 on 2 completed")
        self.assertContains(response, 'data-assessment-completeness')
        self.assertContains(response, 'class="col-12 col-md-4"', count=3)

    def test_conformity_card_header_and_primary_tree_associations(self):
        response = self.client.get(self.url)
        self.assertContains(response, '<h3 class="card-header h6 mb-0"><i class="bi bi-shield-shaded me-1" aria-hidden="true"></i>Conformity</h3>', html=True)
        self.assertContains(response, '<h3 class="card-header h6 mb-0"><i class="bi bi-chat-left-text me-1" aria-hidden="true"></i>Comment</h3>', html=True)
        action = Action.objects.create(title="Primary tree action", organization=self.org)
        action.associated_conformity.add(self.conformity)
        root = self.client.get(reverse("conformity:conformity_detail", args=[self.root.pk]))
        tree = root.content.decode().split('data-conformity-tree>', 1)[1].split('</section>', 1)[0]
        self.assertIn('class="btn btn-primary" href="%s?conformity_context=%s&amp;association_scope=node"' % (
            reverse("conformity:action_index"), self.conformity.pk,
        ), tree)
        self.assertIn('class="btn btn-outline-secondary" disabled aria-label="0 controls"', tree)
        self.assertIn('title="No associated controls" data-association-tooltip', tree)
        self.assertNotIn('class="btn btn-outline-primary"', tree)

    def test_visibility_presets_stay_consistent_across_branches(self):
        parent = self.root.requirement
        deep_nodes = []
        for depth in range(1, 4):
            parent = Requirement.objects.create(framework=self.framework, parent=parent,
                                               code=f"V{depth}", title=f"Visibility {depth}")
            deep_nodes.append(Conformity.objects.create(organization=self.org, requirement=parent))
        for obj, depth in ((self.root, 3), (deep_nodes[0], 2), (deep_nodes[1], 1)):
            with self.subTest(depth=depth):
                response = self.client.get(reverse("conformity:conformity_detail", args=[obj.pk]))
                self.assertEqual(list(response.context["visibility_levels"]), [1, 2, 3])
                self.assertEqual(response.context["max_tree_depth"], depth)
                self.assertContains(response, 'class="btn btn-sm btn-primary" data-tree-level="1" aria-pressed="true"')
                for level in (2, 3):
                    attributes = f'data-tree-level="{level}" aria-pressed="false"'
                    self.assertContains(response, attributes + (' disabled' if level > depth else '') + '>')
                self.assertContains(response, 'data-tree-level="all"' + (' disabled' if depth == 1 else '') + '>')
                self.assertContains(response, 'data-tree-level="collapse" disabled>')
        self.assertNotContains(self.client.get(self.url), 'aria-label="Tree visibility"')

    def test_association_tooltips_order_scope_and_names(self):
        action = Action.objects.create(title="Alpha action", organization=self.org)
        action.associated_conformity.add(self.conformity)
        second = Action.objects.create(title="Beta action", organization=self.org)
        second.associated_conformity.add(self.conformity)
        foreign = Action.objects.create(title="Foreign secret", organization=self.other_org)
        foreign.associated_conformity.add(self.conformity)
        audit = Audit.objects.create(organization=self.org, auditor="Auditor")
        finding = Finding.objects.create(audit=audit, short_description="Shared finding")
        action.associated_findings.add(finding)
        second.associated_findings.add(finding)
        control = Control.objects.create(title="Control <example>", organization=self.org)
        control.conformity.add(self.conformity)
        indicator = Indicator.objects.create(name="Indicator example", organization=self.org, responsible=self.user)
        indicator.conformity.add(self.conformity)
        url = reverse("conformity:conformity_detail", args=[self.root.pk])
        response = self.client.get(url, {"association_scope": "subtree"})
        self.assertEqual(response.context["associated_actions_tooltip"], "2 associated actions\nAlpha action\nBeta action")
        self.assertEqual(response.context["related_findings_tooltip"], "1 associated finding\nShared finding")
        row = response.context["tree_rows"][0]
        self.assertEqual(row["actions_tooltip"], response.context["associated_actions_tooltip"])
        self.assertEqual(row["findings_tooltip"], response.context["related_findings_tooltip"])
        self.assertContains(response, "Control &lt;example&gt;")
        self.assertNotContains(response, "Foreign secret")
        html = response.content.decode()
        sidebar = html.split('<aside', 1)[1].split('</aside>', 1)[0]
        self.assertEqual(sorted(sidebar.index('id="associated-%s"' % key) for key in ("controls", "indicators", "findings", "actions")),
                         [sidebar.index('id="associated-%s"' % key) for key in ("controls", "indicators", "findings", "actions")])
        tree = html.split('data-conformity-tree>', 1)[1].split('</section>', 1)[0]
        positions = [tree.index('aria-label="%s"' % label) for label in ("1 controls", "1 indicators", "1 findings", "2 actions")]
        self.assertEqual(positions, sorted(positions))
        empty = self.client.get(url)
        self.assertEqual(empty.context["associated_actions_tooltip"], "No associated actions")


    def test_canonical_index_tree_and_form_links(self):
        self.org.applicable_frameworks.add(self.framework)
        root_url = reverse("conformity:conformity_detail", args=[self.root.pk])
        for url in (reverse("conformity:conformity_index"),
                    reverse("conformity:organization_index"),
                    reverse("conformity:organization_detail", args=[self.org.pk])):
            response = self.client.get(url)
            self.assertContains(response, f'href="{root_url}"')
            self.assertNotContains(response, self.review_url)
        root = self.client.get(root_url)
        self.assertContains(root, f'href="{self.url}" title="View conformity"')
        edit_url = reverse("conformity:conformity_form", args=[self.conformity.pk])
        self.assertContains(root, f'href="{edit_url}" title="Edit conformity"')
        self.assertContains(self.client.get(edit_url), f'href="{self.url}"')
        self.assertEqual(self.conformity.get_absolute_url(), self.url)
        response = self.client.post(edit_url, {
            "applicable": True, "status": 0, "comment": "Saved", "action": "save",
        })
        self.assertRedirects(response, self.url)

    def test_export_framework_and_subtree_csv_and_xlsx(self):
        import csv
        import io
        from openpyxl import load_workbook
        branch = Requirement.objects.create(framework=self.framework, parent=self.root.requirement,
                                            code="EXP", title="Export branch")
        node = Conformity.objects.create(organization=self.org, requirement=branch)
        leaf = Requirement.objects.create(framework=self.framework, parent=branch,
                                          code="L", title="Export descendant")
        child = Conformity.objects.create(organization=self.org, requirement=leaf)
        Conformity.objects.create(organization=self.other_org, requirement=leaf, comment="Foreign export secret")
        other = Framework.objects.create(name="Other export framework")
        other_root = Requirement.objects.create(framework=other, code="OTHER", title="Unrelated export")
        Conformity.objects.create(organization=self.org, requirement=other_root)
        foreign = Action.objects.create(title="Foreign linked action", organization=self.other_org)
        foreign.associated_conformity.add(child)
        action = Action.objects.create(title="Local linked action", organization=self.org)
        action.associated_conformity.add(child)
        export = reverse("conformity:conformity_node_export", args=[node.pk])
        for scope, expected in (("framework", 4), ("subtree", 2)):
            for fmt in ("csv", "xlsx"):
                with self.subTest(scope=scope, fmt=fmt):
                    response = self.client.get(export, {"scope": scope, "format": fmt})
                    self.assertEqual(response.status_code, 200)
                    if fmt == "csv":
                        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
                    else:
                        book = load_workbook(io.BytesIO(response.content), read_only=True)
                        rows = list(book.active.values)
                        book.close()
                    self.assertEqual(len(rows), expected + 1)
                    content = str(rows)
                    self.assertIn("Export branch", content)
                    self.assertIn("Export descendant", content)
                    self.assertIn("Local linked action", content)
                    self.assertNotIn("Foreign linked action", content)
                    self.assertNotIn("Foreign export secret", content)
                    self.assertNotIn("Unrelated export", content)
                    self.assertEqual("Assessment title" in content, scope == "framework")
        response = self.client.get(reverse("conformity:conformity_detail", args=[node.pk]))
        for scope in ("framework", "subtree"):
            for fmt in ("csv", "xlsx"):
                self.assertContains(response, f'{export}?scope={scope}&amp;format={fmt}')
        root = self.client.get(reverse("conformity:conformity_detail", args=[self.root.pk]))
        self.assertContains(root, 'class="dropdown-item disabled" aria-disabled="true"', count=2)
        leaf_export = reverse("conformity:conformity_node_export", args=[child.pk])
        response = self.client.get(leaf_export, {"scope": "subtree", "format": "csv"})
        self.assertEqual(len(list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))), 2)
        for query in ({"scope": "invalid"}, {"format": "invalid"}):
            self.assertEqual(self.client.get(export, query).status_code, 404)
        self.assertEqual(self.client.get(reverse("conformity:conformity_node_export", args=[999999])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(export).status_code, 302)

    def test_framework_export_rejects_ambiguous_root(self):
        extra_root = Requirement.objects.create(framework=self.framework, code="SECOND", title="Invalid extra root")
        Conformity.objects.create(organization=self.org, requirement=extra_root)
        export = reverse("conformity:conformity_node_export", args=[self.root.pk])
        self.assertEqual(self.client.get(export, {"scope": "framework"}).status_code, 404)
