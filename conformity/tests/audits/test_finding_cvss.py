from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from conformity.forms import FindingForm
from conformity.models import Audit, Finding, Organization
from conformity.services.finding_assessment import assess_vector, resolve_assessment


class CVSSAssessmentTests(SimpleTestCase):
    def test_reference_base_vectors(self):
        for version, vector, expected in (
            ("2.0", "AV:N/AC:L/Au:N/C:C/I:C/A:C", "10.0"),
            ("3.0", "CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", "9.8"),
            ("3.1", "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", "9.8"),
            ("4.0", "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:H/SI:H/SA:H", "10.0"),
        ):
            with self.subTest(version=version):
                self.assertEqual(assess_vector(vector), (version, Decimal(expected)))

    def test_manual_boundaries(self):
        for score, expected in (
            ("0.0", "OTHER"), ("0.1", "OBS"), ("3.9", "OBS"),
            ("4.0", "MIN"), ("6.9", "MIN"), ("7.0", "MAJ"),
            ("8.9", "MAJ"), ("9.0", "CRT"), ("10.0", "CRT"),
        ):
            with self.subTest(score=score):
                self.assertEqual(resolve_assessment("", score, "OBS"), (Decimal(score), expected))

    def test_invalid_inputs(self):
        for score in ("-0.1", "10.1", "7.55", "NaN", "Infinity"):
            with self.subTest(score=score), self.assertRaises(ValidationError):
                resolve_assessment("", score, "OBS")
        for vector in ("CVSS:5.0/AV:N", "CVSS:3.1/AV:N", "not a vector"):
            with self.subTest(vector=vector), self.assertRaises(ValidationError):
                resolve_assessment(vector, None, "OBS")

    def test_special_categories(self):
        self.assertEqual(resolve_assessment("", None, "OTHER"), (Decimal("0.0"), "OTHER"))
        self.assertEqual(resolve_assessment("", None, "POS"), (None, "POS"))
        self.assertEqual(resolve_assessment("", None, "MIN"), (None, "MIN"))
        with self.assertRaises(ValidationError):
            resolve_assessment("", 0, "POS")


class FindingCVSSPersistenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        organization = Organization.objects.create(name="CVSS test org")
        cls.audit = Audit.objects.create(name="CVSS test audit", organization=organization)

    def test_orm_calculates_score_and_severity(self):
        vector = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"
        finding = Finding.objects.create(audit=self.audit, short_description="Test", cvss_descriptor=vector)
        finding.refresh_from_db()
        self.assertEqual(finding.cvss, 9.8)
        self.assertEqual(finding.severity, "CRT")
        self.assertEqual(finding.cvss_descriptor, vector)

    def test_form_reports_invalid_vector(self):
        form = FindingForm(data={"audit": self.audit.pk, "short_description": "Test",
                                 "severity": "OBS", "cvss_descriptor": "CVSS:3.1/AV:N"})
        self.assertFalse(form.is_valid())
        self.assertIn("cvss_descriptor", form.errors)

    def test_archive_update_does_not_reclassify_historical_data(self):
        finding = Finding.objects.create(audit=self.audit, short_description="Historical")
        Finding.objects.filter(pk=finding.pk).update(cvss=9.8, severity="OBS")
        finding.refresh_from_db()
        finding.archived = True
        finding.save(update_fields=["archived"])
        finding.refresh_from_db()
        self.assertEqual(finding.severity, "OBS")

    def test_assessment_inputs_without_mode_selector(self):
        vector = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"
        for fields, expected in (
            ({"severity": "MIN"}, ("MIN", None, "")),
            ({"cvss": "7.5"}, ("MAJ", 7.5, "")),
            ({"cvss_descriptor": vector}, ("CRT", 9.8, vector)),
            ({"cvss_descriptor": vector, "cvss": "2.0", "severity": "MIN"},
             ("CRT", 9.8, vector)),
            ({"severity": "OTHER"}, ("OTHER", 0.0, "")),
            ({"severity": "POS"}, ("POS", None, "")),
        ):
            with self.subTest(fields=fields):
                form = FindingForm(data={"audit": self.audit.pk, "short_description": "Test", **fields})
                self.assertTrue(form.is_valid(), form.errors)
                finding = form.save()
                finding.refresh_from_db()
                self.assertEqual((finding.severity, finding.cvss, finding.cvss_descriptor), expected)

    def test_missing_assessment_requires_manual_severity(self):
        form = FindingForm(data={"audit": self.audit.pk, "short_description": "Test"})
        self.assertFalse(form.is_valid())
        self.assertIn("severity", form.errors)

    def test_positive_with_cvss_is_rejected(self):
        form = FindingForm(data={"audit": self.audit.pk, "short_description": "Test",
                                 "severity": "POS", "cvss": "0.0"})
        self.assertFalse(form.is_valid())
        self.assertIn("severity", form.errors)

    def test_clear_existing_vector_and_score(self):
        finding = Finding.objects.create(audit=self.audit, short_description="Test",
            cvss_descriptor="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H")
        form = FindingForm(instance=finding, data={"audit": self.audit.pk,
            "short_description": "Test", "severity": "MIN", "cvss_descriptor": "", "cvss": ""})
        self.assertTrue(form.is_valid(), form.errors)
        finding = form.save()
        finding.refresh_from_db()
        self.assertEqual((finding.severity, finding.cvss, finding.cvss_descriptor), ("MIN", None, ""))


