from django.template.loader import render_to_string
from django.test import SimpleTestCase

from conformity.models import Action, ControlPoint


class StatusSemanticsTests(SimpleTestCase):
    def test_canceled_and_missed_use_red_outline(self):
        for template, context, label in (
            ("action_status", {"action": Action(status=Action.Status.CANCELED)}, "Canceled"),
            ("controlpoint_status", {"controlpoint": ControlPoint(status=ControlPoint.Status.MISSED)}, "Missed"),
        ):
            with self.subTest(template=template):
                html = render_to_string(f"conformity/includes/{template}.html", context)
                self.assertIn("bi-hexagon text-danger", html)
                self.assertNotIn("bi-hexagon-fill", html)
                self.assertIn(label, html)
