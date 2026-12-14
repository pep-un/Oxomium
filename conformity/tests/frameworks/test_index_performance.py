from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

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


class FrameworkIndexPaginationTests(TestCase):
    def test_rounds_up_to_a_multiple_of_six(self):
        for configured, expected in ((1, 6), (6, 6), (10, 12), (20, 24),
                                     (25, 30), (50, 54), (100, 102)):
            with self.subTest(configured=configured):
                with patch('conformity.views.RichTableMixin.get_paginate_by',
                           return_value=configured):
                    self.assertEqual(FrameworkIndexView().get_paginate_by(None), expected)

    def test_catalog_page_sizes_and_last_page(self):
        Framework.objects.bulk_create([
            Framework(name=f'Pagination framework {index:02d}')
            for index in range(37)
        ])
        self.client.force_login(get_user_model().objects.create_user(username='framework-pagination'))
        url = reverse('conformity:framework_index')
        with patch('conformity.views.RichTableMixin.get_paginate_by', return_value=20):
            first = self.client.get(url)
            second = self.client.get(url, {'page': 2})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.context['table'].paginator.per_page, 24)
        self.assertEqual(first.context['result_visible_count'], 24)
        self.assertEqual(second.context['result_visible_count'], 13)
        self.assertEqual(first.context['result_total_count'], 37)
        self.assertEqual(second.context['result_total_count'], 37)
        self.assertContains(first, 'class="card framework-card h-100 shadow-sm"', count=24)
        self.assertContains(second, 'class="card framework-card h-100 shadow-sm"', count=13)
