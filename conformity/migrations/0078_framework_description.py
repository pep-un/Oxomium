from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('conformity', '0077_framework_tags'),
    ]

    operations = [
        migrations.AddField(
            model_name='framework',
            name='description',
            field=models.TextField(blank=True, default=''),
        ),
    ]
