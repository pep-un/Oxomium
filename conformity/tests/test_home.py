from datetime import date

from constance.test import override_config
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from conformity.models import Action, Audit, Conformity, Control, ControlPoint, Framework, Organization, Requirement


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

        response = self.client.get(reverse("conformity:home"))
        self.assertEqual(response.status_code, 200)
        for key in ("organization_list", "framework_list", "conformity_list", "audit_list",
                    "action_list", "my_action", "my_conformity", "cp_list"):
            with self.subTest(key=key):
                self.assertEqual(len(response.context[key]), 1)

        for key, label in (
            ("organization_list", "organizations"),
            ("framework_list", "frameworks"),
            ("audit_list", "audits"),
            ("my_action", "actions"),
            ("my_conformity", "conformities"),
            ("cp_list", "controls"),
        ):
            with self.subTest(key=key):
                self.assertEqual(response.context[f"{key}_total"], 2)
                self.assertContains(response, f">{2} {label}</a>")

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
