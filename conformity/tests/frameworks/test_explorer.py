from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from conformity.models import Framework, Requirement
from conformity.services.framework_explorer import build_framework_explorer


class FrameworkExplorerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='framework-explorer')
        cls.framework = Framework.objects.create(name='Explorer framework', version='2.0')
        cls.root = Requirement.objects.create(framework=cls.framework, code='EXPL', description='Root context')
        cls.first = Requirement.objects.create(framework=cls.framework, parent=cls.root, code='A',
                                               title='Access control', order=1)
        cls.child = Requirement.objects.create(framework=cls.framework, parent=cls.first, code='1',
                                               title='Nested category')
        cls.leaf = Requirement.objects.create(framework=cls.framework, parent=cls.child, code='a',
                                              description='Searchable leaf content')
        cls.second = Requirement.objects.create(framework=cls.framework, parent=cls.root, code='B',
                                                title='Second section', order=2)
        cls.standalone = Requirement.objects.create(framework=cls.framework, code='EXPL-SINGLE', order=2)

    def test_builds_sections_and_full_paths_in_one_query(self):
        with self.assertNumQueries(1):
            explorer = build_framework_explorer(self.framework)
        sections = explorer['explorer_sections']
        self.assertEqual([section['pk'] for section in sections],
                         [self.first.pk, self.second.pk, self.standalone.pk])
        self.assertEqual(explorer['explorer_terminal_count'], 3)
        self.assertEqual(explorer['explorer_section_count'], 3)
        self.assertEqual(sections[0]['terminal_count'], 1)
        self.assertEqual(sections[0]['rows'][1]['code'], 'EXPL-A-1-a')
        self.assertEqual(sections[0]['rows'][1]['parent_id'], self.child.pk)
        self.assertEqual(sections[0]['rows'][1]['depth'], 1)
        self.assertEqual(explorer['explorer_root_notes'][0]['description'], 'Root context')

    def test_detail_renders_contents_search_and_permalinks(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('conformity:framework_detail', args=[self.framework.pk]))
        self.assertContains(response, 'aria-label="Framework contents"')
        self.assertContains(response, 'id="framework-search"')
        self.assertContains(response, 'data-expand-all')
        self.assertContains(response, 'data-collapse-all')
        self.assertContains(response, 'data-terminal-count>3</strong>')
        self.assertContains(response, 'data-section-count>3</strong>')
        self.assertContains(response, 'framework-detail-identifier badge rounded-1 text-bg-primary')
        self.assertContains(response, 'Framework identifier: EXPL')
        self.assertContains(response, 'aria-label="Framework overview actions"')
        self.assertContains(response, 'class="fs-4 text-primary-emphasis" data-terminal-count')
        self.assertContains(response, 'class="framework-requirement-code framework-section-code text-bg-primary"', count=3)
        self.assertContains(response, 'class="framework-requirement-code me-1">EXPL-A-1</span>')
        self.assertContains(response, 'class="framework-requirement-code me-1 framework-requirement-code-outline">EXPL-A-1-a</span>')
        self.assertContains(response, f'id="requirement-{self.leaf.pk}"', count=1)
        self.assertContains(response, f'href="#requirement-{self.leaf.pk}"')
        self.assertContains(response, 'title="Copy direct link"')
        self.assertContains(response, 'data-link-feedback', count=5)
        self.assertContains(response, 'Searchable leaf content')
        self.assertContains(response, 'Root context')
        self.assertContains(response, 'framework_explorer.js')
        self.assertNotContains(response, 'No attachment')

    def test_deep_requirement_badges_use_neutral_style(self):
        Requirement.objects.create(framework=self.framework, parent=self.leaf, code='i')
        self.client.force_login(self.user)
        response = self.client.get(reverse('conformity:framework_detail', args=[self.framework.pk]))
        self.assertContains(
            response,
            'class="framework-requirement-code me-1 framework-requirement-code-muted">EXPL-A-1-a-i</span>',
        )

    def test_empty_framework(self):
        self.client.force_login(self.user)
        empty = Framework.objects.create(name='Empty explorer')
        response = self.client.get(reverse('conformity:framework_detail', args=[empty.pk]))
        self.assertContains(response, 'No requirement defined for this framework.')
        self.assertContains(response, 'data-terminal-count>0</strong>')
        self.assertNotContains(response, 'id="framework-search"')
