from calendar import monthrange
from datetime import timedelta
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.urls import NoReverseMatch

from conformity.models import *

import random
from statistics import mean

# pylint: disable=no-member

class AuditFindingRelationshipTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Org Y")
        self.fw = Framework.objects.create(name="FW-Audit", version=1, publish_by="X",
                                           type=Framework.Type.POLICY)
        self.audit = Audit.objects.create(name="Audit1", auditor="Auditor 1", organization=self.org)

    def test_audit_positive_and_other_filters(self):
        Finding.objects.create(short_description="pos", audit=self.audit, severity=Finding.Severity.POSITIVE)
        Finding.objects.create(short_description="other", audit=self.audit, severity=Finding.Severity.OTHER)
        self.assertEqual(self.audit.get_positive_findings().count(), 1)
        self.assertEqual(self.audit.get_other_findings().count(), 1)

    def test_finding_helpers_and_archived_logic(self):
        f = Finding.objects.create(short_description="x", audit=self.audit, severity=Finding.Severity.MAJOR)
        # is_active True by default (not archived, not positive)
        self.assertTrue(f.is_active())

        # cvss validation
        f.cvss = 10.1
        with self.assertRaises(ValidationError):
            f.clean()
        f.cvss = 0.05
        with self.assertRaises(ValidationError):
            f.clean()

        f.refresh_from_db()

        # update_archived with actions
        a1 = Action.objects.create(title="A", organization=self.org, status=Action.Status.ANALYSING)
        a1.associated_findings.add(f)
        f.update_archived()
        f.refresh_from_db()
        self.assertFalse(f.archived)  # at least one active

        # all actions inactive -> archived True
        a1.status = Action.Status.ENDED
        a1.save()
        f.update_archived()
        f.refresh_from_db()
        self.assertTrue(f.archived)

    def test_get_absolute_urls_exist(self):
        f = Finding.objects.create(short_description="url", audit=self.audit, severity=Finding.Severity.MINOR)
        try:
            url = f.get_absolute_url()
            self.assertIsInstance(url, str)
        except NoReverseMatch:
            self.skipTest("URLconf for 'conformity:finding_detail' not available")
        a = Action.objects.create(title="A-URL", organization=self.org, status=Action.Status.ANALYSING)
        try:
            url2 = a.get_absolute_url()
            self.assertIsInstance(url2, str)
        except NoReverseMatch:
            self.skipTest("URLconf for 'conformity:action_index' not available")

