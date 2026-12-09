from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('conformity', '0075_shorten_requirement_codes'),
    ]

    operations = [
        migrations.AddField(
            model_name='finding',
            name='conformity',
            field=models.ManyToManyField(blank=True, related_name='findings', to='conformity.conformity'),
        ),
    ]
