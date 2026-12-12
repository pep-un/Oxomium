from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from conformity.models import Conformity, Control, Framework, Organization, Requirement
from conformity.services.control_index import populate_control_paths
from conformity.views import ControlIndexView


class ControlIndexPathTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='perf-control-path')
        org = Organization.objects.create(name='Perf control org')
        framework = Framework.objects.create(name='Perf control framework')
        root = Requirement.objects.create(framework=framework, code='PERF-CTRL')
        node = Requirement.objects.create(framework=framework, parent=root, code='A')
        for index in range(3):
            leaf = Requirement.objects.create(framework=framework, parent=node, code=str(index))
            conformity = Conformity.objects.create(organization=org, requirement=leaf)
            control = Control.objects.create(title=f'Perf control {index}', organization=org)
            control.conformity.add(conformity)

    def test_paths_match_existing_property_in_one_query(self):
        controls = list(ControlIndexView().get_queryset())
        expected = [item.requirement.full_path for control in controls for item in control.conformity.all()]
        with self.assertNumQueries(1):
            populate_control_paths(controls)
        actual = [item.requirement.control_index_path for control in controls
                  for item in control.conformity.all()]
        self.assertEqual(actual, expected)
        with self.assertNumQueries(0):
            populate_control_paths([])

    def test_paths_render_in_index(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('conformity:control_index'))
        for index in range(3):
            self.assertContains(response, f'PERF-CTRL-A-{index}')
