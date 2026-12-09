from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from conformity.models import Action, Conformity, Control, Framework, Organization, Requirement
from conformity.services.conformity_review import build_review_rows


class ConformityReviewPerformanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="review-perf")
        cls.org = Organization.objects.create(name="Performance review organization")
        cls.framework = Framework.objects.create(name="Performance review framework")
        root = Requirement.objects.create(framework=cls.framework, code="PERFROOT", title="Root")
        cls.root = Conformity.objects.create(organization=cls.org, requirement=root)
        group = Requirement.objects.create(
            framework=cls.framework, parent=root, code="GROUP", title="Group", order=1,
        )
        cls.group = Conformity.objects.create(organization=cls.org, requirement=group)
        cls.leaves = []
        for number in range(12):
            requirement = Requirement.objects.create(
                framework=cls.framework, parent=group, code=f"R{number}", title=f"Leaf {number}", order=number,
            )
            cls.leaves.append(Conformity.objects.create(organization=cls.org, requirement=requirement))
        missing = Requirement.objects.create(
            framework=cls.framework, parent=root, code="GAP", title="Missing parent", order=2,
        )
        orphan = Requirement.objects.create(
            framework=cls.framework, parent=missing, code="ORPHAN", title="Hidden child",
        )
        Conformity.objects.create(organization=cls.org, requirement=orphan)
        cls.control = Control.objects.create(title="Review control", organization=cls.org)
        cls.control.conformity.add(*cls.leaves)
        cls.action = Action.objects.create(title="Review action", organization=cls.org)
        cls.action.associated_conformity.add(*cls.leaves)
        inactive = Action.objects.create(title="Inactive review action", organization=cls.org, active=False)
        inactive.associated_conformity.add(*cls.leaves)
        Action.objects.filter(pk=inactive.pk).update(active=False)

    def test_batch_rows_match_legacy_traversal_and_reduce_queries(self):
        root = Conformity.objects.with_related().get(pk=self.root.pk)

        def legacy_rows(node):
            result = []
            for child in node.get_children():
                result.append((
                    child.pk, child.requirement.full_path,
                    [control.pk for control in child.get_control()],
                    [action.pk for action in child.get_action()],
                ))
                result.extend(legacy_rows(child))
            return result

        with CaptureQueriesContext(connection) as legacy:
            expected = legacy_rows(root)
        with CaptureQueriesContext(connection) as batched:
            rows = build_review_rows(root)
            actual = [
                (row['conformity'].pk, row['full_path'],
                 [control.pk for control in row['controls']], [action.pk for action in row['actions']])
                for row in rows
            ]
        self.assertEqual(actual, expected)
        self.assertEqual(len(rows), 13)
        self.assertLessEqual(len(batched), 5)
        self.assertLess(len(batched), len(legacy))

    def test_review_links_and_active_associations_remain_visible(self):
        self.client.force_login(self.user)
        url = reverse("conformity:conformity_detail_index", args=[self.org.pk, self.framework.pk])
        response = self.client.get(url)
        self.assertContains(response, "PERFROOT-GROUP-R0")
        self.assertContains(response, "Review control")
        self.assertContains(response, "Review action")
        self.assertNotContains(response, "Inactive review action")
        self.assertNotContains(response, "Hidden child")
        self.assertContains(response, reverse("conformity:conformity_detail", args=[self.leaves[0].pk]))
        response = self.client.get(url, {"root_id": self.group.pk})
        self.assertEqual(len(response.context["review_rows"]), 12)
        self.assertContains(response, "PERFROOT-GROUP-R0")
