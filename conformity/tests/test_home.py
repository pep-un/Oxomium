from datetime import date, timedelta

from constance.test import override_config
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from conformity.models import Action, Audit, Conformity, Control, ControlPoint, Framework, Indicator, IndicatorPoint, Organization, Requirement


class HomeItemsLimitTests(TestCase):
    @override_config(HOME_ITEMS_LIMIT=1)
    def test_all_home_cards_respect_configured_limit(self):
        user = get_user_model().objects.create_user(username="dashboard-user")
        self.client.force_login(user)

        for index in range(2):
            organization = Organization.objects.create(name=f"Organization {index}")
            framework = Framework.objects.create(name=f"Framework {index}", publish_by="Test")
            requirement = Requirement.objects.create(framework=framework, code=f"R{index}", title=f"Requirement {index}")
            Conformity.objects.create(organization=organization, requirement=requirement, responsible=user)
            Audit.objects.create(organization=organization, auditor="Test")
            Action.objects.create(organization=organization, title=f"Action {index}", owner=user)
            control = Control.objects.create(organization=organization, title=f"Control {index}")
            ControlPoint.objects.filter(control=control).delete()
            ControlPoint.objects.create(
                control=control, period_start_date=date.today(), period_end_date=date.today(),
                status=ControlPoint.Status.TOBEEVALUATED,
            )

            indicator = Indicator.objects.create(name=f"Indicator {index}", responsible=user)
            IndicatorPoint.objects.filter(indicator=indicator).delete()
            IndicatorPoint.objects.create(
                indicator=indicator, period_start_date=date.today(), period_end_date=date.today(),
                status=IndicatorPoint.Status.TOBEEVALUATED,
            )

        response = self.client.get(reverse("conformity:home"))
        self.assertEqual(response.status_code, 200)
        for key in ("organization_list", "framework_list", "conformity_list", "audit_list",
                    "action_list", "my_action", "my_conformity", "cp_list", "ip_list"):
            with self.subTest(key=key):
                self.assertEqual(len(response.context[key]), 1)

        for key, label in (
            ("organization_list", "organizations"),
            ("framework_list", "frameworks"),
            ("audit_list", "audits"),
            ("my_action", "actions"),
            ("my_conformity", "conformities"),
            ("cp_list", "controls"),
            ("ip_list", "measurements"),
        ):
            with self.subTest(key=key):
                self.assertEqual(response.context[f"{key}_total"], 2)
                self.assertContains(response, f">{2} {label}</a>")
        self.assertContains(response, "Showing 1 of 2", count=7)
        self.assertContains(response, 'class="home-status-width"', count=4)
        self.assertContains(response, "home-count-button", count=7)
        html = response.content.decode()
        self.assertLess(html.index('id="home-work-title"'), html.index('id="home-links-title"'))
        work = html.split('aria-labelledby="home-work-title">', 1)[1].split("</section>", 1)[0]
        links = html.split('aria-labelledby="home-links-title">', 1)[1].split("</section>", 1)[0]
        self.assertEqual(work.count("home-count-button"), 4)
        for title in ("My active actions", "My conformities", "Controls to evaluate", "Indicators to evaluate"):
            self.assertIn(f"{title}</h3>", work)
        conformity_url = reverse("conformity:conformity_index")
        self.assertContains(response, f'href="{conformity_url}">2 conformities</a>')
        self.assertEqual(links.count("home-count-button"), 3)
        self.assertContains(response, 'class="list-group-item list-group-item-action d-flex justify-content-between align-items-center gap-2" href="' + reverse("conformity:conformity_form", args=[response.context["my_conformity"][0].pk]) + '"')

    @override_config(HOME_ITEMS_LIMIT=3)
    def test_frameworks_are_ordered_by_assigned_organizations(self):
        user = get_user_model().objects.create_user(username="framework-dashboard-user")
        self.client.force_login(user)

        first = Framework.objects.create(name="Z most used", publish_by="Test")
        second = Framework.objects.create(name="B used", publish_by="Test")
        third = Framework.objects.create(name="C used", publish_by="Test")
        Framework.objects.create(name="A unused", publish_by="Test")
        org1 = Organization.objects.create(name="First organization")
        org2 = Organization.objects.create(name="Second organization")
        org1.applicable_frameworks.add(first, second, third)
        org2.applicable_frameworks.add(first)

        response = self.client.get(reverse("conformity:home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["framework_list"]), [first, second, third])
        self.assertEqual(response.context["framework_list_total"], 4)
        self.assertContains(response, "Showing 3 of 4")
        self.assertEqual(response.context["organization_list_shown"], 2)
        self.assertNotContains(response, "Showing 2 of 2")

    def test_pending_indicator_measurements_and_home_pills(self):
        user = get_user_model().objects.create_user(username="pending-indicators")
        self.client.force_login(user)
        indicator = Indicator.objects.create(name="Pending indicator", responsible=user)
        other = Indicator.objects.create(name="Scheduled indicator", responsible=user)
        IndicatorPoint.objects.filter(indicator__in=[indicator, other]).delete()
        pending = IndicatorPoint.objects.create(
            indicator=indicator, period_start_date=date.today() - timedelta(days=2),
            period_end_date=date.today() - timedelta(days=1),
            status=IndicatorPoint.Status.TOBEEVALUATED,
        )
        current = IndicatorPoint.objects.create(
            indicator=indicator, period_start_date=date.today(), period_end_date=date.today(),
            value=90,
        )
        IndicatorPoint.objects.create(
            indicator=other, period_start_date=date.today(), period_end_date=date.today(),
            status=IndicatorPoint.Status.SCHEDULED,
        )
        response = self.client.get(reverse("conformity:home"))
        self.assertEqual(list(response.context["ip_list"]), [pending])
        self.assertEqual(response.context["ip_list_total"], 1)
        self.assertContains(response, reverse("conformity:indicatorpoint_form", args=[pending.pk]))
        self.assertContains(response, 'class="home-status-width"')
        response = self.client.get(reverse("conformity:indicator_index"), {"measurement_status": "TOBE"})
        self.assertEqual(list(response.context["indicator_list"]), [indicator])
        self.assertContains(response, reverse("conformity:indicatorpoint_form", args=[pending.pk]))
        self.assertNotContains(response, reverse("conformity:indicatorpoint_form", args=[current.pk]))
        self.assertContains(response, "To evaluate")

    @override_config(HOME_ITEMS_LIMIT=10)
    def test_empty_and_below_limit_dashboard(self):
        user = get_user_model().objects.create_user(username="empty-dashboard")
        self.client.force_login(user)
        keys = ("my_action", "my_conformity", "cp_list", "ip_list",
                "framework_list", "organization_list", "audit_list")
        response = self.client.get(reverse("conformity:home"))
        for key in keys:
            with self.subTest(key=key):
                self.assertEqual(response.context[f"{key}_total"], 0)
                self.assertEqual(response.context[f"{key}_shown"], 0)
                self.assertEqual(list(response.context[key]), [])
        self.assertNotContains(response, "Showing 0 of 0")
        self.assertContains(response, "No active action.")
        self.assertContains(response, "No indicator to evaluate.")
        organization = Organization.objects.create(name="One organization")
        Action.objects.create(title="My action", owner=user, organization=organization)
        other = get_user_model().objects.create_user(username="other-dashboard")
        Action.objects.create(title="Other action", owner=other, organization=organization)
        response = self.client.get(reverse("conformity:home"))
        self.assertEqual(response.context["my_action_total"], 1)
        self.assertEqual(response.context["my_action_shown"], 1)
        self.assertNotContains(response, "Showing 1 of 1")
        self.assertContains(response, reverse("conformity:action_index") + f"?owner={user.pk}")
