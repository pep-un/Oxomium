from io import StringIO

from auditlog.context import set_actor
from auditlog.models import LogEntry
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import models
from django.test import TestCase
from django.urls import reverse

from conformity.models import Action, Conformity, Framework, Organization, Requirement
from conformity.resources import ConformityResource
from conformity.services.audit import update_with_audit


class HierarchicalApplicabilityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(username='applicability-editor')
        cls.org = Organization.objects.create(name='Applicability org')
        cls.other = Organization.objects.create(name='Other applicability org')
        cls.framework = Framework.objects.create(name='Applicability framework')
        root = Requirement.objects.create(framework=cls.framework, code='ROOT')
        branch = Requirement.objects.create(framework=cls.framework, parent=root, code='B')
        middle = Requirement.objects.create(framework=cls.framework, parent=branch, code='M')
        leaf = Requirement.objects.create(framework=cls.framework, parent=middle, code='L')
        sibling = Requirement.objects.create(framework=cls.framework, parent=root, code='S')
        cls.root = Conformity.objects.create(organization=cls.org, requirement=root)
        cls.branch = Conformity.objects.create(organization=cls.org, requirement=branch)
        cls.middle = Conformity.objects.create(organization=cls.org, requirement=middle)
        cls.leaf = Conformity.objects.create(organization=cls.org, requirement=leaf,
                                             status=80, comment='Keep this comment', responsible=cls.user)
        cls.sibling = Conformity.objects.create(organization=cls.org, requirement=sibling, status=20)
        cls.other_leaf = Conformity.objects.create(organization=cls.other, requirement=leaf, status=100)
        cls.leaf.update_status()

    def setUp(self):
        self.client.force_login(self.user)
        LogEntry.objects.all().delete()

    def refresh(self):
        for node in (self.root, self.branch, self.middle, self.leaf, self.sibling, self.other_leaf):
            node.refresh_from_db()

    def exclude(self):
        self.branch.applicable = False
        self.branch.save(update_fields=['applicable'])
        self.refresh()

    def test_form_propagates_without_checkbox_preserves_scores_comments_and_scope(self):
        response = self.client.post(reverse('conformity:conformity_form', args=[self.branch.pk]),
                                    {'comment': 'Not in scope', 'action': 'save'})
        self.assertRedirects(response, self.branch.get_absolute_url())
        self.refresh()
        self.assertFalse(self.branch.applicable)
        self.assertFalse(self.middle.applicable)
        self.assertFalse(self.leaf.applicable)
        self.assertEqual(self.leaf.status, 80)
        self.assertEqual(self.leaf.comment, 'Keep this comment')
        self.assertEqual(self.leaf.responsible, self.user)
        self.assertTrue(self.sibling.applicable)
        self.assertTrue(self.other_leaf.applicable)
        self.assertEqual(self.root.status, 20)
        self.assertEqual(self.root.get_completeness(), 100)
        self.assertIsNone(self.branch.get_completeness())
        self.assertIsNone(ConformityResource().dehydrate_status(self.leaf))
        self.assertEqual(ConformityResource().dehydrate_applicable(self.leaf), 'No')
        log = LogEntry.objects.get_for_object(self.leaf).get()
        self.assertEqual(log.actor, self.user)
        self.assertEqual(log.changes['applicable'], ['True', 'False'])
        self.assertContains(self.client.get(self.leaf.get_absolute_url()), 'Conformity: Not applicable')

    def test_reactivation_is_explicit_and_top_down(self):
        self.exclude()
        self.leaf.applicable = True
        with self.assertRaises(ValidationError):
            self.leaf.save(update_fields=['applicable'])
        with self.assertRaises(ValidationError):
            Conformity.objects.filter(pk=self.leaf.pk).update(applicable=True)
        response = self.client.post(reverse('conformity:conformity_form', args=[self.leaf.pk]),
                                    {'applicable': 'on', 'comment': 'Try', 'status': 90})
        self.assertContains(response, 'An ancestor is not applicable')
        self.branch.applicable = True
        self.branch.save(update_fields=['applicable'])
        self.refresh()
        self.assertTrue(self.branch.applicable)
        self.assertFalse(self.middle.applicable)
        self.assertFalse(self.leaf.applicable)
        self.assertIsNone(self.branch.status)
        self.assertEqual(self.root.status, 20)
        self.middle.applicable = True
        self.middle.save(update_fields=['applicable'])
        self.leaf.applicable = True
        self.leaf.save(update_fields=['applicable'])
        self.refresh()
        self.assertEqual(self.leaf.status, 80)
        self.assertEqual(self.root.status, 50)

    def test_automatic_action_evaluation_does_not_reactivate_or_overwrite(self):
        self.exclude()
        action = Action.objects.create(title='Remediation', organization=self.org)
        action.associated_conformity.add(self.leaf)
        action.status = Action.Status.IMPLEMENTING
        action.save()
        self.refresh()
        self.assertFalse(self.leaf.applicable)
        self.assertEqual(self.leaf.status, 80)
        self.assertFalse(self.leaf.set_status_from(0, Conformity.StatusJustification.CONTROL))
        self.assertEqual(self.leaf.status, 80)

    def test_missing_intermediate_and_new_descendants(self):
        self.middle.delete()
        self.exclude()
        self.leaf.refresh_from_db()
        self.assertFalse(self.leaf.applicable)
        recreated = Conformity.objects.create(organization=self.org, requirement=self.leaf.requirement.parent)
        self.assertFalse(recreated.applicable)

    def test_queryset_and_audited_bulk_entry_points(self):
        with set_actor(self.user):
            update_with_audit(Conformity.objects.filter(pk=self.branch.pk), applicable=False)
        self.refresh()
        self.assertFalse(self.leaf.applicable)
        self.assertEqual(LogEntry.objects.get_for_object(self.leaf).count(), 1)
        self.leaf.applicable = True
        with self.assertRaises(ValidationError):
            Conformity.objects.bulk_update([self.leaf], ['applicable'])

    def test_all_excluded_clears_aggregate_but_retains_leaf_results(self):
        self.exclude()
        Conformity.objects.filter(pk=self.sibling.pk).update(applicable=False)
        self.refresh()
        self.assertIsNone(self.root.status)
        self.assertIsNone(self.root.get_completeness())
        self.assertEqual(self.sibling.status, 20)

    def test_legacy_repair_dry_run_and_idempotence(self):
        # Simulate old data via the base queryset, deliberately bypassing the business API.
        models.QuerySet.update(Conformity.objects.filter(pk=self.branch.pk), applicable=False)
        output = StringIO()
        call_command('audit_conformity_applicability', stdout=output)
        self.assertIn('Inconsistent conformities: 2', output.getvalue())
        self.refresh()
        self.assertTrue(self.leaf.applicable)
        call_command('audit_conformity_applicability', '--apply', stdout=StringIO())
        self.refresh()
        self.assertFalse(self.middle.applicable)
        self.assertFalse(self.leaf.applicable)
        self.assertEqual(self.root.status, 20)
        self.assertEqual(self.leaf.comment, 'Keep this comment')
        self.assertTrue(self.other_leaf.applicable)
        count = LogEntry.objects.count()
        call_command('audit_conformity_applicability', '--apply', stdout=StringIO())
        self.assertEqual(LogEntry.objects.count(), count)
