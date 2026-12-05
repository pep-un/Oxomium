from datetime import date, timedelta

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class EvidenceMigrationTests(TransactionTestCase):
    migrate_from = ('conformity', '0072_attachment_sha256')
    migrate_to = ('conformity', '0073_evidence')

    def setUp(self):
        super().setUp()
        self.migrated_to_target = False
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_from])
        self.old_apps = executor.loader.project_state([self.migrate_from]).apps

        Organization = self.old_apps.get_model('conformity', 'Organization')
        Framework = self.old_apps.get_model('conformity', 'Framework')
        Requirement = self.old_apps.get_model('conformity', 'Requirement')
        Conformity = self.old_apps.get_model('conformity', 'Conformity')
        Control = self.old_apps.get_model('conformity', 'Control')
        ControlPoint = self.old_apps.get_model('conformity', 'ControlPoint')
        Indicator = self.old_apps.get_model('conformity', 'Indicator')
        IndicatorPoint = self.old_apps.get_model('conformity', 'IndicatorPoint')
        Action = self.old_apps.get_model('conformity', 'Action')
        Audit = self.old_apps.get_model('conformity', 'Audit')
        Finding = self.old_apps.get_model('conformity', 'Finding')
        Attachment = self.old_apps.get_model('conformity', 'Attachment')
        User = self.old_apps.get_model('auth', 'User')

        self.organization = Organization.objects.create(name='Legacy organization')
        self.framework = Framework.objects.create(
            name='Legacy framework',
            publish_by='Legacy publisher',
        )
        self.requirement = Requirement.objects.create(
            framework=self.framework,
            name='LEGACY',
            code='LEG',
            level=0,
            lft=1,
            rght=2,
            tree_id=1,
        )
        self.conformity = Conformity.objects.create(
            organization=self.organization,
            requirement=self.requirement,
        )
        self.control = Control.objects.create(
            title='Legacy control',
            organization=self.organization,
        )
        self.control.conformity.add(self.conformity)
        today = date.today()
        self.control_point = ControlPoint.objects.create(
            control=self.control,
            period_start_date=today - timedelta(days=2),
            period_end_date=today + timedelta(days=2),
            status='NOK',
        )

        user = User.objects.create(username='legacy-indicator-owner')
        self.indicator = Indicator.objects.create(
            name='Legacy indicator',
            organization=self.organization,
            responsible=user,
        )
        self.indicator.conformity.add(self.conformity)
        self.indicator_point = IndicatorPoint.objects.create(
            indicator=self.indicator,
            period_start_date=today - timedelta(days=2),
            period_end_date=today + timedelta(days=2),
            status='CRIT',
        )

        self.action = Action.objects.create(
            title='Legacy action',
            organization=self.organization,
            status='2',
        )
        self.action.associated_conformity.add(self.conformity)
        self.audit = Audit.objects.create(
            organization=self.organization,
            auditor='Legacy auditor',
        )
        self.finding = Finding.objects.create(
            audit=self.audit,
            short_description='Legacy finding',
            severity='MAJ',
        )
        self.action.associated_findings.add(self.finding)

        self.attachment = Attachment.objects.create(file='attachments/legacy.txt')
        self.organization.attachment.add(self.attachment)
        self.framework.attachment.add(self.attachment)
        self.audit.attachment.add(self.attachment)
        self.control_point.attachment.add(self.attachment)
        self.indicator_point.attachment.add(self.attachment)

    def tearDown(self):
        if self.migrated_to_target:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_existing_rows_and_relationships_migrate_to_evidence(self):
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_to])
        self.migrated_to_target = True
        new_apps = executor.loader.project_state([self.migrate_to]).apps

        Evidence = new_apps.get_model('conformity', 'Evidence')
        Conformity = new_apps.get_model('conformity', 'Conformity')
        Attachment = new_apps.get_model('conformity', 'Attachment')
        ControlPoint = new_apps.get_model('conformity', 'ControlPoint')
        IndicatorPoint = new_apps.get_model('conformity', 'IndicatorPoint')
        Action = new_apps.get_model('conformity', 'Action')
        Finding = new_apps.get_model('conformity', 'Finding')

        self.assertEqual(Conformity.objects.count(), 1)
        self.assertEqual(ControlPoint.objects.count(), 1)
        self.assertEqual(IndicatorPoint.objects.count(), 1)
        self.assertEqual(Action.objects.count(), 1)
        self.assertEqual(Finding.objects.count(), 1)
        self.assertEqual(Attachment.objects.count(), 1)
        self.assertEqual(Evidence.objects.count(), 5)

        evidence_by_source = {
            (evidence.source_content_type.model, evidence.source_object_id): evidence
            for evidence in Evidence.objects.all()
        }
        sources = (
            ('controlpoint', self.control_point.pk, 'CTRL', 'NOK'),
            ('indicatorpoint', self.indicator_point.pk, 'IND', 'NOK'),
            ('action', self.action.pk, 'ACT', 'NOK'),
            ('finding', self.finding.pk, 'FIN', 'NOK'),
            ('attachment', self.attachment.pk, 'DOC', 'PEND'),
        )
        for model_name, source_pk, evidence_type, status in sources:
            with self.subTest(source=model_name):
                evidence = evidence_by_source[(model_name, source_pk)]
                self.assertEqual(evidence.type, evidence_type)
                self.assertEqual(evidence.status, status)
                self.assertEqual(
                    list(evidence.conformity.values_list('pk', flat=True)),
                    [self.conformity.pk],
                )

        document_evidence = evidence_by_source[('attachment', self.attachment.pk)]
        self.assertEqual(
            list(document_evidence.attachment.values_list('pk', flat=True)),
            [self.attachment.pk],
        )

    def test_existing_evidence_table_from_partial_attempt_is_reused(self):
        executor = MigrationExecutor(connection)
        target_apps = executor.loader.project_state([self.migrate_to]).apps
        Evidence = target_apps.get_model('conformity', 'Evidence')
        ContentType = target_apps.get_model('contenttypes', 'ContentType')

        with connection.schema_editor() as schema_editor:
            schema_editor.create_model(Evidence)
            for field in Evidence._meta.local_many_to_many:
                schema_editor.delete_model(field.remote_field.through)

        controlpoint_type = ContentType.objects.get_for_model(
            target_apps.get_model('conformity', 'ControlPoint'),
            for_concrete_model=False,
        )
        preexisting = Evidence.objects.create(
            title='Partially migrated control evidence',
            type='CTRL',
            status='NOK',
            organization_id=self.organization.pk,
            source_content_type_id=controlpoint_type.pk,
            source_object_id=self.control_point.pk,
        )

        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_to])
        self.migrated_to_target = True
        migrated_apps = executor.loader.project_state([self.migrate_to]).apps
        MigratedEvidence = migrated_apps.get_model('conformity', 'Evidence')

        self.assertEqual(MigratedEvidence.objects.count(), 5)
        existing = MigratedEvidence.objects.get(pk=preexisting.pk)
        self.assertEqual(existing.title, 'Partially migrated control evidence')
        self.assertEqual(
            list(existing.conformity.values_list('pk', flat=True)),
            [self.conformity.pk],
        )
