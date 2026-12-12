from auditlog.models import LogEntry
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from conformity.models import Conformity, Framework, Organization, Requirement
from conformity.resources import ConformityResource


class HierarchicalApplicabilityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='applicability-editor')
        cls.org = Organization.objects.create(name='Applicability org')
        cls.other = Organization.objects.create(name='Other applicability org')
        cls.framework = Framework.objects.create(name='Applicability framework')
        root = Requirement.objects.create(framework=cls.framework, code='B')
        branch = Requirement.objects.create(framework=cls.framework, parent=root, code='1')
        first = Requirement.objects.create(framework=cls.framework, parent=branch, code='1')
        second = Requirement.objects.create(framework=cls.framework, parent=branch, code='2')
        sibling = Requirement.objects.create(framework=cls.framework, parent=root, code='2')
        other_leaf = Requirement.objects.create(framework=cls.framework, parent=sibling, code='1')
        cls.root = Conformity.objects.create(organization=cls.org, requirement=root)
        cls.branch = Conformity.objects.create(organization=cls.org, requirement=branch)
        cls.first = Conformity.objects.create(organization=cls.org, requirement=first, status=80,
                                              comment='Keep comment', responsible=cls.user)
        cls.second = Conformity.objects.create(organization=cls.org, requirement=second, status=100)
        cls.sibling = Conformity.objects.create(organization=cls.org, requirement=sibling)
        cls.other_leaf = Conformity.objects.create(organization=cls.org, requirement=other_leaf, status=20)
        cls.other_org = Conformity.objects.create(organization=cls.other, requirement=first, status=90)
        other_framework = Framework.objects.create(name='Other applicability framework')
        other_root = Requirement.objects.create(framework=other_framework, code='OTHER-ROOT')
        cls.other_framework = Conformity.objects.create(organization=cls.org, requirement=other_root)
        cls.branch.update_status()
        cls.sibling.update_status()

    def setUp(self):
        self.client.force_login(self.user)
        LogEntry.objects.all().delete()

    def refresh(self):
        for node in (self.root, self.branch, self.first, self.second, self.sibling,
                     self.other_leaf, self.other_org, self.other_framework):
            node.refresh_from_db()

    def save_applicability(self, node, applicable, **fields):
        data = {'comment': node.comment, 'action': 'save'}
        if applicable:
            data['applicable'] = 'on'
            data['status'] = node.status if node.status is not None else ''
            data['responsible'] = node.responsible_id or ''
        data.update(fields)
        response = self.client.post(reverse('conformity:conformity_form', args=[node.pk]), data)
        self.assertRedirects(response, node.get_absolute_url())
        self.refresh()

    def test_exclude_branch_without_comment_checkbox(self):
        self.save_applicability(self.branch, False, comment='Out of scope')
        self.assertTrue(self.root.applicable)
        self.assertFalse(self.branch.applicable)
        self.assertFalse(self.first.applicable)
        self.assertFalse(self.second.applicable)
        self.assertTrue(self.sibling.applicable)
        self.assertTrue(self.other_leaf.applicable)
        self.assertTrue(self.other_org.applicable)
        self.assertTrue(self.other_framework.applicable)
        self.assertEqual(self.first.comment, 'Keep comment')
        self.assertEqual(self.first.status, 80)
        self.assertEqual(self.first.responsible, self.user)
        self.assertEqual(self.root.status, 20)
        self.assertEqual(self.root.get_completeness(), 100)
        self.assertIsNone(self.branch.get_completeness())
        self.assertIsNone(ConformityResource().dehydrate_status(self.first))
        self.assertEqual(ConformityResource().dehydrate_applicable(self.first), 'No')
        self.assertContains(self.client.get(self.first.get_absolute_url()), 'Conformity: Not applicable')
        entry = LogEntry.objects.get_for_object(self.first).get()
        self.assertEqual(entry.actor, self.user)
        self.assertEqual(entry.changes, {'applicable': ['True', 'False']})

    def test_reactivate_leaf_and_ancestors_only(self):
        self.save_applicability(self.root, False)
        self.save_applicability(self.first, True)
        self.assertTrue(self.root.applicable)
        self.assertTrue(self.branch.applicable)
        self.assertTrue(self.first.applicable)
        self.assertFalse(self.second.applicable)
        self.assertFalse(self.sibling.applicable)
        self.assertFalse(self.other_leaf.applicable)
        self.assertEqual(self.root.status, 80)

    def test_reactivate_node_restores_subtree_and_ancestors_only(self):
        self.save_applicability(self.root, False)
        self.save_applicability(self.branch, True)
        self.assertTrue(self.root.applicable)
        self.assertTrue(self.branch.applicable)
        self.assertTrue(self.first.applicable)
        self.assertTrue(self.second.applicable)
        self.assertFalse(self.sibling.applicable)
        self.assertFalse(self.other_leaf.applicable)
        self.assertEqual(self.root.status, 90)

    def test_exclude_leaf_does_not_change_ancestors_or_siblings(self):
        self.save_applicability(self.first, False)
        self.assertFalse(self.first.applicable)
        self.assertTrue(self.root.applicable)
        self.assertTrue(self.branch.applicable)
        self.assertTrue(self.second.applicable)
        self.assertTrue(self.sibling.applicable)
        self.assertEqual(self.first.status, 80)
        self.assertEqual(self.first.responsible, self.user)
        self.assertEqual(self.branch.status, 100)

    def test_comment_only_does_not_change_applicability(self):
        self.save_applicability(self.first, False)
        self.save_applicability(self.branch, True, comment='Shared comment', propagate_to_children='on')
        self.assertFalse(self.first.applicable)
        self.assertTrue(self.second.applicable)
        self.assertEqual(self.first.comment, 'Shared comment')
        self.assertEqual(self.second.comment, 'Shared comment')

    def test_no_applicable_children_clears_aggregate(self):
        self.save_applicability(self.branch, False)
        self.save_applicability(self.sibling, False)
        self.assertTrue(self.root.applicable)
        self.assertIsNone(self.root.status)
        self.assertIsNone(self.root.get_completeness())

    def test_automatic_evaluation_does_not_override_na(self):
        self.save_applicability(self.first, False)
        for source in (Conformity.StatusJustification.CONTROL, Conformity.StatusJustification.ACTION):
            self.assertFalse(self.first.set_status_from(0, source))
        self.first.refresh_from_db()
        self.assertFalse(self.first.applicable)
        self.assertEqual(self.first.status, 80)

    def test_missing_intermediate_does_not_break_propagation(self):
        self.branch.delete()
        response = self.client.post(reverse('conformity:conformity_form', args=[self.root.pk]),
                                    {'comment': 'Excluded', 'action': 'save'})
        self.assertEqual(response.status_code, 302)
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertFalse(self.first.applicable)
        self.assertFalse(self.second.applicable)

    def test_confirmation_metadata_and_comment_label(self):
        response = self.client.get(reverse('conformity:conformity_form', args=[self.branch.pk]))
        self.assertContains(response, 'data-confirm-exclusion="true"')
        self.assertContains(response, 'Apply comment to child requirements')
        self.assertContains(response, 'data-original-applicable="true"')
        self.save_applicability(self.root, False)
        response = self.client.get(reverse('conformity:conformity_form', args=[self.first.pk]))
        self.assertContains(response, 'data-confirm-activation="true"')
        self.assertContains(response, 'data-original-applicable="false"')

    def test_assignment_strictly_downward_and_removal(self):
        new_owner = get_user_model().objects.create_user(username='new-responsible')
        outside = (self.root, self.sibling, self.other_leaf, self.other_org, self.other_framework)
        for node in outside:
            Conformity.objects.filter(pk=node.pk).update(responsible=self.user)
        self.refresh()
        self.save_applicability(self.first, False)
        self.save_applicability(self.branch, True, responsible=new_owner.pk)
        for node in (self.branch, self.first, self.second):
            self.assertEqual(node.responsible, new_owner)
        for node in outside:
            self.assertEqual(node.responsible, self.user)
        self.assertFalse(self.first.applicable)
        self.assertTrue(LogEntry.objects.get_for_object(self.first).filter(
            actor=self.user, changes__has_key='responsible',
        ).exists())
        self.save_applicability(self.branch, True, responsible='')
        for node in (self.branch, self.first, self.second):
            self.assertIsNone(node.responsible)
        for node in outside:
            self.assertEqual(node.responsible, self.user)

    def test_leaf_assignment_never_changes_ancestors_or_siblings(self):
        new_owner = get_user_model().objects.create_user(username='leaf-responsible')
        self.save_applicability(self.branch, True, responsible=self.user.pk)
        self.save_applicability(self.first, True, responsible=new_owner.pk)
        self.assertEqual(self.first.responsible, new_owner)
        self.assertEqual(self.branch.responsible, self.user)
        self.assertEqual(self.second.responsible, self.user)
        self.assertIsNone(self.root.responsible)
        self.save_applicability(self.first, True, responsible='')
        self.assertIsNone(self.first.responsible)
        self.assertEqual(self.branch.responsible, self.user)
        self.assertEqual(self.second.responsible, self.user)

    def test_reactivation_does_not_copy_unchanged_assignment(self):
        self.save_applicability(self.branch, True, responsible=self.user.pk)
        self.save_applicability(self.first, True, responsible='')
        self.save_applicability(self.branch, False)
        self.save_applicability(self.branch, True)
        self.assertTrue(self.first.applicable)
        self.assertIsNone(self.first.responsible)
        self.assertEqual(self.branch.responsible, self.user)
        self.assertEqual(self.second.responsible, self.user)
