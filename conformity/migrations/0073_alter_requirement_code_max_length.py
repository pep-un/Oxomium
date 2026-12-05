from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('conformity', '0072_attachment_sha256'),
    ]

    operations = [
        migrations.AlterField(
            model_name='requirement',
            name='code',
            field=models.CharField(blank=True, max_length=10),
        ),
    ]
