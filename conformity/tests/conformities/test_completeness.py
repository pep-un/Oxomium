from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from conformity.models import Conformity, Framework, Organization, Requirement
from conformity.templatetags.ui_tags import percentage_color


class ConformityCompletenessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organization = Organization.objects.create(name="Completeness organization")
        cls.framework = Framework.objects.create(name="Completeness framework")
        root = Requirement.objects.create(
            framework=cls.framework, code="ROOT", title="Root",
        )
        branch = Requirement.objects.create(
            framework=cls.framework, code="BRANCH", title="Branch", parent=root,
        )
        first = Requirement.objects.create(
            framework=cls.framework, code="A", title="First leaf", parent=branch,
        )
        second = Requirement.objects.create(
            framework=cls.framework, code="B", title="Second leaf", parent=branch,
        )
        third = Requirement.objects.create(
            framework=cls.framework, code="C", title="Third leaf", parent=root,
        )
        cls.root = Conformity.objects.create(organization=cls.organization, requirement=root)
        cls.branch = Conformity.objects.create(organization=cls.organization, requirement=branch)
        cls.first = Conformity.objects.create(organization=cls.organization, requirement=first)
        cls.second = Conformity.objects.create(organization=cls.organization, requirement=second)
        cls.third = Conformity.objects.create(organization=cls.organization, requirement=third)
        cls.user = get_user_model().objects.create_user(username="completeness-user")

    def coverage(self, conformity):
        return Conformity.objects.get(pk=conformity.pk).get_completeness()

    def update(self, conformity, **values):
        # Isolate coverage from the legacy status propagation and signals.
        Conformity.objects.filter(pk=conformity.pk).update(**values)

    def test_unevaluated_applicable_leaves_return_zero(self):
        self.assertEqual(self.coverage(self.root), 0)

    def test_zero_result_is_evaluated_and_parent_scores_are_not_counted(self):
        self.update(self.first, status=0)
        self.update(self.root, status=100)
        self.update(self.branch, status=100)
        self.assertEqual(self.coverage(self.root), 33)
        self.assertEqual(self.coverage(self.branch), 50)

    def test_non_applicable_leaves_are_excluded_from_both_counts(self):
        self.update(self.first, status=0)
        self.update(self.third, applicable=False, status=100)
        self.assertEqual(self.coverage(self.root), 50)
        self.update(self.second, status=100)
        self.assertEqual(self.coverage(self.root), 100)

    def test_no_applicable_leaves_is_not_applicable(self):
        for leaf in (self.first, self.second, self.third):
            self.update(leaf, applicable=False, status=100)
        self.assertIsNone(self.coverage(self.root))

    def test_get_leaf_returns_only_descendant_leaves(self):
        root = Conformity.objects.get(pk=self.root.pk)
        branch = Conformity.objects.get(pk=self.branch.pk)
        leaf = Conformity.objects.get(pk=self.first.pk)
        self.assertCountEqual(root.get_leaf(), [self.first, self.second, self.third])
        self.assertCountEqual(branch.get_leaf(), [self.first, self.second])
        self.assertEqual(leaf.get_leaf(), [])

    def test_requirement_cannot_be_null(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Conformity.objects.filter(pk=self.first.pk).update(requirement=None)
        self.first.refresh_from_db()
        self.assertIsNotNone(self.first.requirement_id)

    def test_terminal_requirement_counts_itself(self):
        self.assertEqual(self.coverage(self.first), 0)
        self.update(self.first, status=0)
        self.assertEqual(self.coverage(self.first), 100)
        self.update(self.first, applicable=False)
        self.assertIsNone(self.coverage(self.first))

    def test_other_organization_does_not_contribute(self):
        other = Organization.objects.create(name="Other organization")
        Conformity.objects.create(organization=other, requirement=self.first.requirement)
        Conformity.objects.filter(organization=other).update(status=100)
        self.assertEqual(self.coverage(self.root), 0)

    def test_list_and_review_render_percentage_and_not_applicable(self):
        self.client.force_login(self.user)
        list_url = reverse("conformity:conformity_index")
        review_url = reverse(
            "conformity:conformity_detail_index",
            args=[self.organization.pk, self.framework.pk],
        )

        self.update(self.first, status=0)
        self.update(self.third, applicable=False, status=100)
        self.assertContains(self.client.get(list_url), "50 %")
        self.assertContains(self.client.get(review_url), "Completeness: 50 %")

        for leaf in (self.first, self.second, self.third):
            self.update(leaf, applicable=False)
        self.assertContains(self.client.get(list_url), "N/A")
        response = self.client.get(review_url)
        self.assertContains(response, "Completeness: N/A")
        self.assertNotContains(response, "Completeness: None")
        self.assertNotContains(response, "Completeness: 0 %")

    def test_completeness_badge_uses_shared_percentage_colors(self):
        self.client.force_login(self.user)
        url = reverse("conformity:conformity_detail_index",
                      args=[self.organization.pk, self.framework.pk])
        for count, value, color in ((0, 0, "danger"), (1, 33, "danger"),
                                    (2, 67, "warning"), (3, 100, "success")):
            with self.subTest(count=count):
                for index, leaf in enumerate((self.first, self.second, self.third)):
                    self.update(leaf, status=0 if index < count else None)
                self.assertContains(
                    self.client.get(url),
                    f'<span class="badge text-bg-{color} w-100 text-wrap">Completeness: {value} %</span>',
                    html=True,
                )
        for leaf in (self.first, self.second, self.third):
            self.update(leaf, applicable=False)
        self.assertContains(
            self.client.get(url),
            '<span class="badge text-bg-secondary w-100 text-wrap">Completeness: N/A</span>',
            html=True,
        )

    def test_percentage_color_boundaries(self):
        for value, color in ((None, "secondary"), (0, "danger"), (49, "danger"),
                             (50, "warning"), (79, "warning"), (80, "success"), (100, "success")):
            with self.subTest(value=value):
                self.assertEqual(percentage_color(value), color)
