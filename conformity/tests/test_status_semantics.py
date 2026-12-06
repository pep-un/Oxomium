from django.template.loader import render_to_string
from django.test import SimpleTestCase

from conformity.models import Action, Conformity, ControlPoint, IndicatorPoint


class StatusSemanticsTests(SimpleTestCase):
    def test_point_status_pills_use_contextual_width(self):
        for status in IndicatorPoint.Status.values:
            for table_badge in (True, False):
                with self.subTest(status=status, table_badge=table_badge):
                    html = render_to_string(
                        "conformity/includes/point_status.html",
                        {"point": IndicatorPoint(status=status), "table_badge": table_badge},
                    )
                    self.assertIn("badge rounded-pill text-bg-light", html)
                    self.assertEqual("w-100" in html, table_badge)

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

    def test_conformity_badge_colors_at_thresholds(self):
        for applicable, status, color, label in (
            (True, 100, "success", "100 %"),
            (True, 80, "success", "80 %"),
            (True, 79, "warning", "79 %"),
            (True, 50, "warning", "50 %"),
            (True, 49, "danger", "49 %"),
            (True, 0, "danger", "0 %"),
            (True, None, "light", "Not evaluated"),
            (False, 100, "secondary", "Not applicable"),
        ):
            with self.subTest(applicable=applicable, status=status):
                conformity = Conformity(applicable=applicable, status=status)
                html = render_to_string("conformity/includes/conformity_status.html", {"conformity": conformity})
                self.assertIn(f"text-bg-{color}", html)
                self.assertIn(label, html)
