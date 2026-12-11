from django.db import migrations, models
import django.db.models.deletion


def check_requirements(apps, schema_editor):
    Conformity = apps.get_model('conformity', 'Conformity')
    missing = Conformity.objects.using(schema_editor.connection.alias).filter(requirement_id__isnull=True)
    count = missing.count()
    if count:
        raise RuntimeError(
            f'Cannot make Conformity.requirement mandatory: {count} conformity records '
            'have no requirement. Restore their valid requirement associations before migrating.'
        )


class Migration(migrations.Migration):
    dependencies = [
        ('conformity', '0075_shorten_requirement_codes'),
    ]

    operations = [
        migrations.RunPython(check_requirements, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='conformity',
            name='requirement',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='conformities',
                to='conformity.requirement',
            ),
        ),
    ]
