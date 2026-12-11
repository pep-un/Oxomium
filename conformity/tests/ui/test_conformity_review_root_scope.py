from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from conformity.models import Conformity, Framework, Organization, Requirement


class ConformityReviewRootScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="review-scope")
        cls.org = Organization.objects.create(name="Review scope organization")
        cls.other_org = Organization.objects.create(name="Other review scope organization")
        cls.framework = Framework.objects.create(name="Review scope framework")
        other_framework = Framework.objects.create(name="Other review scope framework")
        root = Requirement.objects.create(
            framework=cls.framework, code="RSROOT", title="Review root",
        )
        child = Requirement.objects.create(
            framework=cls.framework, parent=root, code="CH", title="Review child",
        )
        other_root = Requirement.objects.create(
            framework=other_framework, code="RSOTHER", title="Other framework root",
        )
        cls.root = Conformity.objects.create(organization=cls.org, requirement=root)
        cls.child = Conformity.objects.create(organization=cls.org, requirement=child)
        cls.foreign_org = Conformity.objects.create(organization=cls.other_org, requirement=child)
        cls.foreign_framework = Conformity.objects.create(organization=cls.org, requirement=other_root)
        cls.url = reverse("conformity:conformity_detail_index", args=[cls.org.pk, cls.framework.pk])

    def setUp(self):
        self.client.force_login(self.user)

    def test_default_and_local_root_remain_accessible(self):
        for value, expected in ((None, self.root), ("", self.root), (self.child.pk, self.child)):
            with self.subTest(value=value):
                response = self.client.get(self.url, {} if value is None else {"root_id": value})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(list(response.context["object_list"]), [expected])

    def test_cross_organization_and_framework_roots_are_not_found(self):
        for conformity in (self.foreign_org, self.foreign_framework):
            with self.subTest(conformity=conformity):
                self.assertEqual(self.client.get(self.url, {"root_id": conformity.pk}).status_code, 404)

    def test_malformed_and_nonexistent_roots_are_not_found(self):
        for value in ("abc", "1.5", " ", "0", "-1", "+1", "1_0", "１２", str(2**63), "999999999"):
            with self.subTest(value=value):
                self.assertEqual(self.client.get(self.url, {"root_id": value}).status_code, 404)

    def test_invalid_organization_and_framework_identifiers(self):
        for value in (0, 2**63, 999999999):
            for org, framework in ((value, self.framework.pk), (self.org.pk, value)):
                for query in ({}, {"root_id": self.child.pk}):
                    with self.subTest(org=org, framework=framework, query=query):
                        url = reverse("conformity:conformity_detail_index", args=[org, framework])
                        self.assertEqual(self.client.get(url, query).status_code, 404)
