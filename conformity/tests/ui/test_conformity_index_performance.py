from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from constance.test import override_config

from conformity.models import Conformity, Framework, Organization, Requirement
from conformity.services.conformity_index import populate_index_counts


class ConformityIndexPerformanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='perf-conformity')
        framework = Framework.objects.create(name='Perf framework')
        root = Requirement.objects.create(framework=framework, code='PERF-ROOT')
        branch = Requirement.objects.create(framework=framework, parent=root, code='A')
        leaves = [Requirement.objects.create(framework=framework, parent=branch, code=code)
                  for code in ('1', '2', '3')]
        cls.orgs = [Organization.objects.create(name=f'Perf org {i}') for i in range(3)]
        for index, org in enumerate(cls.orgs):
            Conformity.objects.create(organization=org, requirement=root, applicable=index != 2)
            # Missing intermediate assessments must not hide terminal assessments.
            for leaf, applicable, status in zip(leaves, (True, True, False), (0, None, 100)):
                Conformity.objects.create(organization=org, requirement=leaf,
                                          applicable=applicable, status=status)
        single_framework = Framework.objects.create(name='Perf single')
        single = Requirement.objects.create(framework=single_framework, code='PERF-ONE')
        Conformity.objects.create(organization=cls.orgs[0], requirement=single, status=0)

    def test_grouped_counts_match_existing_helpers(self):
        roots = list(Conformity.objects.with_related().roots())
        expected = [(len(root.get_leaf()), root.get_completeness()) for root in roots]
        with self.assertNumQueries(1):
            populate_index_counts(roots)
        self.assertEqual([(root.index_leaf_count, root.index_completeness) for root in roots], expected)
        with self.assertNumQueries(1):
            populate_index_counts(roots[:1])
        with self.assertNumQueries(0):
            populate_index_counts([])

    @override_config(TABLE_PAGE_SIZE=2)
    def test_paginated_filtered_table_preserves_counts(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('conformity:conformity_index'),
                                   {'organization': self.orgs[0].pk, 'sort': '-conformity'})
        self.assertEqual(response.status_code, 200)
        table = response.context['table']
        records = [row.record for row in table.page.object_list]
        self.assertEqual(len(records), 2)
        self.assertTrue(all(record.organization_id == self.orgs[0].pk for record in records))
        self.assertContains(response, '50 %')
        self.assertContains(response, '100 %')
