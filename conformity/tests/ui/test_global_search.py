from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from conformity.views import GlobalSearchView
from conformity.models import (
    Action, Audit, Conformity, Control, Finding, Framework, Indicator, Organization, Requirement,
)


class GlobalSearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="global-search")
        cls.org = Organization.objects.create(name="Needle organization")
        cls.framework = Framework.objects.create(name="Needle framework")
        req = Requirement.objects.create(framework=cls.framework, code="NEEDLE", title="Documentation")
        cls.conformity = Conformity.objects.create(organization=cls.org, requirement=req)
        cls.control = Control.objects.create(title="Needle control", organization=cls.org)
        cls.indicator = Indicator.objects.create(name="Needle indicator", organization=cls.org, responsible=cls.user)
        cls.audit = Audit.objects.create(name="Needle audit", organization=cls.org, auditor="Auditor")
        cls.finding = Finding.objects.create(audit=cls.audit, short_description="Needle finding")
        Finding.objects.create(audit=cls.audit, short_description="Needle archived", archived=True)
        cls.action = Action.objects.create(title="Needle action", organization=cls.org)
        closed = Action.objects.create(title="Needle closed", organization=cls.org)
        Action.objects.filter(pk=closed.pk).update(status=Action.Status.ENDED, active=False)
        cls.url = reverse("conformity:search")

    def test_requires_login(self):
        self.assertEqual(self.client.get(self.url, {"q": "Needle"}).status_code, 302)

    def test_grouped_search_uses_existing_detail_routes_and_excludes_closed_work(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"q": "nEeDlE", "status": Action.Status.ENDED, "audit": self.audit.pk})
        self.assertEqual(response.status_code, 200)
        for route, obj in (
            ("framework_detail", self.framework), ("organization_detail", self.org),
            ("conformity_detail", self.conformity), ("control_detail", self.control),
            ("indicator_detail", self.indicator), ("audit_detail", self.audit),
            ("finding_detail", self.finding), ("action_form", self.action),
        ):
            with self.subTest(route=route):
                self.assertContains(response, reverse(f"conformity:{route}", args=[obj.pk]))
        self.assertNotContains(response, "Needle archived")
        self.assertNotContains(response, "Needle closed")

    def test_invalid_queries_and_no_matches(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).context["search_groups"], [])
        for q in ("", "x", "z" * 101):
            response = self.client.get(self.url, {"q": q})
            self.assertTrue(response.context["search_form"].errors)
            self.assertEqual(response.context["search_groups"], [])
        self.assertContains(self.client.get(self.url, {"q": "unmatched term"}), "No matching results.")

    def test_result_limit_and_escaping(self):
        self.client.force_login(self.user)
        for number in range(12):
            Organization.objects.create(name=f"Limit <script>{number}</script>")
        response = self.client.get(self.url, {"q": "Limit"})
        group = response.context["search_groups"][0]
        self.assertEqual(len(group["results"]), 10)
        self.assertTrue(group["truncated"])
        self.assertContains(response, "Showing first 10 results")
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, "<script>0</script>")

    def test_search_queries_are_bounded_by_number_of_sources(self):
        factory = RequestFactory()
        for params, expected in (({}, 0), ({"q": "x"}, 0), ({"q": "Needle"}, 8)):
            with self.subTest(params=params):
                request = factory.get(self.url, params)
                request.user = self.user
                with self.assertNumQueries(expected):
                    response = GlobalSearchView.as_view()(request)
                self.assertEqual(response.status_code, 200)
