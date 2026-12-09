import hashlib
import os
from datetime import date
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from conformity.models import (
    Attachment,
    Audit,
    Control,
    ControlPoint,
    Framework,
    Indicator,
    IndicatorPoint,
    Organization,
)

from conformity.validators import inspect_attachment


User = get_user_model()


class AttachmentPanelTests(TestCase):
    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        config = override_settings(MEDIA_ROOT=media.name)
        config.enable()
        self.addCleanup(config.disable)

        self.user = User.objects.create_user(
            username="attachment-panel-user",
            password="secret",
        )
        self.client.force_login(self.user)

        self.framework = Framework.objects.create(
            name="Attachment framework",
            publish_by="Test",
        )
        self.organization = Organization.objects.create(
            name="Attachment organization",
        )
        self.audit = Audit.objects.create(
            organization=self.organization,
            auditor="Attachment auditor",
        )
        self.control = Control.objects.create(
            title="Attachment control",
            organization=self.organization,
        )
        self.control_point = ControlPoint.objects.filter(
            control=self.control,
        ).first()
        if self.control_point is None:
            self.control_point = ControlPoint.objects.create(
                control=self.control,
                period_start_date=date.today(),
                period_end_date=date.today(),
                status=ControlPoint.Status.TOBEEVALUATED,
            )

        self.indicator = Indicator.objects.create(
            name="Attachment indicator",
            responsible=self.user,
            organization=self.organization,
        )
        self.indicator_point = self.indicator.get_current_point()
        if self.indicator_point is None:
            self.indicator_point = IndicatorPoint.objects.create(
                indicator=self.indicator,
                period_start_date=date.today(),
                period_end_date=date.today(),
                status=IndicatorPoint.Status.TOBEEVALUATED,
            )

        self.attachment = Attachment.objects.create(
            file=SimpleUploadedFile(
                "panel.txt",
                b"attachment panel",
                content_type="text/plain",
            )
        )

    def test_attachment_download_returns_file(self):
        response = self.client.get(reverse("conformity:attachment_download", args=[self.attachment.pk]))
        try:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Disposition"], 'attachment; filename="panel.txt"')
            self.assertEqual(b"".join(response.streaming_content), b"attachment panel")
        finally:
            response.close()

    def test_attachment_download_requires_login(self):
        self.client.logout()
        url = reverse("conformity:attachment_download", args=[self.attachment.pk])
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_attachment_download_missing_attachment_returns_404(self):
        url = reverse("conformity:attachment_download", args=[self.attachment.pk + 1])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_attachment_download_missing_file_returns_404(self):
        self.attachment.file.storage.delete(self.attachment.file.name)
        url = reverse("conformity:attachment_download", args=[self.attachment.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_detail_pages_use_read_only_shared_panel(self):
        self.framework.attachment.add(self.attachment)
        self.organization.attachment.add(self.attachment)
        self.audit.attachment.add(self.attachment)

        urls = (
            reverse("conformity:framework_detail", args=[self.framework.pk]),
            reverse("conformity:organization_detail", args=[self.organization.pk]),
            reverse("conformity:audit_detail", args=[self.audit.pk]),
        )
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "card border-info mb-3")
                self.assertContains(response, "panel.txt")
                self.assertContains(response, "bi-file-earmark-text")
                self.assertNotContains(response, "Remove attachment")
                self.assertNotContains(response, "Add another document")

    def test_attachment_forms_use_editable_shared_panel(self):
        owners = (
            (
                self.audit,
                "audit",
                reverse("conformity:audit_form", args=[self.audit.pk]),
                'name="type"',
            ),
            (
                self.organization,
                "organization",
                reverse(
                    "conformity:organization_form",
                    args=[self.organization.pk],
                ),
                'name="applicable_frameworks"',
            ),
            (
                self.control_point,
                "controlpoint",
                reverse(
                    "conformity:controlpoint_form",
                    args=[self.control_point.pk],
                ),
                "Associated actions",
            ),
            (
                self.indicator_point,
                "indicatorpoint",
                reverse(
                    "conformity:indicatorpoint_form",
                    args=[self.indicator_point.pk],
                ),
                'name="comment"',
            ),
        )

        for owner, owner_type, url, last_content_marker in owners:
            owner.attachment.add(self.attachment)
            with self.subTest(owner_type=owner_type):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "card border-info mb-3")
                self.assertContains(response, "Remove attachment")
                self.assertContains(response, "Add another document")
                self.assertContains(response, 'type="file"')
                self.assertContains(response, 'name="attachments"')
                self.assertContains(response, "multiple")
                self.assertContains(response, "drag &amp; drop")
                self.assertContains(response, "paste a screenshot")
                self.assertContains(response, "js-attachment-dropzone")
                self.assertContains(response, "js-attachment-pending")
                self.assertContains(response, "bi bi-download")
                self.assertContains(response, 'form="object-form"')
                html = response.content.decode()
                self.assertLess(
                    html.index(last_content_marker),
                    html.index("card border-info mb-3"),
                )
                self.assertLess(
                    html.index("card border-info mb-3"),
                    html.index("form-toolbar"),
                )
                self.assertContains(
                    response,
                    reverse(
                        "conformity:attachment_unlink",
                        args=[owner_type, owner.pk, self.attachment.pk],
                    ),
                )

    def test_create_forms_show_empty_panel_next_to_file_upload(self):
        for url in (
            reverse("conformity:audit_create"),
            reverse("conformity:organization_create"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "card border-info mb-3")
                self.assertContains(response, "No attachment")
                self.assertContains(response, "Add another document")
                self.assertContains(response, 'type="file"')
                self.assertContains(response, 'name="attachments"')
                self.assertContains(response, "multiple")
                self.assertContains(response, "drag &amp; drop")
                self.assertContains(response, "paste a screenshot")
                self.assertContains(response, "js-attachment-dropzone")
                self.assertContains(response, "js-attachment-pending")
                self.assertContains(response, 'form="object-form"')
                html = response.content.decode()
                self.assertLess(
                    html.index("card border-info mb-3"),
                    html.index("form-toolbar"),
                )

    def attachment_upload_cases(self):
        audit_data = {
            "organization": self.organization.pk,
            "auditor": "Attachment auditor",
            "type": Audit.Type.OTHER,
        }
        return (
            ("audit-create", reverse("conformity:audit_create"),
             {**audit_data, "name": "New upload audit"}, None),
            ("audit-update", reverse("conformity:audit_form", args=[self.audit.pk]),
             {**audit_data, "name": "Updated upload audit"}, self.audit),
            ("organization-create", reverse("conformity:organization_create"),
             {"name": "New upload organization"}, None),
            ("organization-update", reverse("conformity:organization_form", args=[self.organization.pk]),
             {"name": "Updated upload organization"}, self.organization),
            ("control-point", reverse("conformity:controlpoint_form", args=[self.control_point.pk]),
             {"status": ControlPoint.Status.COMPLIANT, "comment": "Control upload"}, self.control_point),
            ("indicator-point", reverse("conformity:indicatorpoint_form", args=[self.indicator_point.pk]),
             {"value": 50, "comment": "Indicator upload"}, self.indicator_point),
        )

    def test_all_upload_views_inspect_each_file_once(self):
        for label, url, data, owner in self.attachment_upload_cases():
            with self.subTest(view=label):
                content = [f"%PDF-1.4 {label} {number}".encode() for number in (1, 2)]
                uploads = [
                    SimpleUploadedFile(f"{label}-{number}.pdf", value)
                    for number, value in enumerate(content)
                ]
                with patch("conformity.validators.inspect_attachment", wraps=inspect_attachment) as inspect:
                    response = self.client.post(url, {**data, "attachments": uploads})
                self.assertEqual(response.status_code, 302)
                self.assertEqual(inspect.call_count, 2)
                if owner is None:
                    model = Audit if label == "audit-create" else Organization
                    owner = model.objects.get(name=data["name"])
                self.assertEqual(
                    set(owner.attachment.values_list("sha256", flat=True)),
                    {hashlib.sha256(value).hexdigest() for value in content},
                )

    def test_all_upload_views_reject_invalid_files_before_persistence(self):
        for label, url, data, owner in self.attachment_upload_cases():
            with self.subTest(view=label):
                before_counts = (Audit.objects.count(), Organization.objects.count(), Attachment.objects.count())
                before_fields = type(owner).objects.filter(pk=owner.pk).values().get() if owner else None
                before_links = set(owner.attachment.values_list("pk", flat=True)) if owner else set()
                response = self.client.post(url, {**data, "attachments": [
                    SimpleUploadedFile("valid.pdf", b"%PDF-1.4 valid"),
                    SimpleUploadedFile("invalid.exe", b"%PDF-1.4 invalid"),
                ]})
                self.assertEqual(response.status_code, 200)
                self.assertIn("attachments", response.context["form"].errors)
                self.assertContains(response, "Attachment upload failed:")
                self.assertEqual(
                    (Audit.objects.count(), Organization.objects.count(), Attachment.objects.count()),
                    before_counts,
                )
                if owner:
                    self.assertEqual(type(owner).objects.filter(pk=owner.pk).values().get(), before_fields)
                    self.assertEqual(set(owner.attachment.values_list("pk", flat=True)), before_links)

    def test_indicator_point_upload_creates_multiple_attachment_relations(self):
        uploads = [
            SimpleUploadedFile(
                "indicator-note.txt",
                b"indicator attachment",
                content_type="text/plain",
            ),
            SimpleUploadedFile(
                "indicator-proof.txt",
                b"second indicator attachment",
                content_type="text/plain",
            ),
        ]

        response = self.client.post(
            reverse(
                "conformity:indicatorpoint_form",
                args=[self.indicator_point.pk],
            ),
            {
                "value": 50,
                "comment": "with attachments",
                "action": "save_stay",
                "attachments": uploads,
            },
        )

        self.assertRedirects(
            response,
            reverse(
                "conformity:indicatorpoint_form",
                args=[self.indicator_point.pk],
            ),
            fetch_redirect_response=False,
        )
        self.assertEqual(self.indicator_point.attachment.count(), 2)
        self.assertEqual(
            {str(item) for item in self.indicator_point.attachment.all()},
            {"indicator-note.txt", "indicator-proof.txt"},
        )

    def test_unlink_shared_attachment_preserves_document_and_other_links(self):
        self.control_point.attachment.add(self.attachment)
        self.indicator_point.attachment.add(self.attachment)
        file_path = self.attachment.file.path

        response = self.client.post(
            reverse(
                "conformity:attachment_unlink",
                args=[
                    "controlpoint",
                    self.control_point.pk,
                    self.attachment.pk,
                ],
            )
        )

        self.assertRedirects(
            response,
            reverse(
                "conformity:controlpoint_form",
                args=[self.control_point.pk],
            ),
            fetch_redirect_response=False,
        )
        self.assertFalse(
            self.control_point.attachment.filter(pk=self.attachment.pk).exists()
        )
        self.assertTrue(
            self.indicator_point.attachment.filter(pk=self.attachment.pk).exists()
        )
        self.assertTrue(Attachment.objects.filter(pk=self.attachment.pk).exists())
        self.assertTrue(os.path.exists(file_path))

    def test_unlink_last_relation_deletes_document_and_file(self):
        self.organization.attachment.add(self.attachment)
        attachment_pk = self.attachment.pk
        file_path = self.attachment.file.path

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse(
                    "conformity:attachment_unlink",
                    args=["organization", self.organization.pk, attachment_pk],
                )
            )

        self.assertRedirects(
            response,
            reverse(
                "conformity:organization_form",
                args=[self.organization.pk],
            ),
            fetch_redirect_response=False,
        )
        self.assertFalse(Attachment.objects.filter(pk=attachment_pk).exists())
        self.assertFalse(os.path.exists(file_path))

    def test_unlink_rejects_attachment_not_linked_to_owner(self):
        other = Organization.objects.create(name="Other attachment organization")
        response = self.client.post(
            reverse(
                "conformity:attachment_unlink",
                args=["organization", other.pk, self.attachment.pk],
            )
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Attachment.objects.filter(pk=self.attachment.pk).exists())

    def test_indicator_history_marks_only_measurements_with_attachments(self):
        self.indicator_point.attachment.add(self.attachment)
        response = self.client.get(reverse("conformity:indicator_detail", args=[self.indicator.pk]))
        self.assertEqual(response.status_code, 200)
        url = reverse("conformity:attachment_download", args=[self.attachment.pk])
        self.assertContains(response, f'href="{url}"', count=1)
        self.assertContains(response, 'aria-label="Download panel.txt"', count=1)
        second = Attachment.objects.create(
            file=SimpleUploadedFile("second.txt", b"second attachment evidence", content_type="text/plain"),
        )
        self.indicator_point.attachment.add(second)
        response = self.client.get(reverse("conformity:indicator_detail", args=[self.indicator.pk]))
        second_url = reverse("conformity:attachment_download", args=[second.pk])
        self.assertContains(response, f'href="{url}"', count=1)
        self.assertContains(response, f'href="{second_url}"', count=1)
        self.assertContains(response, '<span class="visually-hidden">Attachments</span>', count=1)
        self.indicator_point.attachment.clear()
        response = self.client.get(reverse("conformity:indicator_detail", args=[self.indicator.pk]))
        self.assertNotContains(response, f'href="{url}"')
        self.assertNotContains(response, f'href="{second_url}"')


    def test_control_history_attachment_downloads(self):
        self.control_point.attachment.add(self.attachment)
        response = self.client.get(reverse("conformity:control_detail", args=[self.control.pk]))
        url = reverse("conformity:attachment_download", args=[self.attachment.pk])
        self.assertContains(response, f'href="{url}"', count=1)
        self.control_point.attachment.clear()
        response = self.client.get(reverse("conformity:control_detail", args=[self.control.pk]))
        self.assertNotContains(response, f'href="{url}"')

    def test_measured_indicator_is_read_only_including_attachments(self):
        self.indicator_point.attachment.add(self.attachment)
        self.indicator_point.value = 0
        self.indicator_point.comment = "Original"
        self.indicator_point.save()
        url = reverse("conformity:indicatorpoint_form", args=[self.indicator_point.pk])
        response = self.client.get(url)
        self.assertContains(response, "Read-only measurement.")
        self.assertContains(response, "Measurement period:")
        self.assertNotContains(response, "Add another document")
        self.assertNotContains(response, "Remove attachment")
        self.assertNotContains(response, 'name="action" value="save"')
        self.assertEqual(self.client.post(url, {"value": 90, "comment": "Changed"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("conformity:attachment_unlink", args=[
            "indicatorpoint", self.indicator_point.pk, self.attachment.pk,
        ])).status_code, 403)
        self.indicator_point.refresh_from_db()
        self.assertEqual(self.indicator_point.value, 0)
        self.assertEqual(self.indicator_point.comment, "Original")
        self.assertTrue(self.indicator_point.attachment.filter(pk=self.attachment.pk).exists())


    def test_read_only_control_still_accepts_attachment_only_upload(self):
        self.control_point.status = ControlPoint.Status.COMPLIANT
        self.control_point.comment = "Original"
        self.control_point.save()
        url = reverse("conformity:controlpoint_form", args=[self.control_point.pk])
        response = self.client.post(url, {
            "attachments": [SimpleUploadedFile("late.txt", b"Late evidence", content_type="text/plain")],
        })
        self.assertEqual(response.status_code, 302)
        self.control_point.refresh_from_db()
        self.assertEqual(self.control_point.status, ControlPoint.Status.COMPLIANT)
        self.assertEqual(self.control_point.comment, "Original")
        self.assertEqual(self.control_point.attachment.count(), 1)

    def test_contextual_point_attachment_unlink_preserves_return(self):
        from conformity.navigation import contextual_url

        home = reverse("conformity:home")
        self.control_point.attachment.add(self.attachment)
        self.indicator_point.attachment.add(self.attachment)
        for owner, owner_type in ((self.control_point, "controlpoint"),
                                  (self.indicator_point, "indicatorpoint")):
            url = contextual_url(f"conformity:{owner_type}_form", owner.pk, return_url=home)
            response = self.client.get(url)
            self.assertContains(response, f'name="return_to" value="{home}"', count=2)
            unlink = reverse("conformity:attachment_unlink", args=[owner_type, owner.pk, self.attachment.pk])
            response = self.client.post(unlink, {"return_to": home})
            self.assertRedirects(response, url, fetch_redirect_response=False)
            self.assertFalse(owner.attachment.filter(pk=self.attachment.pk).exists())

    def test_read_only_control_contextual_attachment_save(self):
        from conformity.navigation import contextual_url

        self.control_point.status = ControlPoint.Status.COMPLIANT
        self.control_point.save()
        home = reverse("conformity:home")
        url = contextual_url("conformity:controlpoint_form", self.control_point.pk, return_url=home)
        response = self.client.post(url, {
            "attachments": [SimpleUploadedFile("late-context.txt", b"Late context evidence", content_type="text/plain")],
            "action": "save_stay",
        })
        self.assertRedirects(response, url, fetch_redirect_response=False)
        self.assertEqual(self.control_point.attachment.count(), 1)
        self.assertRedirects(self.client.post(url, {"action": "save"}), home)
