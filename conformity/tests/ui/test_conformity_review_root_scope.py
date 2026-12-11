from django.contrib.auth import get_user_model
from django.db import connections, router
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from conformity.forms import ConformityReviewParametersForm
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
        for value in ("abc", "1.5", " ", "0", "-1", str(2**63), "999999999"):
            with self.subTest(value=value):
                self.assertEqual(self.client.get(self.url, {"root_id": value}).status_code, 404)

    def test_invalid_organization_and_framework_identifiers(self):
        for value in (0, 2**63, 999999999):
            for org, framework in ((value, self.framework.pk), (self.org.pk, value)):
                for query in ({}, {"root_id": self.child.pk}):
                    with self.subTest(org=org, framework=framework, query=query):
                        url = reverse("conformity:conformity_detail_index", args=[org, framework])
                        self.assertEqual(self.client.get(url, query).status_code, 404)


class ConformityReviewParametersFormTests(SimpleTestCase):
    def test_native_integer_conversion_and_optional_root(self):
        for root in (None, '', '2'):
            with self.subTest(root=root):
                form = ConformityReviewParametersForm({'org': '1', 'pol': 1, 'root_id': root})
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data, {
                    'org': 1, 'pol': 1, 'root_id': 2 if root == '2' else None,
                })

    def test_invalid_values_and_required_fields(self):
        for name in ('org', 'pol', 'root_id'):
            for value in ('abc', '1.5', ' ', '0', '-1'):
                with self.subTest(name=name, value=value):
                    form = ConformityReviewParametersForm({**{'org': 1, 'pol': 1, 'root_id': 1}, name: value})
                    self.assertFalse(form.is_valid())
                    self.assertIn(name, form.errors)
        self.assertFalse(ConformityReviewParametersForm({}).is_valid())

    def test_database_primary_key_bounds(self):
        for name, model in (('org', Organization), ('pol', Framework), ('root_id', Conformity)):
            connection = connections[router.db_for_read(model)]
            _, maximum = connection.ops.integer_field_range(model._meta.pk.get_internal_type())
            if maximum is not None:
                with self.subTest(name=name):
                    data = {'org': 1, 'pol': 1, 'root_id': 1}
                    data[name] = maximum
                    self.assertTrue(ConformityReviewParametersForm(data).is_valid())
                    data[name] = maximum + 1
                    form = ConformityReviewParametersForm(data)
                    self.assertFalse(form.is_valid())
                    self.assertIn(name, form.errors)
