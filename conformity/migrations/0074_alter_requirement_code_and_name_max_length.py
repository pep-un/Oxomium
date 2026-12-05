from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('conformity', '0073_alter_requirement_code_max_length'),
    ]

    operations = [
        migrations.AlterField(
            model_name='requirement',
            name='code',
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AlterField(
            model_name='requirement',
            name='name',
            field=models.CharField(blank=True, max_length=255, unique=True),
        ),
    ]
