from django.db import migrations, models
import django.db.models.deletion
from conformity.migration_operations import CreateModelIfNotExists


def migrate_existing_evidence(apps, schema_editor):
    Evidence = apps.get_model('conformity', 'Evidence')
    Conformity = apps.get_model('conformity', 'Conformity')
    ControlPoint = apps.get_model('conformity', 'ControlPoint')
    IndicatorPoint = apps.get_model('conformity', 'IndicatorPoint')
    Action = apps.get_model('conformity', 'Action')
    Finding = apps.get_model('conformity', 'Finding')
    Attachment = apps.get_model('conformity', 'Attachment')
    ContentType = apps.get_model('contenttypes', 'ContentType')

    def sync(source, evidence_type, status, title, organization, conformities, date):
        if source.pk is None:
            return None
        source_type = ContentType.objects.get_for_model(source, for_concrete_model=False)
        evidence, _ = Evidence.objects.get_or_create(
            source_content_type_id=source_type.pk,
            source_object_id=source.pk,
            defaults={
                'title': title or '',
                'type': evidence_type,
                'status': status,
                'organization_id': organization.pk if organization else None,
                'evidence_date': date,
            },
        )
        evidence.conformity.set(Conformity.objects.filter(pk__in=[
            getattr(conformity, 'pk', conformity)
            for conformity in conformities
            if conformity is not None
        ]))
        return evidence

    for point in ControlPoint.objects.select_related('control', 'control__organization'):
        if not point.control_id:
            continue
        status = 'OK' if point.status == 'OK' else ('NOK' if point.status == 'NOK' else 'PEND')
        sync(
            point, 'CTRL', status, str(point.control),
            point.control.organization, list(point.control.conformity.all()),
            point.control_date.date() if point.control_date else point.period_end_date,
        )

    for point in IndicatorPoint.objects.select_related('indicator', 'indicator__organization'):
        if not point.indicator_id:
            continue
        status = ('OK' if point.status == 'OK' else (
            'NOK' if point.status in ('WARN', 'CRIT', 'MISS') else 'PEND'
        ))
        sync(
            point, 'IND', status, str(point.indicator),
            point.indicator.organization, list(point.indicator.conformity.all()),
            point.period_end_date,
        )

    for action in Action.objects.prefetch_related('associated_conformity'):
        status = 'NOK' if action.status in ('1', '2', '3', '4') else (
            'OK' if action.status == '5' else 'PEND'
        )
        sync(
            action, 'ACT', status, action.title,
            action.organization, list(action.associated_conformity.all()),
            action.update_date,
        )

    for finding in Finding.objects.select_related('audit', 'audit__organization').prefetch_related('actions__associated_conformity'):
        conformities = []
        for action in finding.actions.all():
            conformities.extend(action.associated_conformity.all())
        status = 'OK' if finding.severity == 'POS' else (
            'NOK' if finding.severity in ('CRT', 'MAJ', 'MIN') else 'PEND'
        )
        sync(
            finding, 'FIN', status, finding.short_description,
            finding.audit.organization, conformities,
            finding.audit.end_date,
        )

    for attachment in Attachment.objects.all():
        related_conformities = set()
        for framework in attachment.frameworks.all():
            related_conformities.update(
                Conformity.objects.filter(requirement__framework=framework)
            )
        for organization in attachment.organizations.all():
            related_conformities.update(
                Conformity.objects.filter(organization=organization)
            )
        for audit in attachment.audits.all():
            for action in audit.finding_set.all():
                related_conformities.update(action.actions.values_list(
                    'associated_conformity', flat=True
                ))
        evidence = sync(
            attachment, 'DOC', 'PEND', str(attachment.file),
            None, list(related_conformities), attachment.create_date.date(),
        )
        if evidence:
            evidence.attachment.add(attachment)


def reverse_migration(apps, schema_editor):
    Evidence = apps.get_model('conformity', 'Evidence')
    Evidence.objects.exclude(source_object_id=None).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('conformity', '0072_attachment_sha256'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        CreateModelIfNotExists(
            name='Evidence',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(blank=True, max_length=256)),
                ('description', models.TextField(blank=True, max_length=4096)),
                ('type', models.CharField(choices=[('CTRL', 'Control'), ('IND', 'Indicator'), ('EXPT', 'Expert statement'), ('DOC', 'Documentary proof'), ('ACT', 'Action'), ('FIN', 'Audit finding'), ('OTHER', 'Other')], default='OTHER', max_length=6)),
                ('status', models.CharField(choices=[('PEND', 'To evaluate'), ('OK', 'Compliant'), ('NOK', 'Non-compliant'), ('NA', 'Not applicable')], default='PEND', max_length=4)),
                ('evidence_date', models.DateField(blank=True, null=True)),
                ('source_object_id', models.PositiveIntegerField(blank=True, null=True)),
                ('attachment', models.ManyToManyField(blank=True, related_name='evidences', to='conformity.attachment')),
                ('conformity', models.ManyToManyField(blank=True, related_name='evidences', to='conformity.conformity')),
                ('organization', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='conformity.organization')),
                ('source_content_type', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='contenttypes.contenttype')),
            ],
            options={'ordering': ['-evidence_date', '-pk']},
        ),
        migrations.RunPython(migrate_existing_evidence, reverse_migration),
    ]
