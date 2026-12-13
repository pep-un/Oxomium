from django.db import migrations
import taggit.managers


class Migration(migrations.Migration):
    dependencies = [
        ('taggit', '0006_rename_taggeditem_content_type_object_id_taggit_taggeditem_content_type_object_id_idx'),
        ('conformity', '0076_conformity_requirement_not_null'),
    ]

    operations = [
        migrations.AddField(
            model_name='framework',
            name='tags',
            field=taggit.managers.TaggableManager(blank=True, help_text='A comma-separated list of tags.', through='taggit.TaggedItem', to='taggit.Tag', verbose_name='Tags'),
        ),
    ]
