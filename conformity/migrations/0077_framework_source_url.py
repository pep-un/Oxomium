from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('conformity', '0076_conformity_requirement_not_null'),
    ]

    operations = [
        migrations.AddField(
            model_name='framework',
            name='source_url',
            field=models.URLField(blank=True, default='', max_length=2048, verbose_name='Original publication URL'),
        ),
    ]
