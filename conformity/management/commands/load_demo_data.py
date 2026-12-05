import tempfile
from pathlib import Path

import yaml
from django.apps import apps
from django.core.management import BaseCommand, call_command
from django.core.management.base import CommandError


class Command(BaseCommand):
    help = 'Load the demonstration dataset without overwriting existing database rows.'

    def add_arguments(self, parser):
        parser.add_argument('--database', default='default')

    def handle(self, *args, **options):
        database = options['database']
        fixture_path = Path(__file__).resolve().parents[2] / 'fixtures' / 'demo-data.yaml'
        fixture = yaml.safe_load(fixture_path.read_text(encoding='utf-8'))
        models = {item['model']: apps.get_model(item['model']) for item in fixture}
        next_pk = {}
        pk_map = {}

        for item in fixture:
            model = models[item['model']]
            if item.get('pk') is None:
                raise CommandError(f"Demo fixture object {item['model']} has no primary key.")
            if item['model'] not in next_pk:
                current_max = (
                    model._base_manager.using(database)
                    .order_by('-pk')
                    .values_list('pk', flat=True)
                    .first()
                ) or 0
                next_pk[item['model']] = current_max + 1
            old_pk = item['pk']
            if (item['model'], old_pk) in pk_map:
                raise CommandError(f"Duplicate primary key {old_pk} in {item['model']} demo fixture.")
            pk_map[(item['model'], old_pk)] = next_pk[item['model']]
            next_pk[item['model']] += 1

        for item in fixture:
            model = models[item['model']]
            item['pk'] = pk_map[(item['model'], item['pk'])]
            for field_name, value in item['fields'].items():
                field = model._meta.get_field(field_name)
                if field.many_to_one and value is not None:
                    related_model = field.remote_field.model
                    item['fields'][field_name] = self.remap_pk(
                        pk_map, related_model, value, item['model'], field_name
                    )
                elif field.many_to_many:
                    related_model = field.remote_field.model
                    item['fields'][field_name] = [
                        self.remap_pk(pk_map, related_model, pk, item['model'], field_name)
                        for pk in value
                    ]

        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', encoding='utf-8') as remapped:
            yaml.safe_dump(fixture, remapped, allow_unicode=True, sort_keys=False)
            remapped.flush()
            call_command('loaddata', remapped.name, database=database, verbosity=options['verbosity'])
        self.stdout.write(self.style.SUCCESS('Demo data loaded without replacing existing rows.'))

    @staticmethod
    def remap_pk(pk_map, related_model, old_pk, model_label, field_name):
        related_label = related_model._meta.label_lower
        try:
            return pk_map[(related_label, old_pk)]
        except KeyError as exc:
            raise CommandError(
                f"Demo fixture reference {model_label}.{field_name} points to "
                f"missing {related_label} primary key {old_pk}."
            ) from exc
