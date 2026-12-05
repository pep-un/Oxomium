from django.contrib.auth import get_user_model
from django.test import TestCase

from conformity.models import (
    Conformity,
    Control,
    ControlPoint,
    Evidence,
    Framework,
    Indicator,
    IndicatorPoint,
    Organization,
    Requirement,
)


class EvidenceTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name='Evidence org')
        self.framework = Framework.objects.create(name='Evidence framework')
        self.root = Requirement.objects.create(framework=self.framework, code='ROOT')
        self.leaf = Requirement.objects.create(
            framework=self.framework, parent=self.root, code='LEAF'
        )
        self.organization.applicable_frameworks.add(self.framework)
        self.conformity = Conformity.objects.create(
            organization=self.organization,
            requirement=self.leaf,
        )

    def test_compliant_and_noncompliant_evidence_drive_status(self):
        evidence = Evidence.objects.create(
            title='Document review',
            type=Evidence.Type.DOCUMENT,
            status=Evidence.Status.COMPLIANT,
            organization=self.organization,
        )
        evidence.conformity.add(self.conformity)
        self.conformity.refresh_from_db()
        self.assertEqual(self.conformity.status, 100)

        evidence.status = Evidence.Status.NONCOMPLIANT
        evidence.save()
        self.conformity.refresh_from_db()
        self.assertEqual(self.conformity.status, 0)

    def test_control_and_indicator_sync_create_common_evidence(self):
        control = Control.objects.create(
            title='Evidence control',
            organization=self.organization,
        )
        control.conformity.add(self.conformity)
        control_point = ControlPoint.objects.filter(control=control).first()
        control_point.status = ControlPoint.Status.NONCOMPLIANT
        control_point.save()
        self.assertTrue(Evidence.objects.filter(
            source_object_id=control_point.pk,
            type=Evidence.Type.CONTROL,
        ).exists())

        user = get_user_model().objects.create_user(username='indicator-user')
        indicator = Indicator.objects.create(
            name='Evidence indicator',
            responsible=user,
            organization=self.organization,
        )
        indicator.conformity.add(self.conformity)
        indicator_point = IndicatorPoint.objects.filter(indicator=indicator).first()
        indicator_point.value = indicator.critical
        indicator_point.save()
        evidence = Evidence.objects.get(
            source_object_id=indicator_point.pk,
            type=Evidence.Type.INDICATOR,
        )
        self.assertEqual(evidence.status, Evidence.Status.NONCOMPLIANT)
