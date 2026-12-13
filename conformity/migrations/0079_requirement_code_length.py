from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('conformity', '0078_framework_versioned_identity'),
    ]

    operations = [
        migrations.AlterField(
            model_name='requirement',
            name='code',
            field=models.CharField(blank=True, max_length=32),
        ),
    ]
