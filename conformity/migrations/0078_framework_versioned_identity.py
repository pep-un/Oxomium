from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('conformity', '0077_framework_source_url'),
    ]

    operations = [
        migrations.AlterField(
            model_name='framework',
            name='name',
            field=models.CharField(max_length=256),
        ),
        migrations.AlterField(
            model_name='framework',
            name='version',
            field=models.CharField(default='0', max_length=64),
        ),
        migrations.AlterModelOptions(
            name='framework',
            options={'ordering': ['name', 'version'], 'verbose_name': 'framework', 'verbose_name_plural': 'frameworks'},
        ),
        migrations.AddConstraint(
            model_name='framework',
            constraint=models.UniqueConstraint(fields=('name', 'version'), name='uq_framework_name_version'),
        ),
    ]
