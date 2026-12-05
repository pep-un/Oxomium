from django.template.loader import render_to_string
from django.test import SimpleTestCase

from conformity.models import Action, ControlPoint, IndicatorPoint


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

    def test_indicator_point_status_colors_and_labels(self):
        for status, icon in (
            (IndicatorPoint.Status.SCHEDULED, "bi-hexagon text-secondary"),
            (IndicatorPoint.Status.TOBEEVALUATED, "bi-hexagon-fill text-info"),
            (IndicatorPoint.Status.COMPLIANT, "bi-hexagon-fill text-success"),
            (IndicatorPoint.Status.WARNING, "bi-hexagon-fill text-warning"),
            (IndicatorPoint.Status.CRITICAL, "bi-hexagon-fill text-danger"),
            (IndicatorPoint.Status.MISSED, "bi-hexagon text-danger"),
        ):
            with self.subTest(status=status):
                point = IndicatorPoint(status=status)
                html = render_to_string("conformity/includes/point_status.html", {"point": point})
                self.assertIn(icon, html)
                self.assertIn(point.get_status_display(), html)
