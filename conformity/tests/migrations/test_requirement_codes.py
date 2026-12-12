from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class RequirementCodeMigrationTests(TransactionTestCase):
    migrate_from = [('conformity', '0074_alter_requirement_code_and_name_max_length')]
    migrate_to = [('conformity', '0075_shorten_requirement_codes')]

    def setUp(self):
        executor = MigrationExecutor(connection)
        latest_migrations = executor.loader.graph.leaf_nodes()
        self.addCleanup(self.restore_latest_migrations, latest_migrations)
        executor.migrate(self.migrate_from)

        old_apps = executor.loader.project_state(self.migrate_from).apps
        Framework = old_apps.get_model('conformity', 'Framework')
        Requirement = old_apps.get_model('conformity', 'Requirement')
        framework = Framework.objects.create(name='Migration code test')
        self.root_id = Requirement.objects.create(
            framework=framework,
            code='CISO-very-long-root-code',
            name='CISO-very-long-root-code',
            title='Information security',
            level=0,
            lft=1,
            rght=4,
            tree_id=1,
        ).pk
        self.child_id = Requirement.objects.create(
            framework=framework,
            parent_id=self.root_id,
            code='CISO-very-long-child-code',
            name='CISO-very-long-root-code-CISO-very-long-child-code',
            title='Access control',
            level=1,
            lft=2,
            rght=3,
            tree_id=1,
        ).pk
        other_framework = Framework.objects.create(name='Migration code test 2')
        self.other_root_id = Requirement.objects.create(
            framework=other_framework,
            code='CISO-another-long-root-code',
            name='CISO-another-long-root-code',
            title='Information security',
            level=0,
            lft=1,
            rght=2,
            tree_id=2,
        ).pk

        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_to)
        self.new_apps = executor.loader.project_state(self.migrate_to).apps

    @staticmethod
    def restore_latest_migrations(migrations):
        MigrationExecutor(connection).migrate(migrations)

    def test_long_codes_and_hierarchical_names_are_shortened(self):
        Requirement = self.new_apps.get_model('conformity', 'Requirement')
        root = Requirement.objects.get(pk=self.root_id)
        child = Requirement.objects.get(pk=self.child_id)
        other_root = Requirement.objects.get(pk=self.other_root_id)

        self.assertLessEqual(len(root.code), 10)
        self.assertLessEqual(len(child.code), 10)
        self.assertLessEqual(len(other_root.code), 10)
        self.assertEqual(root.name, root.code)
        self.assertEqual(child.name, f'{root.name}-{child.code}')
        self.assertNotEqual(root.name, other_root.name)
