from django.test import TestCase

from conformity.models import Framework, Requirement
from conformity.views import FrameworkIndexView


class FrameworkIndexPerformanceTests(TestCase):
    def test_terminal_count_and_prefetched_tags_in_two_queries(self):
        framework = Framework.objects.create(name='Perf tree framework')
        root = Requirement.objects.create(framework=framework, code='PERF-FW')
        node = Requirement.objects.create(framework=framework, parent=root, code='A')
        Requirement.objects.create(framework=framework, parent=node, code='1')
        Requirement.objects.create(framework=framework, parent=root, code='B')
        empty = Framework.objects.create(name='Perf empty framework')
        single = Framework.objects.create(name='Perf single framework')
        Requirement.objects.create(framework=single, code='PERF-SINGLE')
        expected = {item.pk: item.get_requirements_number() for item in (framework, empty, single)}
        framework.tags.add('Performance')
        single.tags.add('Performance', 'Single')
        with self.assertNumQueries(2):
            items = list(FrameworkIndexView().get_queryset())
            actual = {item.pk: item.terminal_count for item in items}
            tags = {item.pk: {tag.name for tag in item.tags.all()} for item in items}
        self.assertEqual(actual, expected)
        self.assertEqual(tags, {
            framework.pk: {'Performance'},
            empty.pk: set(),
            single.pk: {'Performance', 'Single'},
        })