class CVSSDecoderTests(SimpleTestCase):
    def test_definitions_cover_all_metrics(self):
        from cvss import constants2, constants3, constants4
        from conformity.templatetags.cvss_tags import cvss_definitions

        definitions = cvss_definitions()
        for version, constants in (("2.0", constants2), ("3.0", constants3),
                                   ("3.1", constants3), ("4.0", constants4)):
            with self.subTest(version=version):
                schema = definitions[version]
                keys = [key for group in schema["groups"] for key in group["keys"]]
                self.assertCountEqual(keys, constants.METRICS_ABBREVIATIONS.keys())
                self.assertEqual(set(schema["metrics"]), set(keys))
                for key in keys:
                    self.assertEqual(schema["metrics"][key]["values"],
                                     dict(constants.METRICS_VALUE_NAMES[key]))

    def test_decoder_is_collapsed_and_escapes_stored_vector(self):
        from django.template.loader import render_to_string

        html = render_to_string("conformity/includes/cvss_vector_detail.html",
                                {"vector": '<script>alert(1)</script>', "editable": False})
        self.assertIn("CVSS Vector Detail", html)
        self.assertIn("cvss-metric-definitions", html)
        self.assertNotIn("<details open", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)


class CVSSLiveAssessmentTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        self.url = reverse("conformity:finding_cvss_assess")
        self.user = get_user_model().objects.create_user(username="cvss-live")

    def test_authentication_required(self):
        self.assertEqual(self.client.post(self.url, {"vector": "invalid"}).status_code, 302)

    def test_calculates_without_saving(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {
            "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"version": "3.1", "score": "9.8", "severity": "CRT"})
        self.assertFalse(Finding.objects.exists())

    def test_invalid_vector_is_rejected(self):
        self.client.force_login(self.user)
        for vector in ("", "CVSS:3.1/AV:N", "x" * 257):
            with self.subTest(vector=vector):
                response = self.client.post(self.url, {"vector": vector})
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json())
        self.assertEqual(self.client.get(self.url).status_code, 405)


class CVSSPresentationTests(SimpleTestCase):
    def test_shared_thresholds_match_server_classification(self):
        from conformity.services.finding_assessment import severity_from_score
        from conformity.templatetags.cvss_tags import assessment_definitions

        config = assessment_definitions()
        for tenth in range(101):
            score = Decimal(tenth) / 10
            expected = next(code for minimum, code in config["thresholds"]
                            if score >= Decimal(str(minimum)))
            self.assertEqual(severity_from_score(score), expected)

    def test_badges_use_shared_styles_and_hide_inapplicable_scores(self):
        from django.template.loader import render_to_string
        from conformity.templatetags.cvss_tags import assessment_definitions

        for code, style in assessment_definitions()["badges"].items():
            for score in (None, 0.0, 9.8):
                with self.subTest(code=code, score=score):
                    html = render_to_string(
                        "conformity/includes/finding_cvss_badge.html",
                        {"finding": Finding(severity=code, cvss=score)},
                    )
                    self.assertIn(style["classes"], html)
                    self.assertIn(style["label"], html)
                    self.assertNotIn("()", html)
                    self.assertEqual("(" in html, style["show_score"] and score is not None)

    def test_only_editable_decoder_has_version_buttons(self):
        from django.template.loader import render_to_string

        for editable in (True, False):
            with self.subTest(editable=editable):
                html = render_to_string(
                    "conformity/includes/cvss_vector_detail.html",
                    {"editable": editable, "vector": "CVSS:3.1/AV:N"},
                )
                self.assertEqual('aria-pressed="false"' in html, editable)
                self.assertNotIn('style="', html)
                self.assertIn('data-version="4.0"', html)
