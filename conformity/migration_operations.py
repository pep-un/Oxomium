from django.db import migrations


class CreateModelIfNotExists(migrations.CreateModel):
    """Recover safely when an earlier, unrecorded attempt created the evidence schema."""

    @staticmethod
    def _validate_existing_table(model, schema_editor):
        table_name = model._meta.db_table
        with schema_editor.connection.cursor() as cursor:
            columns = {
                column.name
                for column in schema_editor.connection.introspection.get_table_description(
                    cursor, table_name
                )
            }
        expected = {field.column for field in model._meta.local_concrete_fields}
        missing = expected - columns
        if missing:
            raise RuntimeError(
                f'Existing table {table_name!r} is missing expected columns: '
                f'{", ".join(sorted(missing))}.'
            )

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model = to_state.apps.get_model(app_label, self.name)
        existing_tables = set(schema_editor.connection.introspection.table_names())
        if model._meta.db_table not in existing_tables:
            return super().database_forwards(
                app_label, schema_editor, from_state, to_state
            )

        self._validate_existing_table(model, schema_editor)
        for field in model._meta.local_many_to_many:
            through_model = field.remote_field.through
            through_table = through_model._meta.db_table
            if through_table not in existing_tables:
                schema_editor.create_model(through_model)
            else:
                self._validate_existing_table(through_model, schema_editor)

    def deconstruct(self):
        _, args, kwargs = super().deconstruct()
        return 'conformity.migration_operations.CreateModelIfNotExists', args, kwargs
